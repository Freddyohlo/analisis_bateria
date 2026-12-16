# Control de baterías Zebra — estado del proyecto

App web (Flask + SQLite) + app Android para medir la vida útil de baterías
PowerPrecision+ de terminales Zebra MC3300x y decidir compras.

## Datos del entorno real (verificados en equipo, no suponer)
- Terminal: **Zebra MC3300x**. App del equipo: **Battery Manager 1.1.7**.
- La "vida útil" que se usa es **`Battery health percentage`** (la muestra la app
  del equipo). Umbral de descarte que trae la app: **80 %**.
- La app Android propia **sí lee** serie, vida y capacidad en ese equipo.
  **NO** obtiene la carga acumulada → los ciclos equivalentes quedan vacíos.
- Usuario: Freddy (español rioplatense). Prefiere pasos concretos y pocas preguntas.

## Decisiones tomadas
- **Sin contraseña** y **sin exportación Excel**: el panel publicado en línea es
  la única fuente. (Se habían agregado y el usuario pidió sacarlas.)
- Un solo equipo TRF como estación de medición; los datos se centralizan.
- Flujo de cierre: al terminar aparece "El análisis está listo" con Seguir/Cerrar.

## Trampas ya resueltas (no repetir el error)
- Los `.bat` para Windows **deben ir con CRLF**; con LF, cmd.exe cierra la
  ventana sin mensaje. El zip los convierte al generarse.
- `CREATE INDEX` sobre una columna nueva rompe si se ejecuta antes del
  `ALTER TABLE`: migrar la columna primero y crear el índice después.
- El APK se compila **sin Gradle**: aapt2 + javac + d8 + zipalign + apksigner
  (`android/build.sh`). Toolchain en `~/opt` (jdk17 + android-sdk 33/34).
  Se usa `-classpath android.jar` (NO `-bootclasspath`, que borra java.lang).
