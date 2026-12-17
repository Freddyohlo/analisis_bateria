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
import secrets
import shutil
import sqlite3
import zipfile
from datetime import datetime

from flask import (Flask, Response, flash, g, jsonify, redirect,
                   render_template, request, send_file, url_for)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # el Excel es opcional
    Workbook = None


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH_POR_DEFECTO = os.path.join(BASE_DIR, "datos", "baterias.db")


def _resolver_db() -> str:
    """En Vercel el disco es de solo lectura salvo /tmp: se trabaja sobre una
    copia temporal de la base incluida en el despliegue."""
    configurada = os.environ.get("BATTERY_DB")
    if configurada:
        return configurada
    if os.environ.get("VERCEL"):
        temporal = "/tmp/baterias.db"
        if not os.path.exists(temporal) and os.path.exists(DB_PATH_POR_DEFECTO):
            shutil.copyfile(DB_PATH_POR_DEFECTO, temporal)
        return temporal
    return DB_PATH_POR_DEFECTO


DB_PATH = _resolver_db()
APK_PATH = os.path.join(BASE_DIR, "android", "LectorBateria.apk")
STATION_NAME = os.environ.get("STATION_NAME", "TRF-01")
VERSION = "1.10"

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
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    ensure_column(con, "readings", "session_id", "INTEGER REFERENCES sessions(id)")
    ensure_column(con, "sessions", "expected", "INTEGER")
    ensure_column(con, "sessions", "token", "TEXT")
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
    """Las que hay que cambiar y las que no reportan datos cuentan igual: hay
    que reemplazarlas. Se guarda aparte cuantas son por falta de datos."""
    compra = {}
    for row in rows:
        if row["status"] in ("cambiar", "sin_dato"):
            key = row["part_number"] or "Sin número de parte"
            entry = compra.setdefault(key, {"part_number": key, "cantidad": 0,
                                            "series": [], "sin_datos": 0})
            entry["cantidad"] += 1
            entry["series"].append(row["serial"])
            if row["status"] == "sin_dato":
                entry["sin_datos"] += 1
    items = sorted(compra.values(), key=lambda e: -e["cantidad"])
    return {"compra": items, "a_comprar": sum(e["cantidad"] for e in items)}


# --------------------------------------------------------------------------
# sesiones de análisis
# --------------------------------------------------------------------------
def create_session(db, name=None, station=None, expected=None):
    cur = db.execute(
        "INSERT INTO sessions (name, station, started_at, status, expected)"
        " VALUES (?, ?, ?, 'abierta', ?)",
        (name or None, station or STATION_NAME, now_iso(), to_int(expected)),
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
        "       r.capacity_mah, b.part_number, b.threshold"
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
            "capacity_mah": row["capacity_mah"],
            "cycles_equiv": row["cycles_equiv"],
            "measured_at": row["measured_at"],
            "status": status,
            "status_label": status_of(row["health_pct"], row["threshold"])[1],
        }
    baterias = sorted(ultima.values(), key=lambda b: b["serial"])
    stats["baterias"] = baterias
    stats["distintas"] = len(baterias)
    sesion = get_session(db, session_id) or {}
    esperadas = sesion.get("expected")
    stats["expected"] = esperadas
    stats["faltan"] = (esperadas - len(baterias)) if esperadas else None
    stats["avance"] = (round(len(baterias) * 100.0 / esperadas)
                       if esperadas else None)
    stats.update(buy_list(baterias))
    return stats


def recent_sessions(db, limit=10):
    return [dict(r) for r in db.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM readings r WHERE r.session_id = s.id) AS mediciones"
        " FROM sessions s ORDER BY s.id DESC LIMIT ?", (limit,))]


# --------------------------------------------------------------------------
# panel
# --------------------------------------------------------------------------
@app.context_processor
def inject_version():
    return {"version": VERSION}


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
    session_id = create_session(db, name=request.form.get("name"),
                                station=STATION_NAME,
                                expected=request.form.get("expected"))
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
# reporte en Excel
# --------------------------------------------------------------------------
COLOR_CABECERA = "2F3A45"
COLOR_ESTADO = {"ok": "E6F2EA", "vigilar": "FBF0DC", "cambiar": "F7E3E1", "sin_dato": "E4E7EA"}


def _encabezado(ws, titulos, anchos):
    ws.append(titulos)
    for i in range(1, len(titulos) + 1):
        celda = ws.cell(row=1, column=i)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=COLOR_CABECERA)
        celda.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho


@app.route("/export.xlsx")
def export_xlsx():
    if Workbook is None:
        return Response("Falta la librería openpyxl (pip install openpyxl)", status=500)
    db = get_db()
    filas = latest_rows(db)
    resumen = build_summary(filas)
    wb = Workbook()

    ws = wb.active
    ws.title = "Resumen"
    ws["A1"] = "Control de baterías · Zebra MC3300"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "Generado"
    ws["B2"] = now_iso()
    datos = [("Baterías", resumen["total"]), ("En buen estado", resumen["ok"]),
             ("Vigilar", resumen["vigilar"]), ("Para cambiar", resumen["cambiar"]),
             ("Sin datos", resumen["sin_dato"]), ("Total a comprar", resumen["a_comprar"])]
    for pos, (etiqueta, valor) in enumerate(datos, start=4):
        ws.cell(row=pos, column=1, value=etiqueta).font = Font(bold=True)
        ws.cell(row=pos, column=2, value=valor)

    ws["A12"] = "Lista de compra"
    ws["A12"].font = Font(bold=True, size=12)
    _encabezado_fila = ["Número de parte", "Cantidad", "Sin datos", "Series"]
    for i, titulo in enumerate(_encabezado_fila, start=1):
        celda = ws.cell(row=13, column=i, value=titulo)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=COLOR_CABECERA)
    for pos, item in enumerate(resumen["compra"], start=14):
        ws.cell(row=pos, column=1, value=item["part_number"])
        ws.cell(row=pos, column=2, value=item["cantidad"])
        ws.cell(row=pos, column=3, value=item.get("sin_datos", 0))
        ws.cell(row=pos, column=4, value=", ".join(item["series"]))
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 70

    ws = wb.create_sheet("Baterias")
    _encabezado(ws, ["Serie", "N° parte", "Modelo", "Vida %", "Estado",
                     "Capacidad (mAh)", "Última medición", "TRF"],
                [14, 18, 10, 9, 12, 15, 20, 12])
    for fila in filas:
        ws.append([fila["serial"], fila["part_number"], fila["model"],
                   fila["health_pct"], fila["status_label"],
                   fila["capacity_mah"], fila["measured_at"], fila["device_serial"]])
        relleno = COLOR_ESTADO.get(fila["status"])
        if relleno:
            ws.cell(row=ws.max_row, column=5).fill = PatternFill("solid", fgColor=relleno)

    ws = wb.create_sheet("Mediciones")
    _encabezado(ws, ["Serie", "Fecha", "Vida %", "Capacidad (mAh)", "Nivel %",
                     "Voltaje (mV)", "Temp (°C)", "TRF", "Origen"],
                [14, 20, 9, 15, 10, 12, 11, 12, 12])
    for fila in db.execute("SELECT * FROM readings ORDER BY serial, measured_at"):
        ws.append([fila["serial"], fila["measured_at"], fila["health_pct"],
                   fila["capacity_mah"], fila["level_pct"], fila["voltage_mv"],
                   fila["temp_c"], fila["device_serial"], fila["source"]])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    nombre = f"baterias_{datetime.now():%Y%m%d}.xlsx"
    return Response(
        buffer.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={nombre}"},
    )


# --------------------------------------------------------------------------
# link para compartir el análisis como página
# --------------------------------------------------------------------------
@app.post("/estacion/<int:session_id>/compartir")
def station_share(session_id):
    db = get_db()
    sesion = get_session(db, session_id)
    if sesion is None:
        return redirect(url_for("station_home"))
    if not sesion.get("token"):
        db.execute("UPDATE sessions SET token = ? WHERE id = ?",
                   (secrets.token_urlsafe(8), session_id))
        db.commit()
    return redirect(url_for("station_closing", session_id=session_id))


@app.route("/r/<token>")
def reporte_compartido(token):
    db = get_db()
    fila = db.execute("SELECT * FROM sessions WHERE token = ?", (token,)).fetchone()
    if fila is None:
        return Response("Ese link no existe o fue desactivado.", status=404)
    sesion = dict(fila)
    return render_template("reporte.html", sesion=sesion,
                           stats=session_stats(db, sesion["id"]))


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
    session_id = create_session(db, payload.get("name"), payload.get("station"),
                                payload.get("expected"))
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


@app.post("/api/sesiones/<int:session_id>/seguir")
def api_continue_session(session_id):
    db = get_db()
    if get_session(db, session_id) is None:
        return jsonify({"ok": False, "error": "sesión no encontrada"}), 404
    set_session_status(db, session_id, "abierta")
    return jsonify({"ok": True, "sesion": get_session(db, session_id)})


