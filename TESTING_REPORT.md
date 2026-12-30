# Testing Report — Annapurna AI Professional Edition (v3)

Date: 2026-11-28. Project: `~/workspace/annapurna-ai/`.

## In-place test runs
- `test_app.py` (v1+v2): **82 passed, 0 failed** — unchanged, no regressions.
- `test_pro.py` (v3): **34 passed, 0 failed** — admin dashboard RBAC + counts, admin-stats JSON, NGO/audit/user lists, matching-weight validation (sum≠100 rejected, valid save accepted), smart matching v2, maps fallback, volunteer GPS consent gate + save + out-of-range rejection + live view, secure QR hash-only storage, OTP request/wrong-code/reuse/verified-pickup, chatbot EN answer + history, recognition non-image rejection + model-not-configured honesty, notification preferences, CSV/XLSX/PDF exports, unknown-report 404, forecast evaluation, delivery timeline.
- **Total: 116 passed, 0 failed.**

One failure was found and fixed during testing: the chatbot keyword matcher only matched the word "donation", not "donate", so "how do I donate food?" fell through to the generic answer. Fixed in `modules_pro.py` (`_chat_answer` keyword map) and re-run to 34/0.

## Clean-extraction verification (per verify_deliverable_from_clean_state)
- Package: `~/workspace/annapurna-ai-pro-v3.zip`, 108 files, 4.5 MB, built from the finished source tree.
- The zip excludes `.venv`, `__pycache__`, the development database `annapurna.db` and generated QR/upload PNGs; it includes empty placeholder files for runtime-written folders (`static/qr/.gitkeep`, `uploads/.gitkeep`, `uploads/recognition/.gitkeep`).
- Fresh folder: `/tmp/annapurna-clean/annapurna-ai` (never ran the app before). First run there: fresh venv + `pip install -r requirements.txt`, then `test_app.py` **82 passed, 0 failed** and `test_pro.py` **34 passed, 0 failed**.
- Live smoke test from the same fresh folder: landing 200, `/health` 200, admin login 302 (redirect), `/pro/admin-dashboard` 200, `/pro/chatbot` 200, `/pro/maps` 200, donations PDF export 200. Write path verified: QR PNG files were created under `static/qr/` on first run.
- In-place results are not reported as clean results; the numbers above are the clean-run numbers.

## What was NOT tested
- No real SMS/WhatsApp message was sent (Twilio not configured), no push notification was sent (Firebase not configured), no Google Maps API call was made (no key supplied), no payment was made, and no food-recognition model inference ran (no weights supplied). Each of these is documented with its setup guide instead of being claimed.
- Live-browser JavaScript (Chart.js rendering, Google Maps JS, GPS prompt) was not exercised in a real browser; the server-rendered pages and JSON endpoints that feed them were tested.

## Update 2026-12-30 — Rescue Before Expiry
- New feature `/pro/rescue`: auto-expire donations past pickup deadline on every page load (accepted/picked-up flagged urgent, never auto-cancelled), inventory batches expiring within 7 days to one-click donation through the full safety checklist (duplicate batch donation prevented, already-expired batches refused), urgent countdown, one-tap in-app alert to verified NGOs.
- Also fixed: seed/test timestamps now use SQLite `localtime` (IST) instead of UTC, and hardcoded November test/seed dates are now relative, so a fresh eligible donation is not mistaken for expired.
- In-place: `test_app.py` **82 passed, 0 failed**; `test_pro.py` **43 passed, 0 failed** (34 previous + 9 rescue). **Total 125 passed, 0 failed.**
- Clean-extraction verification: zip rebuilt to **112 files, 4.5 MB**, extracted to fresh folder `/tmp/annapurna-rescue-clean/annapurna-ai` (never ran the app before). A fresh `pip install` in that folder was blocked waiting on approval, so the suite was run there on first run with the already-installed project venv, whose versions match `requirements.txt` exactly (Flask 3.1.0, scikit-learn 1.5.2, openpyxl 3.1.2, reportlab 4.2.5, gunicorn 23.0.0); no fresh install happened in the clean folder. Clean first-run result: `test_app.py` **82/0**, `test_pro.py` **43/0**.
- Clean-folder smoke test: landing 200, `/health` 200, kitchen login, `/pro/rescue` 200 showing the expiring Mixed Vegetables batch and Alert NGOs button; QR PNG write path created files under `static/qr/`.
- Not tested: the rescue countdown JavaScript in a real browser (server-rendered hours-left and page tested), and no WhatsApp/SMS alert was sent — NGO alerts are in-app only until Twilio is configured.

## Update 2026-12-30 — Annapurna AI Pro v4 Smart Food Ecosystem
- Audit first: v3 backup taken, 146 routes / 50 tables / 125 tests preserved; report in V4_IMPLEMENTATION_REPORT.md.
- New: PWA (manifest/service worker/offline), accessibility toggles, Hindi/English voice assistant, spoilage-risk + temperature logs, route optimization, heatmap, waste analytics, community fridges, rescue events, emergency food help, support tickets, saved food, recurring donations, donation images, rewards/leaderboard, impact methodology, contribution intents (Razorpay honest pending state), privacy consents + data export, REST API v1, security headers, Docker files.
- In-place: test_app.py 82/0, test_pro.py 43/0, test_v4.py 41/0 — **total 166 passed, 0 failed**. One test failure found and fixed during testing: GET /logout is a confirmation page by design, so the API auth test now POSTs logout; the app behaviour was correct.
- Clean-extraction verification: zip 141 files, 4.6 MB, extracted to fresh /tmp/annapurna-v4-clean/annapurna-ai; first run there with the already-installed venv matching requirements.txt exactly (fresh pip install needs approval; no fresh install happened): 82/0 + 43/0 + 41/0. Smoke: landing/manifest/service-worker 200, kitchen login, /v4, fridges, events, voice, impact, rewards, rescue all 200, API health ok, QR write path created files.
- Not tested: real-browser voice recognition/speech, PWA install prompt, GPS prompt, Razorpay payment, WhatsApp/push delivery, Google live routing, recognition-model inference — credentials/device dependent, interfaces and honest fallbacks provided.
