# Control de baterías Zebra (MC3300 / MC330L)

Registro central de la vida útil de las baterías de las terminales (TRF), para
dejar de anotar el dato a mano en Excel y saber cuándo comprar.

## Qué dato se guarda

El que muestra la app **Battery Manager** de la terminal, campo
**`Battery health percentage`** (por ejemplo `90 %`). Es el mismo valor que se
anotaba en el Excel.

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

## Dos pantallas

**Panel de escritorio (`/`)** — para el que decide la compra. Ve todas las
baterías, el historial de cada una y la lista de compra.

**Estación (`/estacion`)** — para la TRF que se deja fija midiendo. Es una
pantalla pensada para dedo y pantalla chica:

1. *Iniciar análisis* → abre una sesión.
2. Se carga batería por batería: **serie** + **vida útil** → *Guardar y
   siguiente*. El contador sube y el foco vuelve solo al campo de serie, así el
   lector de la terminal puede escanear sin tocar la pantalla.
3. Al terminar: *Terminar análisis* → aparece **"El análisis está listo"** con
   el resumen y dos opciones: **Seguir** (vuelve a la carga) o **Cerrar**
   (guarda y manda al panel).

## Arrancar

```bash
pip install -r requirements.txt
python app.py
```

Abre `http://localhost:8000`. La base es un archivo SQLite (`baterias.db`) que
se crea solo la primera vez.

Variables de entorno útiles:

| Variable | Para qué | Default |
| --- | --- | --- |
| `PORT` | puerto | `8000` |
| `STATION_NAME` | nombre de la TRF que aparece en la estación | `TRF-01` |
| `BATTERY_DB` | ruta del archivo de base de datos | `baterias.db` |
| `APP_PASSWORD` | si se define, pide contraseña para entrar | vacío (sin clave) |
| `API_KEY` | llave que usa la terminal para enviar datos por API | vacío |

## Ponerlo en línea

Si el panel va a estar accesible desde internet, hay que hacer dos cosas:

```bash
export APP_PASSWORD='la-clave-que-elijas'   # pide login
export API_KEY='llave-larga-y-random'       # la usa la TRF para enviar
python serve.py                             # servidor de producción (waitress)
```

`python app.py` es el servidor de desarrollo: sirve para probar, no para
publicar. Para producción va `python serve.py`.

Con `APP_PASSWORD` puesto, el panel pide contraseña y la API pide la cabecera
`X-Api-Key` con el valor de `API_KEY` (así la terminal no necesita sesión).

## Dónde viven los datos

Todo está en **un solo archivo**: `baterias.db` (SQLite). No hay servidor de
base de datos que administrar. Eso tiene consecuencias prácticas:

- **Respaldo** = copiar el archivo. Nada más.
- **Mudanza** = copiar el archivo a otra máquina.
- **Volumen**: aguanta sin problema cientos de baterías y decenas de miles de
  mediciones.

### Opciones de despliegue

| Opción | Qué implica | Cuándo conviene |
| --- | --- | --- |
| **PC en la red local** | Una PC/mini PC siempre encendida en el depósito. La TRF entra a `http://IP:8000/estacion` por Wi-Fi. | Empezar. Costo cero, no depende de internet. |
| **VPS en la nube** | Servidor chico (Hetzner, DigitalOcean, Lightsail) con dominio y HTTPS. | Si hay que consultar desde fuera del depósito o desde varias sedes. |
| **Base gestionada** (Supabase/Postgres) | La base la hostea un tercero y la app se adapta para hablar con ella. | Si quieren que TI administre la base y no un archivo. |
| **Zebra VisibilityIQ Foresight** | Servicio de Zebra para salud de baterías de toda la flota. | Si prefieren comprar hecho y tienen MDM. |

En las tres primeras opciones **el programa es el mismo**: cambia solo la
máquina donde corre. La terminal únicamente necesita la URL.

## Descargar los datos

- Panel → **Excel** → `/export.xlsx` con tres hojas: *Resumen* (totales y lista
  de compra), *Baterias* (última medición de cada una) y *Mediciones*
  (histórico completo). Es el respaldo para archivar o mandar por correo.
- Panel → *CSV* → todas las baterías con su última medición.
- Cada análisis → `Descargar este análisis (CSV)` → `/export.csv?sesion=N`.
- Todo lo que se ve en pantalla también está en `/api/baterias`.

## API

```bash
# abrir un análisis
curl -X POST http://SERVIDOR:8000/api/sesiones \
  -H "Content-Type: application/json" -d '{"name":"Turno mañana"}'

# cargar una batería en ese análisis
curl -X POST http://SERVIDOR:8000/api/sesiones/1/mediciones \
  -H "Content-Type: application/json" \
  -d '{"serial":"T1057","health_pct":90,"part_number":"BT-000375-00",
       "capacity_mah":5499,"cumulative_charge_mah":771479}'

# cerrar: devuelve el mensaje y las dos opciones
curl -X POST http://SERVIDOR:8000/api/sesiones/1/cerrar
```

La respuesta del cierre es literalmente el mensaje de la pantalla:

```json
{"ok": true, "mensaje": "El análisis está listo", "opciones": ["seguir", "cerrar"]}
```

## Lo que falta para que la TRF lea la batería sola

Hoy la estación **guía el trabajo y guarda centralizado**, pero la vida útil se
carga a mano (se lee en Battery Manager y se escribe). Para que la terminal la
lea sola hace falta una app mínima en el equipo.

El camino es una app mínima en la terminal que lea los valores y haga `POST` a
`/api/sesiones/<id>/mediciones` con la cabecera `X-Api-Key`.

Los nombres de campo de Battery Manager coinciden con los del **MX Battery
Manager** de Zebra, así que la app consulta MX y reenvía. Si en el equipo esa
consulta no devuelve los valores, la app muestra un diagnóstico con lo que sí
pudo leer, para ajustar el método.

## Nota sobre los datos de ejemplo

`datos_ejemplo.csv` mezcla una medición real (serie `T1057`) con cinco filas
inventadas (`T1002` a `T1006`) para mostrar la lista de compra. Bórralas antes
de usar el sistema en producción.
