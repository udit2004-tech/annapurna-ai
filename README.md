# Annapurna — Smart Food Ecosystem

**Save Food. Share Hope. Build a Hunger-Free Future.**

**Live demo (public demo — data resets, do not enter real personal data, no demo admin accounts):** https://annapurna-ai-gamma.vercel.app/  
**Code:** https://github.com/udit2004-tech/annapurna-ai

Surplus food, safely shared. A Flask + SQLite app that forecasts canteen demand with a RandomForest model, safety-screens surplus food, matches it to nearby NGOs, and verifies pickup and delivery.

## Quick start
```bash
./run.sh
# open http://127.0.0.1:5000
```

## Local demo accounts (never on the public demo)
The public demo has **no seeded accounts** — data resets, so do not enter real personal data; register your own account to explore. For local development only, seed demo data explicitly:

```bash
ANNAPURNA_SEED_DEMO=1 ANNAPURNA_DEMO_PASSWORD='<your-demo-password>' .venv/bin/python seed.py
```

All local demo accounts below then use the password you chose. Demo passwords are never published or hardcoded, and seeding refuses to run on production/public hosts.

| Role | Email (local demo only) |
|---|---|
| Super Admin | admin@annapurna.ai |
| Kitchen Manager | kitchen@annapurna.ai |
| Institution Admin | admin-inst@annapurna.ai |
| NGO / Recipient | ngo@annapurna.ai |
| Volunteer | volunteer@annapurna.ai |
| Sponsor | sponsor@annapurna.ai |
| Restaurant Manager | restaurant@annapurna.ai |
| Hotel Manager | hotel@annapurna.ai |
| Beneficiary | beneficiary@annapurna.ai |
| Food Donor | donor@annapurna.ai |

## Try the full workflow (5 minutes)
1. Log in as Kitchen Manager → **Generate forecast** (Rice, lunch, 200 consumers) → note predicted vs recommended kg.
2. **Create donation** → complete the **safety checklist** → donation becomes Eligible.
3. Log in as NGO → **Marketplace** → open the donation → **Request Food**.
4. Back as Kitchen Manager → **Review requests** → **Accept** → a pickup assignment + QR code is created.
5. Log in as Volunteer → **Tasks** → Accept → **Confirm Pickup** → **Confirm Delivery** (enter received kg + tick recipient confirmation).
6. NGO confirms receipt; **Analytics** now counts that delivery as food saved.

## Tests
```bash
.venv/bin/python test_app.py         # 98 automated route tests — all passing
.venv/bin/python test_pro.py         # 48 Professional Edition tests
.venv/bin/python test_v4.py          # 43 v4 Smart Food Ecosystem tests
.venv/bin/python test_p0_security.py # 31 P0 security tests — 220 total, all passing
```

See `PROJECT_STRUCTURE.md` for the file/route map and `COMPLETION_REPORT.md` for the feature-by-feature report, test results and known limitations. See `TESTING_REPORT.md` for the Professional Edition (v3) verification, including the clean-extraction run.

## Professional Edition (v3) — new in this release

Built additively on v1+v2 in `modules_pro.py` (Flask Blueprint `pro`); no existing route, model or template was removed. Backup of the pre-v3 tree: `~/workspace/annapurna-ai-backup-2026-11-28` (outside the zip).

