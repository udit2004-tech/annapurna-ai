# Annapurna AI — Project Structure

## How to run
```bash
./run.sh            # creates .venv, installs deps, seeds demo data, starts Flask on http://127.0.0.1:5000
# or manually:
.venv/bin/python seed.py
.venv/bin/python app.py
.venv/bin/python test_app.py   # 42 automated route tests
```

## Files

| File | What it does |
|---|---|
| `app.py` (1,174 lines) | All Flask routes, auth, role checks, validation, transactions, notifications. The single entry point. |
| `database.py` | SQLite schema (14 tables), per-request connection, `notify()` / `audit()` helpers. Foreign keys ON. |
| `ml_forecast.py` | RandomForestRegressor training (synthetic demo history, 1,200 rows, seed 42), feature encoding, `predict()` returning predicted / recommended / surplus / shortage / status. No confidence % is ever produced. |
| `safety.py` | Backend safety rules: spoilage → Rejected as Unsafe; missing critical info → Needs Additional Information; FSSAI hot ≥ 60 °C / cold ≤ 5 °C holding checks; > 4 h room-temp → On Hold. |
| `matching.py` | Explainable recipient scoring (capacity 30, straight-line Haversine distance 30, dietary 25, suitability 15) with reasons. |
| `recipes.py` | Rule-based zero-waste recipe catalogue + `generate()` by ingredient overlap and diet. Explicitly rule-based. |
| `seed.py` | Resets `annapurna.db` and seeds demo institutions, 10 demo users, approved KYC, 1 eligible + 1 delivered donation, 1 forecast, 1 sponsor contribution, plus v2 demo data (restaurant menu/order, hotel rooms/reservation, NGO campaign/distribution, inventory batches, waste, invoice+payment, feedback, announcement). |
| `test_app.py` | 82 automated tests (41 original + 41 v2) with Flask's test client, covering every major route (see COMPLETION_REPORT.md and PHASES.md). |
| `build_templates.py` | Generator that writes all templates in `templates/` (kept so templates can be regenerated from one file). |
| `requirements.txt` | Flask 3.1, Werkzeug, scikit-learn, numpy, pandas, qrcode. |
| `run.sh` | One-command setup + start. |
| `annapurna.db` | SQLite database (created by `seed.py` / on first run). |
| `models/forecast_model.pkl`, `models/forecast_meta.pkl` | Trained model + metadata (model type, training-data description). Regenerated on first forecast if missing. |
| `uploads/` | KYC documents (PDF/PNG/JPG, ≤ 5 MB). Not served publicly — there is no route that serves them. |
| `static/qr/` | Generated QR PNGs for pickup assignments (one-time tokens). |
| `templates/` (33 files) | Jinja templates, all extending `base.html` (Tailwind via CDN, mobile nav, flash messages, loading-state + double-submit JS, password eye toggle). |

## Database tables
`users`, `institutions`, `kyc_applications`, `forecasts`, `donations`, `safety_checks`, `requests`, `assignments`, `emergency_events`, `notifications`, `sponsors`, `contributions`, `audit_log` (+ v2: `branches`, `announcements`, `menu_items`, `restaurant_tables`, `orders`, `order_items`, `students`, `meal_bookings`, `rooms`, `guests`, `reservations`, `campaigns`, `distributions`, `volunteer_assignments`, `qr_tokens`, `inventory_items`, `inventory_batches`, `inventory_transactions`, `suppliers`, `purchase_orders`, `waste_records`, `invoices`, `payments`, `expenses`, `feedback`, `complaints`, `assistance_requests`) (+ `sqlite_sequence`). See `database.py` SCHEMA for columns, CHECK constraints and foreign keys.

