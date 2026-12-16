"""Registro central de vida útil de baterías Zebra (MC3300 / MC330L).

Guarda una medición por batería y por fecha, y calcula la lista de compra.
Los datos se pueden cargar de tres formas: formulario web, CSV del Excel
actual, o POST desde la propia terminal.
"""

from __future__ import annotations

import csv
import io
import os
import sqlite3
from datetime import datetime

from flask import (Flask, Response, flash, g, jsonify, redirect,
                   render_template, request, url_for)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("BATTERY_DB", os.path.join(BASE_DIR, "baterias.db"))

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

CREATE TABLE IF NOT EXISTS readings (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    serial                TEXT NOT NULL REFERENCES batteries(serial),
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


def init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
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
        notes=None,
    )
    capacity = to_float(data.get("capacity_mah"))
    cumulative = to_float(data.get("cumulative_charge_mah"))
    cur = db.execute(
        "INSERT INTO readings (serial, measured_at, health_pct, capacity_mah,"
        " present_charge_mah, cumulative_charge_mah, cycles_equiv, level_pct,"
        " voltage_mv, temp_c, error_status, device_serial, source, notes)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            serial,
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
    compra = {}
    for row in rows:
        if row["status"] == "cambiar":
            key = row["part_number"] or "Sin número de parte"
            entry = compra.setdefault(key, {"part_number": key, "cantidad": 0, "series": []})
            entry["cantidad"] += 1
            entry["series"].append(row["serial"])
    summary["compra"] = sorted(compra.values(), key=lambda e: -e["cantidad"])
    summary["a_comprar"] = sum(e["cantidad"] for e in compra.values())
    return summary


# --------------------------------------------------------------------------
# vistas
# --------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    rows = latest_rows(db)
    return render_template("index.html", rows=rows, resumen=build_summary(rows))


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


@app.route("/mediciones", methods=["POST"])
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
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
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
    rows = latest_rows(db)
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
        headers={"Content-Disposition": "attachment; filename=vida_baterias.csv"},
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
    row = dict(db.execute(LATEST_SQL + " WHERE b.serial = ?", (payload.get("serial"),)).fetchone())
    row["status"], row["status_label"] = status_of(row["health_pct"], row["threshold"])
    return jsonify({"ok": True, "id": reading_id, "bateria": row}), 201


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