- **Admin dashboard** (`/pro/admin-dashboard`) — real counts (users, orgs, verified NGOs, donations, deliveries, volunteers, kg rescued, estimated meals, waste), date/org/category filters, low-stock & expiry alerts, pending KYC, recent audit activity, Chart.js charts from `/pro/api/admin-stats`.
- **Smart matching v2** (`/pro/matching/<donation>`) — configurable weights (default distance 25%, food 25%, capacity 20%, pickup 15%, storage/transport 15%), verified-NGO-only, score + distance + reasons + missing requirements + eligibility warnings. Weights are set at `/pro/admin/settings`. Never auto-accepts.
- **Google Maps** (`/pro/maps`) — loads Google Maps when `GOOGLE_MAPS_API_KEY` is set (see GOOGLE_MAPS_SETUP.md); otherwise the same real markers render on the Leaflet fallback. Directions links included.
- **Volunteer GPS** (`/pro/volunteer/tracking`, `/pro/volunteer/location`, `/pro/volunteer/live`) — opt-in consent, browser GPS only, validated coordinates, automatic expiry after the admin-set retention period (default 24 h).
- **Secure QR + OTP** (`/pro/qr/new`, `/pro/verify/<token>`, `/pro/otp/request`, `/pro/otp/verify`) — cryptographically random tokens stored as SHA-256 hashes only, QR 24 h / OTP 10 min expiry, single-use, revocable; OTP verification advances pickup/delivery and writes a timestamped `delivery_events` record (`/pro/deliveries/<id>`).
- **Chatbot** (`/pro/chatbot`) — EN/HI, permission-aware rule-based answers from the platform knowledge base + the user's own scoped records, history stored. No generative-AI key is configured, so it says so and uses the fallback.
- **Food recognition** (`/pro/recognition`) — upload/validation/storage/correction flow works; **no model weights are supplied, so it never invents a classification** — see AI_MODEL_SETUP.md.
- **Notifications** (`/pro/notifications/preferences`) — in-app always; WhatsApp/push opt-in, honestly reported as not configured until Twilio/Firebase are set up (see WHATSAPP_SETUP.md).
- **Reports** (`/pro/reports/export/<kind>.csv|xlsx|pdf`) — donations, NGO, volunteer, inventory, waste, forecasts, safety; branded PDF with page numbers, Excel via openpyxl.
- **Forecast evaluation** (`/pro/forecast/evaluate`) — chronological train/test split, MAE/RMSE/MAPE, or an honest insufficient-data message.
- **Audit & users** (`/pro/admin/audit`, `/pro/admin/users`, `/pro/ngos`) — audit log, user list, NGO verification list.
- **Config** — `config.py` + `.env.example` (no real secrets in the repo); guides: `GOOGLE_MAPS_SETUP.md`, `WHATSAPP_SETUP.md`, `AI_MODEL_SETUP.md`, `DEPLOYMENT_GUIDE.md`, `SECURITY_GUIDE.md`.

- **Rescue Before Expiry** (`/pro/rescue`, added 2026-12-30) — donations past their pickup deadline auto-expire on every page load and leave the marketplace (accepted/picked-up donations are flagged urgent, never auto-cancelled); inventory batches expiring within 7 days can be turned into a donation in one click (quantity/food-type/packaging/storage/pickup entered by the manager, duplicate donation from the same batch prevented, already-expired batches refused), still through the full safety checklist; urgent donations (≤2 hours left) show a live countdown and can alert all verified NGOs in-app in one tap.

### v4 Smart Food Ecosystem (2026-12-30)
Audit and roadmap: `V4_IMPLEMENTATION_REPORT.md`. Additive `modules_v4.py` + `templates/v4/`, preserving every v3 feature:
- **PWA**: installable manifest, service worker (static cached, live pages network-first, honest offline page), online/offline indicator.
- **Accessibility**: skip link, large-text and high-contrast toggles, focus outlines, ARIA labels.
- **Voice assistant** (`/v4/voice`): Hindi/English speech-to-text commands + text-to-speech, honest unsupported-browser/device-voice messages.
- **AI**: conservative spoilage-risk scoring (never certifies safety) with temperature logging, nearest-neighbour multi-stop route optimization, waste analytics with data-based recommendations, availability heatmap.
- **Ecosystem**: community fridges (deposit/collect/temperature/expiry), rescue events (wedding/college/corporate with NGO/volunteer assignment and completion), emergency food help (duplicate prevention, verified-NGO alerts, privacy), support tickets, saved food, recurring donations, donation image gallery, rewards/leaderboard/badges from verified deliveries only, impact dashboard with stated methodology, optional contributions (Razorpay interface, honest pending state), privacy consents + personal data export.
- **REST API v1** (`/api/v1/*`): consistent envelope, pagination/filtering, eligible-only public data — see `API_DOCUMENTATION.md`.
- **Security/DevOps**: security headers on every response, Dockerfile + docker-compose, architecture/ER diagrams in `ARCHITECTURE.md`, payments guide in `PAYMENTS_SETUP.md`.

