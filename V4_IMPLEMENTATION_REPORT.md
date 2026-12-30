# Annapurna AI Pro v4 — Smart Food Ecosystem
## Audit Report and Implementation Roadmap

Tagline: **Save Food. Share Hope. Build a Hunger-Free Future.**
Date: 2026-12-30. Backup of v3 taken before any change:
`~/workspace/annapurna-ai-backup-v3-2026-12-30` (15 MB, `.venv` excluded).

## Phase 1 — Existing project inspection (v3, as found)
- Stack: Flask + raw `sqlite3` (no SQLAlchemy/blueprint folders despite older
  prompts), Jinja templates, Tailwind CDN + glassmorphism CSS, Leaflet maps,
  Chart.js, scikit-learn RandomForest forecast, qrcode, openpyxl, ReportLab.
- Size: 146 routes across `app.py`, `modules_v2.py`, `modules_pro.py`;
  50 tables in `database.py`; 112 files in the v3 zip.
- Roles already implemented (14): super_admin, institution_admin,
  kitchen_manager, restaurant_manager, hotel_manager, mess_manager, ngo,
  food_bank_manager, volunteer, sponsor (= corporate partner), student,
  customer, beneficiary, donor. Prompt roles map onto these; no role rewrite.
- Already working and preserved: auth + lockout + password reset, KYC/NGO
  verification, donations + FSSAI-style safety screening, marketplace
  search/filter, smart matching v2 (configurable weights), Rescue Before
  Expiry (auto-expire, inventory→donation, urgent NGO alerts), QR (legacy +
  hash-only secure) + OTP pickup/delivery, volunteer GPS consent tracking,
  inventory/FEFO, waste, suppliers/PO, finance/invoices, feedback/complaints,
  emergency banquet events, assistance requests, forecast + evaluation,
  EN/HI chatbot (rule-based fallback), food-recognition honest unavailable
  state, recipes, CSV/XLSX/PDF reports, admin dashboard/audit/users/settings,
  notification preferences (WhatsApp/push honestly unconfigured), EN/HI UI.
- Tests as found: `test_app.py` 82/0, `test_pro.py` 43/0 — **125 passed**.
- Gaps found: no PWA/offline, no voice assistant, no spoilage-risk module,
  no route optimization, no community fridges, no rescue-event planner
  (banquet emergency exists, different), no emergency *assistance* request
  workflow with NGO alerting, no support tickets, no favourites/alerts,
  no recurring donations, no donation image gallery, no rewards/leaderboard,
  no impact methodology page, no contribution/Razorpay interface, no
  privacy/consent/data-export page, no versioned REST API, no security
  headers, no Docker files, accessibility limited to dark mode.

## Phase 2 — Architecture decision
Preserve the existing Flask + sqlite3 architecture (prompt §3/§4: use the
existing stack, do not rewrite). v4 is additive: new `modules_v4.py`
blueprint, additive `CREATE TABLE IF NOT EXISTS` migrations in
`database.py`, new `templates/v4/`, PWA static files. No existing route,
table, record or test is removed. SQLAlchemy/PostgreSQL is documented as a
production migration path, not a rewrite — the plain-SQL layer ports table
by table. External services (Google Maps, Twilio WhatsApp, Firebase,
Razorpay, recognition model weights) keep the honest pattern: real
integration code + configuration guide + labelled fallback, never claimed
working until credentials are supplied and tested.

## Phases 3–16 — v4 build plan (this release)
- DB: community_fridges, fridge_records, fridge_temp_logs,
  food_rescue_events, emergency_food_requests, support_tickets, favourites,
  recurring_donations, donation_images, donation_temp_logs,
  contribution_intents, user_consents (+ indexes, FKs).
- PWA: manifest, service worker (cache-first static, network-first pages,
  offline page), install prompt, online/offline indicator. No sensitive
  page data is cached for offline use.
- Accessibility: skip link, large-text and high-contrast toggles persisted
  on the device, ARIA labels.
- Voice assistant: browser speech-to-text + text-to-speech, Hindi/English,
  voice navigation/search commands, honest unsupported-browser message.
- AI: conservative spoilage-risk scoring (never declares food safe),
  nearest-neighbour multi-stop route optimization with haversine distance
  and Google Maps directions link, waste analytics with rule-based
  recommendations from real records.
- Ecosystem: community fridges (deposit/collect/temperature/expiry),
  rescue events (wedding/college/corporate… with NGO/volunteer assignment
  and completion), emergency food requests (urgency, duplicate check,
  verified-NGO alerting, admin status), support tickets, favourites,
  recurring donations generating safety-pending drafts, donation images,
  rewards/leaderboard/badges from verified deliveries only, impact
  dashboard with stated methodology, contribution intents with Razorpay
  configuration state, privacy consents + personal data export (JSON).
- API: `/api/v1/*` versioned JSON, consistent envelope, pagination,
  filtering, session auth where private, eligible-only public donations.
- Security: security headers on every response; existing hashing, lockout,
  RBAC, upload validation and audit logging preserved.
- DevOps/docs: Dockerfile, docker-compose.yml, API documentation,
  ER + architecture diagrams (Mermaid), user/admin notes, roadmap.
- Tests: `test_v4.py` covering every new module end-to-end; full suite
  re-run; clean-extraction verification before packaging.

## Honest limitations (unchanged from v3)
Food-recognition inference, WhatsApp/SMS delivery, push notifications,
live Google routing/geocoding and Razorpay payments require credentials/
weights the owner has not supplied; interfaces, fallbacks and setup guides
are provided and these are not claimed as working. Browser voice, PWA
install and GPS depend on the user's device/browser and are tested at the
server/page level, with unsupported states handled honestly in the UI.