## Routes (49) — what each does
| Route | Method | Role | Action / DB effect |
|---|---|---|---|
| `/` | GET | public | Landing page, demo stats labelled as demonstration data |
| `/health` | GET | public | `{"ok": true}` |
| `/register` | GET/POST | public | Role picker (no Super Admin); per-role fields; email uniqueness; password strength; hashed password; institution created; privileged roles start `pending` |
| `/login` | GET/POST | public | Credential check; 5-failure 15-min lockout; pending/suspended/rejected blocked; role dashboard redirect |
| `/logout` | GET/POST | any | Confirm page; POST clears session, redirects home |
| `/forgot` | GET/POST | public | Expiring (1 h) reset token; never reveals account existence; demo mode shows the link instead of pretending an email was sent |
| `/reset/<token>` | GET/POST | public | Validates token, sets new password |
| `/dashboard` | GET | any | Role-specific dashboard (see below) |
| `/profile`, `/profile/password` | GET/POST | any | Edit permitted fields (never role/institution); email change triggers re-verification note; password change |
| `/kyc` | GET/POST | any | Role-specific KYC form; file validation (type/size); draft or submit → Under Review; resubmission after info-required/rejected |
| `/forecast` | GET/POST | kitchen_manager, institution_admin | Validates inputs; loads RandomForest; saves forecast; shows predicted/recommended/surplus/shortage + explanation |
| `/forecast/history` | GET | kitchen_manager, institution_admin | Predicted vs actual; MAE over records with both values |
| `/forecast/<id>/actual` | POST | kitchen_manager, institution_admin | Records actual consumption separately |
| `/donations/new` | GET/POST | kitchen_manager, institution_admin | Validates donation form; saves as `pending_safety` |
| `/donations/<id>/safety` | GET/POST | kitchen_manager, institution_admin | 10-point checklist; `evaluate_safety()` sets safety + donation status; history recorded |
| `/donations/<id>` | GET | any | Detail page: safety history, requests, matching (owner only), request form (NGO) |
| `/donations` | GET | any | Own-institution list; search, status filter, sort (newest/quantity/deadline), pagination |
| `/marketplace` | GET | any | Only `eligible`/`requested` donations; search + category/type/location filters + sort + pagination |
| `/donations/<id>/request` | POST | ngo | Eligibility, quantity, duplicate-pending and capacity checks; creates request; notifies owner |
| `/requests` | GET | ngo / owner | Inbox (own requests, or requests on own donations) |
| `/requests/<id>/accept` | POST | owner | Transaction: quantity check, accept one, reject conflicting pending, donation → accepted, assignment + QR token created, requester notified |
| `/requests/<id>/reject` | POST | owner | Optional reason; notifies requester |
| `/requests/<id>/cancel` | POST | ngo | Only pending; donation returns to eligible |
| `/requests/<id>/confirm-receipt` | POST | ngo | Only after delivery recorded; request → completed |
| `/tasks` | GET | volunteer / owner / admin | Assigned + unassigned assignments |
| `/tasks/<id>/accept` | POST | volunteer | Claims an unassigned assignment |
| `/tasks/<id>/pickup` | POST | volunteer | Verifies assignment + donation status; timestamps pickup; notifies owner |
| `/tasks/<id>/deliver` | POST | volunteer | Requires received quantity + recipient-confirmation tick; timestamps delivery; donation → delivered |
| `/tasks/<id>/fail` | POST | volunteer | Reports failed pickup with notes |
| `/tasks/<id>/qr` | GET | volunteer / owner | Generates + shows real QR PNG for the assignment token |
| `/verify/<token>` | GET | public | Server verifies one-time expiring QR token; second use → 410 |
| `/emergency` | GET/POST | kitchen_manager, institution_admin | Creates event + one linked donation per food item, each `pending_safety` (safety never bypassed) |
| `/emergency/<id>` | GET | any | Event detail + distribution progress |
| `/matching/<id>` | GET | owner / ngo | Ranked recipients with score, reasons, straight-line distance |
| `/analytics` | GET | any | Offered/requested/accepted/delivered; meals = delivered kg ÷ 0.4 (labelled estimate); date/institution/category/meal filters update all values |
| `/map` | GET | any | Leaflet map page |
| `/api/map-data` | GET | any | JSON: eligible donations + NGO recipients (demo coordinates labelled) |
| `/sponsor` | GET/POST | any (contribute: sponsor) | Sponsor profile, contributions, record a contribution |
| `/certificate/<id>` | GET | public | Genuine server verification page for a contribution |
| `/recipes` | GET/POST | any | Rule-based recipes by ingredient overlap + diet; steps, time, allergen cautions, utilisation |
| `/notifications` | GET | any | Notification centre (read/unread, links) |
| `/notifications/read/<id>`, `/notifications/read-all` | POST | any | Mark read / mark all read |
| `/admin` | GET | super_admin | Institutions, users, KYC queue, audit log |
| `/admin/kyc/<id>/review` | POST | super_admin | Approve / reject / info-required / under-review; self-approval blocked; approval activates the user |
| `/admin/users/<id>/suspend` | POST | super_admin | Suspends a non-admin user |
| `/institutions` | GET | any | Search + paginated institution list |

