# Control de baterías Zebra (MC3300 / MC330L)

Registro central de la vida útil de las baterías de las terminales (TRF), para
dejar de anotar el dato a mano en Excel y saber cuándo comprar.

## Qué dato se guarda

El que muestra la app **Battery Manager** de la terminal, campo
**`Battery health percentage`** (por ejemplo `90 %`). Es el mismo valor que se
anotaba en el Excel.

Campos que la app muestra y que este sistema guarda:

| Campo de la app | Se guarda como |
| --- | --- |
| Battery serial number | `serial` (clave de la batería) |
| Battery health percentage | `health_pct` |
| Battery part number | `part_number` |
| Battery manufacture date | `manufacture_date` |
| Battery present capacity | `capacity_mah` |
| Battery total cumulative charge | `cumulative_charge_mah` |
| Battery present charge | `present_charge_mah` |
| Battery Level | `level_pct` |
| Battery voltage | `voltage_mv` |
| Battery temperature | `temp_c` |
| Battery error status | `error_status` |
| % decommission threshold | `threshold` (80 % por defecto) |

**Ciclos equivalentes** no lo muestra la app; se calcula como
`carga acumulada / capacidad actual`. Para la batería `T1057` de la muestra:
`771479 / 5499 = 140.3`.

## Cómo se calcula el estado

| Estado | Regla |
| --- | --- |
| Cambiar | vida ≤ umbral (80 %) |
| Vigilar | vida ≤ umbral + 5 puntos |
| OK | vida > umbral + 5 puntos |

La **lista de compra** agrupa las baterías en estado *Cambiar* por número de
parte. Ese es el dato que se informa a la empresa.

## Arrancar

```bash
pip install -r requirements.txt
python app.py
```

Abre `http://localhost:8000`. La base es un archivo SQLite (`baterias.db`) que
se crea solo la primera vez.

## Tres formas de cargar datos

1. **Formulario web** — panel → *Nueva medición*.
2. **CSV del Excel actual** — panel → *Importar el Excel actual*.
   Columnas mínimas: `serial, health_pct`. Opcionales: `measured_at,
   part_number, model, capacity_mah, cumulative_charge_mah, device_serial`.
3. **API desde la terminal** — ver abajo.

## API

Enviar una medición (es el contrato que va a usar la app de la terminal):

```bash
curl -X POST http://SERVIDOR:8000/api/mediciones \
  -H "Content-Type: application/json" \
  -d '{"serial":"T1057","health_pct":90,"part_number":"BT-000375-00",
       "model":"MC3300","capacity_mah":5499,"cumulative_charge_mah":771479,
       "device_serial":"TRF-002"}'
```

Consultar el estado de todas las baterías:

```bash
curl http://SERVIDOR:8000/api/baterias
```

## Próximo paso: que la terminal envíe el dato sola

El objetivo final es que, al poner la batería en la TRF, la serie y la vida
lleguen solas a este registro. Para eso hay que confirmar en un equipo real de
dónde lee la app esos valores. Los nombres de campo de la app coinciden con los
parámetros del **MX Battery Manager** de Zebra, así que hay dos caminos:

1. **Consultar MX Battery Manager** desde una app mínima y hacer `POST` a
   `/api/mediciones`. Es el camino limpio: sin intervención humana.
2. **Leer el reporte que exporta el Device Diagnostic Tool (DDT)** y subirlo.
   Funciona sin desarrollar app, pero requiere exportar en cada terminal.

Antes de escribir la app hay que verificar en un MC3300 el nombre exacto del
paquete de Battery Manager y si responde a la consulta de MX.

## Nota sobre los datos de ejemplo

`datos_ejemplo.csv` mezcla una medición real (serie `T1057`) con cinco filas
inventadas (`T1002` a `T1006`) para mostrar la lista de compra. Bórralas antes
de usar el sistema en producción.
