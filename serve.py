"""Servidor de produccion (waitress).

El puerto sale de: variable PORT, si no de puerto.txt, si no 8000.
"""

import os

from waitress import serve

from app import app, init_db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUERTO_TXT = os.path.join(BASE_DIR, "puerto.txt")
PUERTO_DEFAULT = 8000


def puerto_configurado() -> int:
    valor = os.environ.get("PORT", "").strip()
    if valor.isdigit():
        return int(valor)
    if os.path.exists(PUERTO_TXT):
        with open(PUERTO_TXT, encoding="utf-8") as fh:
            for linea in fh:
                texto = linea.split("#", 1)[0].strip()
                if texto.isdigit():
                    return int(texto)
    return PUERTO_DEFAULT


if __name__ == "__main__":
    init_db()
    puerto = puerto_configurado()
    print("=" * 46)
    print(f"  Panel:    http://localhost:{puerto}")
    print(f"  Estacion: http://localhost:{puerto}/estacion")
    print("=" * 46)
    print()
    try:
        serve(app, host="0.0.0.0", port=puerto, threads=8)
    except OSError as exc:
        print()
        print(f"[ERROR] No se pudo usar el puerto {puerto}.")
        print(f"        Detalle: {exc}")
        print()
        print("Ese puerto esta ocupado por otro programa.")
        print(f"Abrí {PUERTO_TXT} con el Bloc de notas y poné otro número,")
        print(f"por ejemplo {puerto + 1}. Después volvé a ejecutar iniciar.bat.")
        print()
        try:
            input("Enter para cerrar...")
        except EOFError:
            pass
