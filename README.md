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
baterías, el historial de cada una y la lista de compra. Con muchas baterías
conviene usar los filtros por estado (*Todas / OK / Vigilar / Cambiar*) y el
buscador por serie o número de parte.

**Estación (`/estacion`)** — para la TRF que se deja fija midiendo. Es una
pantalla pensada para dedo y pantalla chica:

1. *Iniciar análisis* → abre una sesión. Se puede indicar **cuántas baterías
   vas a medir** para ver el avance (`12 de 150 · 8 %`).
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
| `PORT` | puerto (también se puede poner en `puerto.txt`) | `8000` |
| `STATION_NAME` | nombre de la TRF que aparece en la estación | `TRF-01` |
| `BATTERY_DB` | ruta del archivo de base de datos | `baterias.db` |

## Puesta en marcha (servidor definitivo)

El programa es el mismo en todos los casos. Lo único que cambia es la máquina
donde corre. La TRF solo necesita la URL.

### Opción A — PC de Windows en el depósito (para empezar)

1. Descargar el proyecto desde el panel (*Descargar el proyecto*) y descomprimir.
2. Instalar Python 3 desde python.org (marcar **Add Python to PATH**).
3. Doble clic en **`iniciar.bat`**. La primera vez crea el entorno y arranca.
   Al arrancar muestra el puerto y la IP de esa PC.
4. Abrir `http://localhost:8000` en esa PC para verificar.
5. Para que arranque solo al encender: clic derecho en `instalar-tarea.ps1` →
   *Ejecutar con PowerShell* (como Administrador).
6. Averiguar la IP de la PC (`ipconfig`) y usarla en la app de la TRF:
   `http://192.168.x.x:8000`.
7. Permitir el puerto en el Firewall: clic derecho en **`abrir-puerto.bat`** →
   *Ejecutar como administrador*.

#### Si el puerto 8000 ya está ocupado

Abrir **`puerto.txt`** con el Bloc de notas, cambiar el número (por ejemplo a
`8091`), guardar y volver a ejecutar `iniciar.bat`. Para ver qué puertos están
ocupados y cuáles libres, doble clic en **`ver-puertos.bat`**. El programa avisa con un
mensaje claro si el puerto está tomado. **Si cambiás el puerto, hay que
actualizar la URL en la app de la TRF.**

#### Si `iniciar.bat` abre y cierra rápido

El .bat escribe todo en **`arranque.log`** y deja la ventana abierta al final.
Los tres problemas más comunes:

1. **Python no instalado.** El .bat lo detecta y dice qué hacer. Instalar desde
   python.org tildando *Add Python to PATH*, y volver a ejecutar.
2. **Se ejecutó el .bat desde adentro del ZIP.** Windows deja mirar el ZIP sin
   descomprimir; ahí no funciona. Hay que extraerlo a una carpeta real
   (por ejemplo `C:\baterias`) y ejecutarlo desde ahí. El .bat lo detecta.
3. **Esa PC no tiene internet.** La primera vez baja Flask y waitress. Si no
   hay salida, falla la instalación (queda en el log).

Si nada de eso aplica, el archivo `arranque.log` tiene el error exacto.

### Opción B — Linux / VPS con systemd

```bash
sudo useradd -r -s /bin/bash baterias
sudo mkdir -p /opt/baterias && sudo chown baterias: /opt/baterias
# copiar el proyecto en /opt/baterias
cd /opt/baterias
sudo -u baterias python3 -m venv .venv
sudo -u baterias .venv/bin/pip install -r requirements.txt
sudo mkdir -p /opt/baterias/datos
sudo cp deploy/baterias.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now baterias
```

Para HTTPS, poner nginx o Caddy delante del puerto 8000.

### Opción C — Docker

```bash
cd deploy
mkdir -p datos          # acá va baterias.db
docker compose up -d --build
```

### Llevarse los datos a otro servidor

