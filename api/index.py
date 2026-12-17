"""Punto de entrada para Vercel.

Vercel trata cada archivo de `api/` como una función serverless. Exportando
`app` (el objeto WSGI de Flask) todas las rutas del panel quedan atendidas.
"""

import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

from app import app  # noqa: E402  (tiene que ir después del sys.path)