## Role dashboards
- **Super Admin:** institutions, users, KYC queue, platform activity (audit log).
- **Institution Admin:** institution activity, staff, forecast summaries, active donations, pending approvals.
- **Kitchen Manager:** today's meals/forecasts, demand predictions, preparation recommendations, surplus, active donations.
- **NGO / Recipient:** eligible food, own requests, pickup schedules, completed deliveries.
- **Volunteer:** assigned pickups, delivery tasks, locations, history.
- **Sponsor:** profile, contributions, supported institutions, impact summary.

## Design decisions (documented, not hidden)
- Training data for forecasting is synthetic and labelled as demonstration data everywhere it appears.
- No confidence percentages, no fabricated partnerships/statistics/testimonials, no invented NGO locations.
- Distances are straight-line Haversine, labelled as such; no road routing is claimed.
- Impact counts only completed (`delivered`) donations; meals are an estimate (1 meal ≈ 0.4 kg).
- Password reset in demo mode shows the link on screen and says so — it does not pretend an email was sent.
- The recipe generator is rule-based and says so.

## v2 routes (modules_v2.py Blueprint) — all require login unless noted; role + tenant checks enforced server-side

| Route | Method | Role | Action / DB effect |
|---|---|---|---|
| `/lang/<code>` | GET | public | Sets session language (en/hi) |
| `/hub` | GET | any | Role-specific KPI hub (live counts) |
| `/organizations` | GET/POST | any / super_admin, institution_admin | List (tenant-filtered); create org (12 types) |
| `/organizations/new` | GET | super_admin, institution_admin | Org registration form |
| `/organizations/<id>` | GET | any (own org / super_admin) | Org detail + branches |
| `/organizations/<id>/branches/add` | GET/POST | super_admin, institution_admin | Add branch |
| `/organizations/<id>/verify` | POST | super_admin | Set verification_status |
| `/admin/platform` | GET | super_admin | Live KPIs, audit log, announcements, complaints |
| `/admin/announcements` | GET/POST | super_admin, institution_admin | Announcement CRUD |
| `/qr/new`, `/qr/<id>`, `/qr/<id>/revoke` | GET/POST | any | Create/show/revoke QR token (PNG in static/qr/) |
| `/verify2/<token>` | GET | public | One-time QR verify; 410 on reuse/expiry/revocation |
| `/restaurant` | GET | any | Restaurant dashboard |
| `/restaurant/menu`, `/restaurant/menu/new`, `/restaurant/menu/<id>/toggle` | GET/POST | restaurant/kitchen/institution_admin, super_admin | Menu CRUD + availability toggle |
| `/restaurant/orders`, `/restaurant/orders/new` | GET/POST | any (create: staff/customer) | Orders; server-computed totals |
| `/restaurant/orders/<id>`, `/restaurant/orders/<id>/status` | GET/POST | any / staff | Order detail (tenant-checked); status flow |
| `/restaurant/tables`, `/restaurant/tables/new` | GET/POST | restaurant/institution_admin, super_admin | Table CRUD |
| `/mess` | GET/POST | any / mess/institution_admin, super_admin | Students + meal bookings list; register student |
| `/mess/book` | GET/POST | any | Book meal (student/date/breakfast-lunch-dinner) |
| `/mess/pass/<id>` | GET | any (own org) | QR meal pass (auto-creates token) |
| `/mess/booking/<id>/status` | POST | any | Mark attended/cancelled |
| `/hotel` | GET | any | Hotel dashboard |
| `/hotel/rooms`, `/hotel/rooms/new` | GET/POST | hotel/institution_admin, super_admin | Room CRUD |
| `/hotel/guests`, `/hotel/guests/new` | GET/POST | hotel/institution_admin, super_admin | Guest CRUD |
| `/hotel/reservations`, `/hotel/reservations/new` | GET/POST | hotel/institution_admin, super_admin | Reservations; overlap rejection |
| `/hotel/reservations/<id>/status` | POST | hotel/institution_admin, super_admin | Check-in/out/cancel; updates room status |
| `/ngo` | GET | any | NGO dashboard (live KPIs) |
| `/ngo/campaigns`, `/ngo/campaigns/new` | GET/POST | ngo/food_bank/institution_admin, super_admin | Campaign CRUD |
| `/ngo/distributions`, `/ngo/distributions/new` | GET/POST | ngo/food_bank/institution_admin, super_admin | Distribution CRUD |
| `/ngo/distributions/<id>/record` | POST | ngo/food_bank/institution_admin, super_admin | Record distributed kg, mark completed |
| `/ngo/volunteers` | GET | any | Volunteers + assignments |
| `/ngo/volunteers/assign` | POST | ngo/food_bank/institution_admin, super_admin | Assign task + notify volunteer |
| `/find-food` | GET | public | Eligible donations + open distributions (no personal data) |
| `/assistance/new` | GET/POST | public | Food assistance request (no Aadhaar required) |
| `/assistance/track` | GET/POST | public | Track by request id + phone |
| `/assistance/<id>/status` | POST | ngo/food_bank/institution_admin, super_admin | Approve/reject/fulfil + notify |
| `/beneficiary/dashboard` | GET | any | Own requests + nearby free food |
| `/inventory` | GET | any | Stock levels, low-stock + expiring alerts, batches (FEFO) |
| `/inventory/items`, `/inventory/items/new` | GET/POST | kitchen/restaurant/hotel/institution_admin, super_admin | Item CRUD |
| `/inventory/batches` | GET/POST | kitchen/restaurant/hotel/institution_admin, super_admin | Add batch |
| `/inventory/transactions` | POST | kitchen/restaurant/hotel/institution_admin, super_admin | add/consume/adjust (stock-checked) |
| `/suppliers`, `/suppliers/new` | GET/POST | kitchen/restaurant/hotel/institution_admin, super_admin | Supplier CRUD |
| `/purchase-orders` | GET/POST | kitchen/restaurant/hotel/institution_admin, super_admin | PO CRUD (draft) |
| `/purchase-orders/<id>/status` | POST | kitchen/restaurant/hotel/institution_admin, super_admin | draft→approved→received/cancelled |
| `/waste` | GET/POST | any / staff | Waste list + record |
| `/waste/dashboard` | GET | any | Totals, by-category, monthly, stated baseline |
| `/finance` | GET | any | Invoices, payments, expenses, separate donations tab |
| `/finance/invoices`, `/finance/payments`, `/finance/expenses` | POST | institution/restaurant/hotel_admin, super_admin | Create invoice / record payment / record expense |
| `/feedback/new`, `/feedback` | GET/POST | any | Feedback (rating 1–5, anonymous option) |
| `/complaints` | GET/POST | any | Complaints list (own or all for admin) + submit |
| `/complaints/<id>/resolve` | POST | super_admin, institution_admin | Resolve + notify complainant |
| `/reports` | GET | any | Export list with row counts |
| `/reports/<name>.csv` | GET | any | CSV export (permission-filtered) |
| `/logistics` | GET | any | Assignments + distributions |
| `/logistics/assignment/<id>/advance` | POST | volunteer/institution_admin/super_admin/ngo | Status advance + received-qty reconciliation |
| `/ai` | GET | any | MAPE (only with actuals), demand by category, waste pattern, data-driven recommendations |

## v2 templates
`templates/v2/` — `list.html`, `form.html`, `dash.html` (generic KPI + tables), plus `org_detail.html`, `announcements.html`, `qr.html`, `verify2.html`, `restaurant.html`, `orders.html`, `order_detail.html`, `mess.html`, `pass.html`, `hotel.html`, `reservations.html`, `find_food.html`, `track.html`, `beneficiary.html`, `inventory.html`, `purchase_orders.html`, `waste.html`, `finance.html`, `complaints.html`, `reports.html`, `logistics.html`.
