"""Servidor de producción (waitress). Uso: python serve.py"""

import os

from waitress import serve

from app import app, init_db

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 8000))
    print(f"Escuchando en http://0.0.0.0:{port}")
    serve(app, host="0.0.0.0", port=port, threads=8)
