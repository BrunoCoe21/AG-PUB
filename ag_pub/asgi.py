"""Punto de entrada ASGI: ``uvicorn ag_pub.asgi:app --reload``."""

from .main import create_app

app = create_app()
