#!/bin/bash
# Annapurna AI — start the app
#   ./run.sh
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
.venv/bin/pip install -q -r requirements.txt "qrcode[pil]"
ANNAPURNA_SEED_DEMO=${ANNAPURNA_SEED_DEMO:-0}
if [ "$ANNAPURNA_SEED_DEMO" = "1" ]; then ANNAPURNA_SEED_DEMO=1 .venv/bin/python seed.py; fi
.venv/bin/python app.py
