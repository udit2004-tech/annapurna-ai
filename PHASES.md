# Annapurna AI v2 — Phases 1–16

## Phase 1 — Inspection, backup, architecture planning
- Inspected `app.py` (1,185 lines), `database.py` schema, `seed.py`, `test_app.py` (41 tests), `templates/base.html` + `index.html`.
- Backups of `database.py`, `app.py`, `seed.py`, `test_app.py`, `base.html`, `index.html` saved to `/tmp/*.bak`.
- Decision: preserve plain sqlite3 + Flask; add one new file `modules_v2.py` as a Flask Blueprint (self-contained helpers to avoid circular imports), register it in `app.py` **before** `app.run()`.

## Phase 2 — Premium UI/UX redesign and public landing page
- Rewrote `templates/base.html`: design tokens (forest #14532D, emerald #10B981, orange #F97316, bg #F8FAFC, text #1E293B), compact paddings/gaps, dark-mode toggle (localStorage), EN/HI switcher, compact module nav row for logged-in users. Block structure (`title`/`content`/`scripts`) unchanged so all 33 original templates still render.
- Rewrote `templates/index.html`: hero with tagline "Smart Food Management. Zero Waste. Food for Everyone.", CTAs (Register Organization / Restaurant / Hotel / NGO, Find Free Food, Donate Surplus Food), How it works, solutions per org type, AI, waste impact with **real DB counts only**, food safety. No fake testimonials or partnerships.

## Phase 3 — Authentication, organizations, multi-tenancy, permissions
- `database.py`: users role CHECK expanded (14 roles) via a safe table-recreate migration in `_migrate()` that preserves all rows; institutions gained `org_type, reg_no, phone, state, country, description, contact_person, verification_status` via guarded `ALTER TABLE`.
- `app.py`: `ROLES`/`ROLE_LABELS` expanded to 14 roles (super_admin still blocked from self-registration); register flow requires org name and starts pending for the new privileged roles.
- Multi-tenancy: every new record stores `institution_id`; list views filter by the current user's institution unless super_admin; detail routes return 404 for cross-tenant access (tested).

## Phase 4 — Administration dashboard
- `/admin/platform` (super_admin only): KPIs from real counts, audit log, announcements, open complaints. `/admin/announcements` CRUD. `/organizations/<id>/verify` (super_admin).

## Phase 5 — Restaurant and mess management
- `/restaurant`: menu_items CRUD, orders (server-computed totals, placed→preparing→ready→served→billed), tables CRUD. `/mess`: students CRUD, meal bookings, QR meal pass `/mess/pass/<id>` with attendance updates.

## Phase 6 — Hotel and hospitality management
- `/hotel`: rooms, guests, reservations with overlap rejection (no double-booking for booked/checked-in), check-in/out status flow that updates room status; room-service orders reuse the orders table (`source='room_service'`).

## Phase 7 — NGO, food donation and food bank management
- `/ngo` dashboard, campaigns CRUD, distributions CRUD + recorded quantities, volunteers list + assignments (`volunteer_assignments`), notifications on assignment.

## Phase 8 — Beneficiary portal and food assistance
- Public `/find-food` (eligible donations + open distributions, location/date only — no beneficiary personal data). `/assistance/new` (guest or logged-in, no Aadhaar required), `/assistance/track` (request id + phone), `/beneficiary/dashboard`.

## Phase 9 — QR ecosystem and food distribution logistics
- `qr_tokens` table; `/qr/new`, `/qr/<id>` (PNG in `static/qr/`), `/qr/<id>/revoke`, `/verify2/<token>` — rejects expired/revoked/used with 410, records first use + audit. `/logistics`: assignment status advance with received-quantity reconciliation.

## Phase 10 — Inventory, procurement and suppliers
- `/inventory`: items, batches (FEFO ordering), transactions (add/consume/adjust with stock check), low-stock and ≤7-day expiry alerts. `/suppliers`, `/purchase-orders` (draft→approved→received/cancelled).

## Phase 11 — AI forecasting and food intelligence
- `/ai`: forecast-vs-actual MAPE only when ≥1 actual exists, otherwise "insufficient data"; demand by category; waste pattern; recommendations generated from real low-stock, expiring-batch and surplus data. Never invents a prediction.

## Phase 12 — Food waste and sustainability
- `/waste` (record by category prep/spoilage/expired/leftover) and `/waste/dashboard` with totals, monthly series, and a stated baseline (first month with records).

## Phase 13 — Payments, billing and financial reporting
- `/finance`: invoices, payments (manual/cash/UPI/bank, verified flag; invoice auto-marks paid when fully paid), expenses; sponsor donations listed separately and never mixed into sales totals.

## Phase 14 — Notifications, feedback and complaints
- `/feedback/new` + `/feedback` (rating 1–5, anonymous option), `/complaints` + `/complaints/<id>/resolve` (admin, notifies complainant). Reuses existing `notifications` table + `notify()` on assignment and assistance status change.

## Phase 15 — Analytics, exports, security and testing
- `/reports` + `/reports/<name>.csv` (donations, orders, inventory, waste, distributions, finance, assistance) — real rows, permission-filtered.
- Security: role checks on every v2 route (not just hidden menus), tenant isolation in queries and detail routes, server-side validation everywhere.
- Tests: 41 new v2 tests appended to `test_app.py` (82 total, all passing).

## Phase 16 — Production preparation and deployment documentation
- `README.md` updated (new modules, new demo accounts, honest limitations). `PROJECT_STRUCTURE.md` route map updated. This file.
- Zip: `~/workspace/annapurna-ai-v2.zip` (project excluding `.venv`, `__pycache__`, `.git`, journals; seeded `annapurna.db` included), verified by unzipping to `/tmp` and running the full test suite from the copy.

## Files changed / added
- Added: `modules_v2.py`, `templates/v2/*.html` (24 files), `PHASES.md`.
- Modified: `database.py` (new tables + migration), `app.py` (roles + blueprint registration), `seed.py` (v2 demo data + 4 demo users), `test_app.py` (+41 tests), `templates/base.html`, `templates/index.html`, `templates/register.html`, `README.md`, `PROJECT_STRUCTURE.md`.
- Not touched: `annapurna.db` was reseeded by `seed.py` (its normal behaviour); no secrets overwritten.

## Database changes
- New tables: branches, announcements, menu_items, restaurant_tables, orders, order_items, students, meal_bookings, rooms, guests, reservations, campaigns, distributions, volunteer_assignments, qr_tokens, inventory_items, inventory_batches, inventory_transactions, suppliers, purchase_orders, waste_records, invoices, payments, expenses, feedback, complaints, assistance_requests.
- Migrated: `users` role CHECK expanded to 14 roles (rows preserved); `institutions` +8 columns.

## Testing instructions
```bash
cd ~/workspace/annapurna-ai
.venv/bin/python test_app.py   # expect: 82 passed, 0 failed
./run.sh                       # then open http://127.0.0.1:5000
```

## UI refresh — Glassmorphism + photos (2026-11-27)
- New `static/css/glass.css` (glass header/nav, glass buttons/inputs/tables/KPI cards, dark-mode glass, hover lift, hero zoom, fade-in, tight spacing) linked from `templates/base.html`; all existing `.btn-primary/.btn-secondary/.btn-danger/.inp/.lbl/.card/.tbl/.kpi/.empty/.link` hooks redefined as glass, so every template gets the new look.
- `templates/index.html` rewritten as a glass hero over the thali photo, 7 photo solution cards, glass 5-step "How it works", photo gallery strip; required test strings and all six CTAs preserved.
- `templates/v2/dash.html` gains a banner photo chosen by dashboard title (restaurant→thali, hotel→buffet, NGO→volunteers, inventory→vegetables, beneficiary→community, AI/kitchen→chef, finance/donation→donation, default→hero thali).
- Footer image-credits note added. No Python routes, DB or logic changed. Tests: 82/0, live smoke test passed.
