# Deployment Guide — Annapurna AI Professional Edition

## Local (development)
```bash
cd annapurna-ai
./run.sh          # creates .venv, installs requirements, seeds demo data, serves http://127.0.0.1:5000
```
Demo logins are in README.md. `seed.py` resets the database — do not run it on a live database.

## Free public hosting — recommended: PythonAnywhere (best for this app)
Why: it is built for Flask, and unlike Render free, your files (SQLite DB, uploads) persist on disk. Free Beginner plan: 1 web app at `yourname.pythonanywhere.com`, 512 MB storage, 100 CPU-seconds/day.
1. Create a free account at pythonanywhere.com, then upload the project (Files tab → upload the zip and unzip it, or `git clone` your GitHub repo in a Bash console).
2. In a Bash console: `cd annapurna-ai && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python seed.py` (seed only once, on first deploy — it resets the DB).
3. Web tab → Add a new web app → Flask → Python 3.12 → set the path to `/home/yourname/annapurna-ai`.
4. In the WSGI configuration file it shows you, replace its contents with the `wsgi.py` from this project (or point it at it), set the virtualenv to `/home/yourname/annapurna-ai/.venv`, and add a static-files mapping: URL `/static/` → `/home/yourname/annapurna-ai/static/`.
5. Web tab → set the `SECRET_KEY` environment variable to a long random value → Reload. Open `https://yourname.pythonanywhere.com`.

## Free public hosting — alternative: Render (easiest from GitHub, demo only)
1. Push this folder to a GitHub repo (include `wsgi.py`, `Procfile`, `render.yaml`, `requirements.txt`).
2. On render.com → New → Web Service → connect the repo → it detects the `render.yaml` (free plan, build `pip install -r requirements.txt`, start `gunicorn wsgi:application`).
3. Set `SECRET_KEY` in Environment (Render can generate one) → Deploy. You get `https://annapurna-ai.onrender.com`.
4. **Warning — read this before trusting it with real data:** free Render services sleep after 15 minutes idle (about a minute to wake) and the filesystem is ephemeral, so the SQLite database and uploads are lost on restart/redeploy. Free Postgres also expires after 30 days. Use Render only as a public demo; use PythonAnywhere for data that must survive.

## Production checklist
1. **Secrets:** set `SECRET_KEY` (long random value) in the environment; copy `.env.example` → `.env` and fill only what you use. Never commit `.env`.
2. **HTTPS:** serve behind a reverse proxy (nginx/Caddy) with TLS; set Flask `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE=Lax` in your deployment config.
3. **Database:** SQLite is for local development. For production, move to PostgreSQL and port the schema in `database.py` (plain SQL, no ORM — a migration is needed; do not just copy the SQLite file).
4. **Backups:** back up the database file (or PostgreSQL dumps) daily; keep a copy of `uploads/` and `static/qr/` (QR images are regenerable from tokens, uploads are not).
5. **Run:** use a production WSGI server (e.g. `gunicorn app:app`), not `app.run(debug=True)`. Set `debug=False`.
6. **External services:** Google Maps / Twilio / Firebase / AI provider are all optional — see GOOGLE_MAPS_SETUP.md, WHATSAPP_SETUP.md, AI_MODEL_SETUP.md. The app starts without them.
7. **Monitoring:** `/health` returns `{"ok": true}`. Check logs for failed logins (lockout after repeated failures is already in the app).
