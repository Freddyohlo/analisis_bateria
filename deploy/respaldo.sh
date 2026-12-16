#!/usr/bin/env bash
# Respaldo diario de la base. Usa la API de backup de SQLite (copia consistente
# aunque el servidor este escribiendo).
#
#   ./respaldo.sh [/ruta/baterias.db] [/ruta/respaldos]
#
# En cron (todos los dias a las 23:00):
#   0 23 * * * /opt/baterias/deploy/respaldo.sh >> /var/log/baterias-respaldo.log 2>&1

set -euo pipefail

ORIGEN="${1:-/opt/baterias/datos/baterias.db}"
DESTINO="${2:-/opt/baterias/respaldos}"
DIAS="${DIAS_RETENCION:-30}"

mkdir -p "$DESTINO"
FECHA="$(date +%Y%m%d-%H%M)"
ARCHIVO="$DESTINO/baterias-$FECHA.db"

python3 - "$ORIGEN" "$ARCHIVO" <<'PY'
import sqlite3, sys
origen, destino = sys.argv[1], sys.argv[2]
con_origen = sqlite3.connect(origen)
con_destino = sqlite3.connect(destino)
with con_destino:
    con_origen.backup(con_destino)
con_destino.close()
con_origen.close()
PY

find "$DESTINO" -name 'baterias-*.db' -mtime "+$DIAS" -delete

echo "$(date '+%F %T') respaldo OK -> $ARCHIVO"
