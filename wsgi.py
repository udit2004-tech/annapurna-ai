"""WSGI entry point for production hosting (Render / PythonAnywhere / any WSGI host).
Run locally with:  gunicorn wsgi:application --bind 127.0.0.1:8000
Never run `python app.py` (debug server) in production.
"""
from app import app as application
