"""Registro central de vida útil de baterías Zebra (MC3300 / MC330L).

Guarda una medición por batería y por fecha, agrupada en sesiones de análisis
(una jornada midiendo baterías en una sola terminal) y calcula la lista de
compra.

Los datos se pueden cargar de cuatro formas: pantalla de estación en la TRF,
formulario web, CSV del Excel actual, o POST directo a la API.
"""

from __future__ import annotations

import csv
import io
import os
import sqlite3
from datetime import datetime

from flask import (Flask, Response, flash, g, jsonify, redirect,
                   render_template, request, session, url_for)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # el Excel es opcional; el resto de la app funciona igual
    Workbook = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("BATTERY_DB", os.path.join(BASE_DIR, "baterias.db"))
STATION_NAME = os.environ.get("STATION_NAME", "TRF-01")
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
API_KEY = os.environ.get("API_KEY", "")

DEFAULT_THRESHOLD = 80.0
WATCH_MARGIN = 5.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS batteries (
    serial           TEXT PRIMARY KEY,
    part_number      TEXT,
    manufacture_date TEXT,
    model            TEXT,
    threshold        REAL DEFAULT 80,
    notes            TEXT,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT,
    station    TEXT,
    started_at TEXT NOT NULL,
    closed_at  TEXT,
    status     TEXT NOT NULL DEFAULT 'abierta'
);

CREATE TABLE IF NOT EXISTS readings (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    serial                TEXT NOT NULL REFERENCES batteries(serial),
    session_id            INTEGER REFERENCES sessions(id),
    measured_at           TEXT NOT NULL,
    health_pct            REAL,
    capacity_mah          REAL,
    present_charge_mah    REAL,
    cumulative_charge_mah REAL,
    cycles_equiv          REAL,
    level_pct             REAL,
    voltage_mv            REAL,
    temp_c                REAL,
    error_status          INTEGER,
    device_serial         TEXT,
    source                TEXT DEFAULT 'manual',
    notes                 TEXT
);

CREATE INDEX IF NOT EXISTS idx_readings_serial ON readings(serial, measured_at);
"""

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "baterias-zebra")


# --------------------------------------------------------------------------
# base de datos
# --------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def ensure_column(con, table, column, declaration):
    columns = [row[1] for row in con.execute(f"PRAGMA table_info({table})")]
    if column not in columns:
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    ensure_column(con, "readings", "session_id", "INTEGER REFERENCES sessions(id)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_readings_session ON readings(session_id)")
    con.commit()
    con.close()


# --------------------------------------------------------------------------
# utilidades
# --------------------------------------------------------------------------
def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def parse_datetime(value):
    if not value:
        return now_iso()
    value = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).replace(microsecond=0).isoformat(sep=" ")
        except ValueError:
            continue
    raise ValueError(f"fecha no reconocida: {value!r}")


def to_float(value):
    if value is None or value == "":
        return None
    text = str(value).replace(",", ".")
    for junk in ("mAh", "mV", "%", "°C", " "):
        text = text.replace(junk, "")
    try:
        return float(text)
    except ValueError:
        return None


def to_int(value):
    number = to_float(value)
    return int(number) if number is not None else None


def cycles_from(capacity, cumulative):
    if capacity and cumulative and capacity > 0:
        return round(cumulative / capacity, 1)
    return None


def status_of(health, threshold):
    if health is None:
        return "sin_dato", "Sin datos"
    threshold = threshold or DEFAULT_THRESHOLD
    if health <= threshold:
        return "cambiar", "Cambiar"
    if health <= threshold + WATCH_MARGIN:
        return "vigilar", "Vigilar"
    return "ok", "OK"


def upsert_battery(db, serial, **fields):
    serial = (serial or "").strip()
    if not serial:
        raise ValueError("la serie de la batería es obligatoria")
    row = db.execute("SELECT * FROM batteries WHERE serial = ?", (serial,)).fetchone()
    if row is None:
        db.execute(
            "INSERT INTO batteries (serial, part_number, manufacture_date, model, threshold, notes, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (serial, fields.get("part_number"), fields.get("manufacture_date"),
             fields.get("model"), fields.get("threshold") or DEFAULT_THRESHOLD,
             fields.get("notes"), now_iso()),
        )
    else:
        updates = {k: v for k, v in fields.items() if v not in (None, "")}
        if updates:
            sets = ", ".join(f"{k} = ?" for k in updates)
            db.execute(f"UPDATE batteries SET {sets} WHERE serial = ?",
                       (*updates.values(), serial))
    return serial


def add_reading(db, data) -> int:
    serial = upsert_battery(
        db, data.get("serial"),
        part_number=data.get("part_number"),
        manufacture_date=data.get("manufacture_date"),
        model=data.get("model"),
    )
    capacity = to_float(data.get("capacity_mah"))
    cumulative = to_float(data.get("cumulative_charge_mah"))
    cur = db.execute(
        "INSERT INTO readings (serial, session_id, measured_at, health_pct, capacity_mah,"
        " present_charge_mah, cumulative_charge_mah, cycles_equiv, level_pct,"
        " voltage_mv, temp_c, error_status, device_serial, source, notes)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            serial,
            to_int(data.get("session_id")),
            parse_datetime(data.get("measured_at")),
            to_float(data.get("health_pct")),
            capacity,
            to_float(data.get("present_charge_mah")),
            cumulative,
            cycles_from(capacity, cumulative),
            to_float(data.get("level_pct")),
            to_float(data.get("voltage_mv")),
            to_float(data.get("temp_c")),
            to_float(data.get("error_status")),
            data.get("device_serial") or None,
            data.get("source") or "manual",
            data.get("notes") or None,
        ),
    )
    db.commit()
    return cur.lastrowid


LATEST_SQL = """
SELECT b.serial, b.part_number, b.model, b.manufacture_date, b.threshold, b.notes,
       r.health_pct, r.measured_at, r.capacity_mah, r.cumulative_charge_mah,
       r.cycles_equiv, r.device_serial, r.level_pct