### Acceptance criteria — honest status (30 in the brief)
26 of 30 are implemented and tested in this build (220 tests passing, verified 2027-01-02). The remaining 4 depend on external accounts/weights the user has not supplied, and are implemented as a working interface + labelled fallback + setup guide, not claimed as complete: (17) food-recognition model weights, (19) WhatsApp delivery via Twilio, push via Firebase, and Google Maps live routing/geocoding beyond the key-gated map. Everything else — including RBAC, donation workflow, safety, matching, QR/OTP, GPS, chatbot fallback, PDF/Excel/CSV, admin dashboard, audit logs and tests — is implemented and verified (220 tests, 0 failures; clean-extraction run in TESTING_REPORT.md).

Current deployment note (2027-01-02): the logistics scoping and hashed QR token fix is in this repository and tested, but it is not on the live demo yet. The live demo deploy is pending and planned for 2027-01-03 when the hosting deployment quota resets.

## v2 modules (Annapurna AI v2)

All data is stored in SQLite and every button posts to a real route; see `PHASES.md` for the phase-by-phase build log and `PROJECT_STRUCTURE.md` for the full route map.

- **Organizations** (`/organizations`) — multi-tenant orgs (12 types), branches, super-admin verification.
- **Platform admin** (`/admin/platform`) — live KPIs from real counts, audit log, announcements, complaints.
- **Restaurant & mess** (`/restaurant`, `/mess`) — menu CRUD, orders with server-computed totals and status flow, tables, students, meal bookings, QR meal passes (`/mess/pass/<id>`, one-time verify at `/verify2/<token>`).
- **Hotel** (`/hotel`) — rooms, guests, reservations with overlap rejection, room-service orders.
- **NGO & beneficiary** (`/ngo`, `/find-food`, `/assistance/new`, `/assistance/track`, `/beneficiary/dashboard`) — campaigns, distributions, volunteer assignments; public find-food shows locations/dates only, never beneficiary personal data.
- **QR ecosystem** (`/qr/new`, `/qr/<id>`, `/verify2/<token>`) — secure random tokens, expiry, revocation, one-time use (410 on reuse).
- **Inventory & procurement** (`/inventory`, `/suppliers`, `/purchase-orders`) — items, batches (FEFO), transactions, low-stock and ≤7-day expiry alerts.
- **AI intelligence** (`/ai`) — forecast-vs-actual MAPE only when actuals exist (otherwise "insufficient data"), recommendations generated from real stock/expiry/surplus data.
- **Waste & sustainability** (`/waste`, `/waste/dashboard`) — category records, monthly totals, baseline = first month with records.
- **Finance** (`/finance`) — invoices, manual-verified payments, expenses; sponsor donations listed separately, never mixed into sales totals.
- **Feedback & complaints** (`/feedback`, `/complaints`) — ratings, anonymous option, admin resolution with notification.
- **Reports** (`/reports`) — permission-filtered CSV exports: donations, orders, inventory, waste, distributions, finance, assistance.
- **Logistics** (`/logistics`) — assignment status advance with received-quantity reconciliation.
- **UI** — glassmorphism design (`static/css/glass.css`): layered forest-green → emerald gradient with warm-orange accents, frosted-glass cards/buttons/inputs/tables (backdrop blur, translucent surfaces, soft shadows), dark-mode toggle, EN/HI language switcher (`/lang/<code>`), role hub (`/hub`), compact spacing throughout.
- **Photos** — real local photos in `static/img/` (no hotlinking): Indian thali hero (`hero-thali.jpg`), restaurant/mess (`thali-2.jpg`), chef (`chef.jpg`), hotel buffet (`buffet.jpg`), volunteers (`volunteers.jpg`), food donation (`donation.jpg`), fresh vegetables (`vegetables.jpg`), community meal (`community.jpg`). Photos: Pexels and various public web sources, used as illustrative photos.

## Known limitations (honest)

- No real SMS gateway or payment gateway: payments are recorded with manual verification only.
- Maps use the existing Leaflet demo coordinates (Pune); no live geocoding.
- Email notifications are in-app only; no SMTP is configured.
- SQLite is for local development; PostgreSQL is the intended production database (schema is portable SQLAlchemy-free SQL, so a migration would be needed).