Es copiar **un archivo**: `baterias.db`. Se descarga desde el panel
(*Descargar el proyecto* lo incluye en `datos/`) y se coloca en la misma
carpeta en el servidor nuevo. No hay que exportar ni importar nada.

### Respaldo

```bash
./deploy/respaldo.sh /ruta/baterias.db /ruta/respaldos
```

Usa la API de backup de SQLite (copia consistente con el servidor andando) y
borra los respaldos de más de 30 días. Para dejarlo diario, agregar al cron:

```
0 23 * * * /opt/baterias/deploy/respaldo.sh >> /var/log/baterias-respaldo.log 2>&1
```

## Publicar en Vercel (link para compartir)

Cada despliegue **lleva los datos adentro**: el paquete incluye
`datos/baterias.db`, así que lo publicado muestra la última medición cargada.

### Publicar o actualizar

1. En el panel, descargar el paquete: `/descargar/vercel.zip`.
2. Descomprimirlo en una carpeta, por ejemplo `C:/publicar`.
3. Doble clic en **`publicar.bat`**. La primera vez pide iniciar sesión en
   Vercel y vincular el proyecto; después publica directo.
4. Vercel devuelve la URL pública. Esa es la que se comparte.

Para actualizar los datos: repetir los pasos. El paquete nuevo ya trae la base
del día y el despliegue reemplaza al anterior.

Requiere **Node.js** instalado (nodejs.org) la primera vez.

### Aviso: es una foto, no una base viva

En Vercel el disco es de solo lectura. El panel publicado muestra la base que
viajó en el despliegue:

- Ver panel, filtros, reporte y Excel: **sí**.
- Cargar mediciones desde la web publicada: **no** (se pierden).

Las mediciones se siguen cargando en la PC; Vercel es para **publicar el
resultado**. Para que sea editable en la nube hace falta una base externa
(Supabase, Neon) y adaptar la capa de datos.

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

- Panel → **Descargar base actual** → copia consistente de `baterias.db`
  (sirve aunque el servidor esté escribiendo). Es el archivo que se sube al
  repo para actualizar lo publicado en Vercel.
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

## App para la TRF (`android/`)

`android/LectorBateria.apk` es la app que se instala **solo en la TRF de
medición**. Lee la batería y la manda al análisis abierto.

### Instalar (una sola vez)

1. En la TRF, abrir el panel y tocar **App para la TRF (APK)** al pie de página
   (o entrar a `/app/lector.apk`).
2. Android va a pedir permitir instalar apps de origen desconocido: aceptar.
3. Abrir **Lector de bateria**.
4. Tocar **Configurar servidor**: escribir la URL del panel y tocar
   **Crear análisis** (el número se completa solo).

### Usar

Poner la batería → **Leer batería** → **Enviar al panel**.
Al terminar: **Terminar análisis** → aparece *El análisis está listo* con
**Seguir** o **Cerrar**.

### Cómo lee los datos

Prueba tres fuentes, en orden, y se queda con la que responda:

1. **MX Battery Manager** (`com.symbol.mxmf.cmd.query`), que es de donde la app
   Battery Manager saca los valores.
2. Los **extras del intent de batería** (`ACTION_BATTERY_CHANGED`).
3. **BatteryManager** del sistema.

La pantalla muestra al final **todos los datos crudos** que encontró, y hay un
botón **Compartir diagnóstico** para mandarlos. Si algún día no lee la serie o
la vida útil, ese texto dice exactamente qué expone el equipo y se ajusta el
mapeo en `MainActivity.aplicarDatos()`.

### Compilar

```bash
cd android && ./build.sh
```

Necesita JDK 17 y el SDK de Android (build-tools 34 y platform 33). El script
usa `aapt2 + javac + d8 + zipalign + apksigner`, sin Gradle.

## Nota sobre los datos de ejemplo

`datos_ejemplo.csv` mezcla una medición real (serie `T1057`) con cinco filas
inventadas (`T1002` a `T1006`) para mostrar la lista de compra. Bórralas antes
de usar el sistema en producción.