FROM batteries b
LEFT JOIN readings r ON r.id = (
    SELECT id FROM readings WHERE serial = b.serial
    ORDER BY measured_at DESC, id DESC LIMIT 1
)
"""


def latest_rows(db):
    rows = []
    for row in db.execute(LATEST_SQL + " ORDER BY b.serial"):
        item = dict(row)
        item["status"], item["status_label"] = status_of(item["health_pct"], item["threshold"])
        rows.append(item)
    return rows


def build_summary(rows):
    summary = {"total": len(rows), "ok": 0, "vigilar": 0, "cambiar": 0, "sin_dato": 0}
    for row in rows:
        summary[row["status"]] += 1
    summary.update(buy_list(rows))
    return summary


def buy_list(rows):
    compra = {}
    for row in rows:
        if row["status"] == "cambiar":
            key = row["part_number"] or "Sin número de parte"
            entry = compra.setdefault(key, {"part_number": key, "cantidad": 0, "series": []})
            entry["cantidad"] += 1
            entry["series"].append(row["serial"])
    items = sorted(compra.values(), key=lambda e: -e["cantidad"])
    return {"compra": items, "a_comprar": sum(e["cantidad"] for e in items)}


# --------------------------------------------------------------------------
# sesiones de análisis
# --------------------------------------------------------------------------
def create_session(db, name=None, station=None):
    cur = db.execute(
        "INSERT INTO sessions (name, station, started_at, status) VALUES (?, ?, ?, 'abierta')",
        (name or None, station or STATION_NAME, now_iso()),
    )
    db.commit()
    return cur.lastrowid


def get_session(db, session_id):
    row = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row) if row else None


def set_session_status(db, session_id, status):
    closed_at = now_iso() if status == "cerrada" else None
    db.execute("UPDATE sessions SET status = ?, closed_at = ? WHERE id = ?",
               (status, closed_at, session_id))
    db.commit()


def session_stats(db, session_id):
    rows = [dict(r) for r in db.execute(
        "SELECT r.serial, r.health_pct, r.measured_at, r.cycles_equiv,"
        "       b.part_number, b.threshold"
        " FROM readings r JOIN batteries b ON b.serial = r.serial"
        " WHERE r.session_id = ? ORDER BY r.id", (session_id,))]

    stats = {"mediciones": len(rows), "ok": 0, "vigilar": 0, "cambiar": 0, "sin_dato": 0}
    ultima = {}
    for row in rows:
        status, _ = status_of(row["health_pct"], row["threshold"])
        stats[status] += 1
        ultima[row["serial"]] = {
            "serial": row["serial"],
            "part_number": row["part_number"],
            "health_pct": row["health_pct"],
            "cycles_equiv": row["cycles_equiv"],
            "measured_at": row["measured_at"],
            "status": status,
        }
    baterias = sorted(ultima.values(), key=lambda b: b["serial"])
    stats["baterias"] = baterias
    stats["distintas"] = len(baterias)
    stats.update(buy_list(baterias))
    return stats


def recent_sessions(db, limit=10):
    return [dict(r) for r in db.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM readings r WHERE r.session_id = s.id) AS mediciones"
        " FROM sessions s ORDER BY s.id DESC LIMIT ?", (limit,))]


# --------------------------------------------------------------------------
# acceso (solo si se configura APP_PASSWORD)
# --------------------------------------------------------------------------
@app.context_processor
def inject_flags():
    return {"auth_activa": bool(APP_PASSWORD)}


@app.before_request
def require_login():
    if not APP_PASSWORD:
        return None
    if request.endpoint in ("login", "static"):
        return None
    # la terminal no tiene sesión: se autentica con la llave de API
    if request.path.startswith("/api/") and API_KEY:
        if request.headers.get("X-Api-Key") == API_KEY:
            return None
    if session.get("auth"):
        return None
    return redirect(url_for("login", next=request.path))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not APP_PASSWORD:
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        if request.form.get("password") == APP_PASSWORD:
            session["auth"] = True
            return redirect(request.args.get("next") or url_for("index"))
        error = "Contraseña incorrecta"
    return render_template("login.html", error=error)


@app.post("/logout")
def logout():
    session.pop("auth", None)
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# panel
# --------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    rows = latest_rows(db)
    return render_template("index.html", rows=rows, resumen=build_summary(rows),
                           sesiones=recent_sessions(db))


@app.route("/bateria/<serial>")
def battery_detail(serial):
    db = get_db()
    battery = db.execute("SELECT * FROM batteries WHERE serial = ?", (serial,)).fetchone()
    if battery is None:
        flash(f"No existe la batería {serial}")
        return redirect(url_for("index"))
    history = [dict(r) for r in db.execute(
        "SELECT * FROM readings WHERE serial = ? ORDER BY measured_at", (serial,))]
    for item in history:
        item["status"], item["status_label"] = status_of(
            item["health_pct"], battery["threshold"])
    return render_template("battery.html", battery=dict(battery), history=history)


# --------------------------------------------------------------------------
# estación de medición (la pantalla que se usa en la TRF)
# --------------------------------------------------------------------------
@app.route("/estacion")
def station_home():
    db = get_db()
    abiertas = [dict(r) for r in db.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM readings r WHERE r.session_id = s.id) AS mediciones"
        " FROM sessions s WHERE s.status = 'abierta' ORDER BY s.id DESC")]
    return render_template("estacion_inicio.html", abiertas=abiertas, estacion=STATION_NAME)


@app.post("/estacion/iniciar")
def station_start():
    db = get_db()
    session_id = create_session(db, name=request.form.get("name"), station=STATION_NAME)
    return redirect(url_for("station_session", session_id=session_id))


@app.route("/estacion/<int:session_id>")
def station_session(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None:
        flash("Ese análisis no existe")
        return redirect(url_for("station_home"))
    if session["status"] == "cerrada":
        return redirect(url_for("station_closing", session_id=session_id))
    stats = session_stats(db, session_id)
    ultimas = [dict(r) for r in db.execute(
        "SELECT serial, health_pct, measured_at FROM readings"
        " WHERE session_id = ? ORDER BY id DESC LIMIT 6", (session_id,))]
    return render_template("estacion.html", sesion=session, stats=stats, ultimas=ultimas)


@app.post("/estacion/<int:session_id>/medir")
def station_measure(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None or session["status"] == "cerrada":
        return redirect(url_for("station_home"))
    try:
        add_reading(db, {**request.form.to_dict(),
                         "session_id": session_id,
                         "source": "estacion",
                         "device_serial": request.form.get("device_serial") or session["station"]})
        serial = request.form.get("serial", "").strip().upper()
        health = request.form.get("health_pct", "").strip()
        flash(f"Guardado · {serial} · {health} %")
    except ValueError as exc:
        flash(f"Error: {exc}")
    return redirect(url_for("station_session", session_id=session_id))


@app.post("/estacion/<int:session_id>/terminar")
def station_finish(session_id):
    db = get_db()
    if get_session(db, session_id) is None:
        return redirect(url_for("station_home"))
    set_session_status(db, session_id, "cerrada")
    return redirect(url_for("station_closing", session_id=session_id))


@app.route("/estacion/<int:session_id>/cierre")
def station_closing(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None:
        flash("Ese análisis no existe")
        return redirect(url_for("station_home"))
    return render_template("estacion_cierre.html", sesion=session,
                           stats=session_stats(db, session_id))


@app.post("/estacion/<int:session_id>/seguir")
def station_continue(session_id):
    db = get_db()
    if get_session(db, session_id) is not None:
        set_session_status(db, session_id, "abierta")
    return redirect(url_for("station_session", session_id=session_id))


@app.post("/estacion/<int:session_id>/cerrar")
def station_close(session_id):
    db = get_db()
    if get_session(db, session_id) is not None:
        set_session_status(db, session_id, "cerrada")
    flash("Análisis cerrado. Los datos ya quedaron guardados.")
    return redirect(url_for("index"))


# --------------------------------------------------------------------------
# carga de datos manual
# --------------------------------------------------------------------------
@app.post("/mediciones")
def create_reading():
    db = get_db()
    try:
        add_reading(db, request.form.to_dict())
        flash(f"Medición guardada para {request.form.get('serial', '').strip()}")
    except ValueError as exc:
        flash(f"Error: {exc}")
    return redirect(url_for("index"))


@app.route("/importar", methods=["POST"])
def import_csv():
    upload = request.files.get("archivo")
    if not upload or not upload.filename:
        flash("Selecciona un archivo CSV")
        return redirect(url_for("index"))
    text = upload.read().decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    db = get_db()
    count, errors = 0, 0
    for raw in csv.DictReader(io.StringIO(text), dialect=dialect):
        row = {(k or "").strip().lower(): v for k, v in raw.items()}
        if not row.get("serial"):
            continue
        try:
            add_reading(db, {**row, "source": row.get("source") or "csv"})
            count += 1
        except ValueError:
            errors += 1
    flash(f"Importadas {count} mediciones" + (f", {errors} con error" if errors else ""))
    return redirect(url_for("index"))


@app.route("/export.csv")
def export_csv():
    db = get_db()
    session_id = request.args.get("sesion", type=int)
    if session_id:
        rows = [dict(r) for r in db.execute(
            "SELECT r.serial, b.part_number, b.model, b.manufacture_date, r.health_pct,"
            "       r.capacity_mah, r.cumulative_charge_mah, r.cycles_equiv,"
            "       r.measured_at, r.device_serial, b.threshold"
            " FROM readings r JOIN batteries b ON b.serial = r.serial"
            " WHERE r.session_id = ? ORDER BY r.id", (session_id,))]
        for row in rows:
            row["status_label"] = status_of(row["health_pct"], row["threshold"])[1]
        filename = f"analisis_{session_id}.csv"
    else:
        rows = latest_rows(db)
        filename = "vida_baterias.csv"

    buffer = io.StringIO()
    fields = ["serial", "part_number", "model", "manufacture_date", "health_pct",
              "capacity_mah", "cumulative_charge_mah", "cycles_equiv",
              "measured_at", "status_label", "device_serial"]
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# --------------------------------------------------------------------------
# respaldo en Excel
# --------------------------------------------------------------------------
HEADER_FILL = "16222E"
STATUS_FILL = {"ok": "E3F5EA", "vigilar": "FDF1D9", "cambiar": "FBE4E1", "sin_dato": "EEF1F4"}


def _write_header(ws, headers, widths):
    ws.append(headers)
    for index in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=index)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def _paint_status(ws, column, row, status):
    fill = STATUS_FILL.get(status)
    if fill:
        ws.cell(row=row, column=column).fill = PatternFill("solid", fgColor=fill)


@app.route("/export.xlsx")
def export_xlsx():
    if Workbook is None:
        return Response("Falta la librería openpyxl (pip install openpyxl)", status=500)
    db = get_db()
    rows = latest_rows(db)
    summary = build_summary(rows)
    wb = Workbook()

    # --- hoja 1: resumen y lista de compra ---
    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "Control de baterías · Zebra MC3300 / MC330L"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "Generado"
    ws["B2"] = now_iso()
    datos = [("Baterías", summary["total"]), ("En buen estado", summary["ok"]),
             ("Vigilar", summary["vigilar"]), ("Para cambiar", summary["cambiar"])]
    for offset, (label, value) in enumerate(datos, start=4):
        ws.cell(row=offset, column=1, value=label).font = Font(bold=True)
        ws.cell(row=offset, column=2, value=value)
    ws["A9"] = "Lista de compra"
    ws["A9"].font = Font(bold=True, size=12)
    for index in range(1, 4):
        cell = ws.cell(row=10, column=index)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
    ws.cell(row=10, column=1, value="Número de parte")
    ws.cell(row=10, column=2, value="Cantidad")
    ws.cell(row=10, column=3, value="Series")
    for offset, item in enumerate(summary["compra"], start=11):
        ws.cell(row=offset, column=1, value=item["part_number"])
        ws.cell(row=offset, column=2, value=item["cantidad"])
        ws.cell(row=offset, column=3, value=", ".join(item["series"]))
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 60

    # --- hoja 2: última medición de cada batería ---
    ws = wb.create_sheet("Baterias")
    _write_header(ws, ["Serie", "N° parte", "Modelo", "Fabricación", "Vida %",
                       "Estado", "Ciclos eq.", "Capacidad (mAh)",
                       "Carga acumulada (mAh)", "Última medición", "TRF", "Umbral %"],
                  [14, 18, 10, 13, 9, 12, 11, 15, 21, 20, 12, 10])
    for row in rows:
        ws.append([row["serial"], row["part_number"], row["model"],
                   row["manufacture_date"], row["health_pct"], row["status_label"],
                   row["cycles_equiv"], row["capacity_mah"],
                   row["cumulative_charge_mah"], row["measured_at"],
                   row["device_serial"], row["threshold"]])
        _paint_status(ws, 6, ws.max_row, row["status"])

    # --- hoja 3: todas las mediciones ---
    ws = wb.create_sheet("Mediciones")
    _write_header(ws, ["Serie", "Fecha", "Vida %", "Capacidad (mAh)",
                       "Carga acumulada (mAh)", "Ciclos eq.", "Nivel %",
                       "Voltaje (mV)", "Temp (°C)", "TRF", "Origen"],
                  [14, 20, 9, 15, 21, 11, 10, 12, 11, 12, 12])
    for row in db.execute("SELECT * FROM readings ORDER BY serial, measured_at"):
        ws.append([row["serial"], row["measured_at"], row["health_pct"],
                   row["capacity_mah"], row["cumulative_charge_mah"],
                   row["cycles_equiv"], row["level_pct"], row["voltage_mv"],
                   row["temp_c"], row["device_serial"], row["source"]])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    filename = f"respaldo_baterias_{datetime.now():%Y%m%d}.xlsx"
    return Response(
        buffer.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# --------------------------------------------------------------------------
# API (para la terminal y para integraciones)
# --------------------------------------------------------------------------
@app.get("/api/baterias")
def api_batteries():
    db = get_db()
    return jsonify(latest_rows(db))


@app.post("/api/mediciones")
def api_create_reading():
    payload = request.get_json(silent=True) or request.form.to_dict()
    db = get_db()
    try:
        reading_id = add_reading(db, {**payload, "source": payload.get("source") or "api"})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    row = dict(db.execute(LATEST_SQL + " WHERE b.serial = ?",
                          (payload.get("serial"),)).fetchone())
    row["status"], row["status_label"] = status_of(row["health_pct"], row["threshold"])
    return jsonify({"ok": True, "id": reading_id, "bateria": row}), 201


@app.post("/api/sesiones")
def api_create_session():
    payload = request.get_json(silent=True) or request.form.to_dict()
    db = get_db()
    session_id = create_session(db, payload.get("name"), payload.get("station"))
    return jsonify({"ok": True, "sesion": get_session(db, session_id)}), 201


@app.get("/api/sesiones/<int:session_id>")
def api_session(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None:
        return jsonify({"ok": False, "error": "sesión no encontrada"}), 404
    return jsonify({"ok": True, "sesion": session, "resumen": session_stats(db, session_id)})


@app.post("/api/sesiones/<int:session_id>/mediciones")
def api_session_reading(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None:
        return jsonify({"ok": False, "error": "sesión no encontrada"}), 404
    if session["status"] == "cerrada":
        return jsonify({"ok": False, "error": "la sesión está cerrada"}), 409
    payload = request.get_json(silent=True) or request.form.to_dict()
    try:
        add_reading(db, {**payload, "session_id": session_id,
                         "source": payload.get("source") or "estacion",
                         "device_serial": payload.get("device_serial") or session["station"]})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    stats = session_stats(db, session_id)
    return jsonify({"ok": True, "mediciones": stats["mediciones"],
                    "baterias_distintas": stats["distintas"]}), 201


@app.post("/api/sesiones/<int:session_id>/cerrar")
def api_close_session(session_id):
    db = get_db()
    session = get_session(db, session_id)
    if session is None:
        return jsonify({"ok": False, "error": "sesión no encontrada"}), 404
    set_session_status(db, session_id, "cerrada")
    return jsonify({
        "ok": True,
        "mensaje": "El análisis está listo",
        "opciones": ["seguir", "cerrar"],
        "sesion": get_session(db, session_id),
        "resumen": session_stats(db, session_id),
    })


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
