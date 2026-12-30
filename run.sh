#!/bin/bash
# Annapurna AI — start the app
#   ./run.sh
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
.venv/bin/pip install -q -r requirements.txt "qrcode[pil]"
.venv/bin/python seed.py
.venv/bin/python app.py
