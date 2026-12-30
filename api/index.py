"""Vercel serverless entry point for Annapurna AI Pro v4.

Note: Vercel's filesystem is temporary, so the SQLite database and
uploads do not persist between deployments/instances. Use
PythonAnywhere (see DEPLOYMENT_GUIDE.md) for data that must survive.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import app  # noqa: E402,F401