EXTENSIONES_RAIZ = (".py", ".txt", ".md", ".bat", ".ps1", ".json", ".vercelignore")
CARPETAS_ZIP = ("templates", "static", "deploy", "android", "api")
CARPETAS_FUERA = {"build", "__pycache__", "datos", ".git"}


@app.route("/descargar/proyecto.zip")
def download_project():
    # ?sin_apk=1 entrega el proyecto sin el APK, por si el antivirus lo bloquea
    sin_apk = request.args.get("sin_apk") == "1"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for item in sorted(os.listdir(BASE_DIR)):
            ruta = os.path.join(BASE_DIR, item)
            if not os.path.isfile(ruta) or not item.endswith(EXTENSIONES_RAIZ):
                continue
            if item.endswith((".bat", ".ps1")):
                # cmd.exe corta los .bat con saltos de linea de Linux
                with open(ruta, "rb") as fh:
                    contenido = fh.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                z.writestr(item, contenido)
            else:
                z.write(ruta, item)
        for carpeta in CARPETAS_ZIP:
            for root, dirs, files in os.walk(os.path.join(BASE_DIR, carpeta)):
                dirs[:] = [d for d in dirs if d not in CARPETAS_FUERA]
                for nombre in files:
                    if nombre.endswith(".db"):
                        continue
                    if sin_apk and nombre.endswith(".apk"):
                        continue
                    completa = os.path.join(root, nombre)
                    z.write(completa, os.path.relpath(completa, BASE_DIR))
        if os.path.exists(DB_PATH):
            z.write(DB_PATH, "datos/baterias.db")
    buffer.seek(0)
    return Response(
        buffer.getvalue(),
        mimetype="application/zip",
        headers={"Content-Disposition":
                 f"attachment; filename=control-baterias-{VERSION}"
                 f"{'-sin-apk' if sin_apk else ''}.zip"},
    )


@app.route("/descargar/baterias.zip")
def download_project_alias():
    return download_project()


@app.route("/descargar/base")
def download_db():
    """Copia consistente de la base, aunque el servidor esté escribiendo.
    Se sirve como baterias.db para reemplazarla directo en el repo."""
    if not os.path.exists(DB_PATH):
        return Response("Todavía no hay base de datos", status=404)
    import tempfile

    descriptor, temporal = tempfile.mkstemp(suffix=".db")
    os.close(descriptor)
    origen = sqlite3.connect(DB_PATH)
    destino = sqlite3.connect(temporal)
    with destino:
        origen.backup(destino)
    destino.close()
    origen.close()
    try:
        with open(temporal, "rb") as fh:
            contenido = fh.read()
    finally:
        os.remove(temporal)
    return Response(
        contenido,
        mimetype="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename=baterias.db"},
    )


@app.route("/descargar/vercel.zip")
def download_vercel():
    """Paquete listo para Vercel: solo lo necesario y con la base del momento."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre in ("app.py", "requirements.txt", "vercel.json", ".vercelignore"):
            ruta = os.path.join(BASE_DIR, nombre)
            if os.path.exists(ruta):
                z.write(ruta, nombre)
        for carpeta in ("templates", "static", "api"):
            for root, dirs, files in os.walk(os.path.join(BASE_DIR, carpeta)):
                dirs[:] = [d for d in dirs if d not in CARPETAS_FUERA]
                for nombre in files:
                    completa = os.path.join(root, nombre)
                    z.write(completa, os.path.relpath(completa, BASE_DIR))
        with open(os.path.join(BASE_DIR, "publicar.bat"), "rb") as fh:
            contenido = fh.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        z.writestr("publicar.bat", contenido)
        if os.path.exists(DB_PATH):
            z.write(DB_PATH, "datos/baterias.db")
    buffer.seek(0)
    return Response(
        buffer.getvalue(),
        mimetype="application/zip",
        headers={"Content-Disposition":
                 f"attachment; filename=vercel-baterias-{VERSION}.zip"},
    )


@app.route("/app/lector.apk")
def download_app():
    if not os.path.exists(APK_PATH):
        return Response("El APK no está compilado todavía (corré android/build.sh)", status=404)
    return send_file(APK_PATH, mimetype="application/vnd.android.package-archive",
                     as_attachment=True, download_name="LectorBateria.apk")


if os.environ.get("VERCEL"):
    init_db()

if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
