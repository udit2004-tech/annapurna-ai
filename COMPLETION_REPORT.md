# Annapurna AI — Feature-by-Feature Completion Report

**Date:** 27 Nov 2026 · **Stack:** Flask 3.1, SQLite, scikit-learn RandomForestRegressor, Tailwind CSS (CDN), Leaflet.js
**Test run:** `.venv/bin/python test_app.py` → **42 passed, 0 failed** (run after final code changes, 27 Nov 2026)
**Live smoke test:** server started, `/` 200, `/login` 200, `/register` 200, `/health` returned `{"ok": true}`.

## 1. Public landing page — DONE
Logo/home, Product / How It Works / Food Safety / Impact anchors, Login, Get Started, working mobile nav (JS toggle). Hero CTAs go to registration and the product section. Demo stats are labelled demonstration data. No fabricated partnerships, statistics or testimonials anywhere.

## 2. Registration system — DONE
Role picker (Institution Admin, Kitchen Manager, NGO, Volunteer, Sponsor); Super Admin is rejected server-side as well as hidden in the UI. Per-role fields, required-field + password-strength + confirmation validation, email-uniqueness check (duplicate → clear error, no account created), Werkzeug-hashed passwords, institution created and linked. Privileged roles start `pending` — no active privileged account before approval. Tested: super-admin blocked, weak password rejected, duplicate rejected, happy path → KYC.

## 3. Login / logout / forgot password — DONE
Credential verification, useful invalid-credentials error, 5-failure 15-minute lockout, pending/suspended/rejected accounts blocked, role-dashboard redirect. Password eye toggle works and never submits the form (type=button, accessible label). Forgot password: 1-hour expiring token via itsdangerous, never reveals account existence; demo mode shows the reset link on screen and documents that no email was sent. Logout: confirmation page, session cleared, protected pages redirect to login afterwards. Tested.

## 4. KYC & verification — DONE
Separate form per role (org name/type, address, operating area, representative, registration no., documents PDF/PNG/JPG ≤ 5 MB, stored in `uploads/` with no public serving route). Statuses: draft / submitted / under_review / info_required / approved / rejected / suspended. Reviewer (Super Admin) approves/rejects/requests info; self-approval is blocked server-side; rejected/info-required submissions can be corrected and resubmitted. Tested: submit → Under Review, admin approve → active.

## 5. Profile & settings — DONE
View/edit name, phone, address, city, email, profile picture (PNG/JPG upload, shown on the profile) (change triggers re-verification note, uniqueness checked), password change (current-password check + strength), verification status, audit-log activity. Role and institution permissions cannot be changed by the user. Historical donation ownership is untouched by profile edits (donations reference user/institution ids, never names).

## 6. Role-based dashboards — DONE
Separate dashboard content for all six roles (Super Admin, Institution Admin, Kitchen Manager, NGO, Volunteer, Sponsor), each with its real data and working action links. Server-side `role_required` guards on every restricted route; 403 page for violations.

## 7. AI demand forecasting — DONE
Form (food item, category, meal type, date, expected consumers, historical consumption, day of week, weather temp). Generate Forecast validates, checks permission, loads the trained RandomForestRegressor (`models/forecast_model.pkl`, trained on 1,200-row synthetic history, seed 42), applies bounds validation, computes surplus/shortage vs the documented 0.45 kg/person plan, recommends predicted × 1.05, saves to `forecasts`, and shows predicted / recommended / surplus / shortage / model status / date / meal + an explanation (inputs, history availability, model type, training-data type, limitations, reason for recommendation). No fabricated confidence %. Actual consumption is recorded separately; history shows predicted vs actual and MAE over records with both values. Charts are table-based trend/category views that update with filters (no fake chart data). Insufficient history is labelled as a demonstration prediction. Tested end-to-end.

## 8. Food surplus creation — DONE
Full donation form (all fields in the spec). Submit validates, checks institution + permission, saves as `pending_safety`, creates the safety workflow entry point, and shows the donation detail page. Nothing is published as eligible before safety screening. Tested.

## 9. Food hygiene & safety — DONE
10-point checklist, backend-enforced `evaluate_safety()` in `safety.py`: spoilage → Rejected as Unsafe; missing critical info → Needs Additional Information (never silently passes); FSSAI hot ≥ 60 °C / cold ≤ 5 °C holding checks; > 4 h room-temperature → On Hold; otherwise Eligible. Statuses: Pending Safety Review / Eligible / Needs Additional Information / On Hold / Rejected as Unsafe. Every review is recorded in `safety_checks` with history on the donation page. The UI states a checklist is screening, not certification. Tested: eligible path and spoilage path.

## 10. Donation marketplace — DONE
Separate page, only `eligible`/`requested` donations, all listed fields shown. Filters (category, food type, location, search by food name) actually query the database, plus sort (newest/quantity/deadline) and pagination. Detail page is complete. Tested.

## 11. Donation acceptance & matching — DONE
Owner inbox shows recipient, quantity, suitability, pickup info. Accept runs in one transaction: availability + quantity check (allocated can never exceed the donation), accepts the selected request, rejects conflicting pending requests, updates donation status, creates a pickup assignment + QR token, notifies the requester. Reject requires an optional reason and notifies. Tested, including duplicate-request prevention.

## 12. Pickup & delivery verification — DONE
Dedicated task page with food, quantity, location, authorised contact, instructions, deadline. Confirm Pickup verifies assignment + donation status and timestamps. Confirm Delivery requires received quantity + recipient-confirmation tick, timestamps, and notifies the NGO to confirm receipt; receipt confirmation is a separate NGO action and only works after delivery. QR verification is a real server-side one-time expiring token (`/verify/<token>`, 48 h expiry, second use → 410). Tested end-to-end, including QR reuse rejection.

## 13. Emergency banquet mode — DONE
Event form (name, date/time, food items, quantity, location, contact, urgency). Saves the event and creates one linked donation per food item, each `pending_safety` — safety screening is never bypassed. Event page shows request/distribution progress via the linked donations' statuses. Tested.

## 14. Smart recipient matching — DONE
Explainable scoring (capacity, dietary, category suitability, straight-line Haversine distance) with per-recipient reasons and score. Distance is labelled straight-line; no road routing is claimed. Tested (page renders with scores + straight-line label).

## 15. Impact analytics — DONE
Offered / requested / accepted / picked up / delivered / completed redistribution, estimated meals, category breakdown, demand vs actual, 14-day trend. Only `delivered` counts as food saved; meals = delivered kg ÷ 0.4 kg, labelled an estimate; each donation counted once by final status (no double-counting). Filters (date range, institution, category, meal type) update all values. Methodology is written on the page. Tested.

## 16. Map — DONE
Leaflet.js, markers for eligible donations and NGO recipients from `/api/map-data`, click for details + link to the donation, demo coordinates labelled. No real NGO locations invented.

## 17. Sponsor impact — DONE
Sponsor profile, contribution records, supported institutions, impact summary, demo certificate history. Each certificate opens a genuine server verification page (`/certificate/<id>`). Methodology explained; no government certification or CSR recognition claimed. Tested: contribution → certificate page.

## 18. Zero-waste recipe generator — DONE
Ingredient input + dietary preference; rule-based matching (stated as rule-based on the page), ingredients used/missing, steps, approximate time, allergen cautions, utilisation explanation. Tested.

## 19. Notifications — DONE
In-app centre for registration, KYC, donation creation, requests, acceptance/rejection, pickup assignment, pickup/delivery confirmation, account changes. Read/unread, mark as read, mark all as read, timestamps, links to records. No fake real-time notifications. Tested.

## 20. Search, filter, sort & pagination — DONE
Implemented on marketplace, my donations, institutions, forecast history (via filters) with real backend queries, pagination (10/page), and empty states. Tested.

## 21. Button & form behaviour — DONE
Every form has a server route; every button posts to one. Global JS adds loading state + double-submit prevention; destructive actions use `confirm()`; field-specific errors are shown and entered data is preserved on validation errors (form re-rendered with values). Server errors return the error page, not a misleading success.

## 22. Error & empty states — DONE
Empty states for no donations / no forecast history / no analytics data / no notifications / no tasks / verification pending; 403, 404 and 500 pages; expired session redirect to login; invalid form messages; model-unavailable → 503 with an honest message. No blank pages. Tested (404, post-logout protection).

## 23. Database & data consistency — DONE
SQLite with foreign keys ON, CHECK constraints, transactions (`with db:`) for multi-table writes, audit log on key actions. User-supplied institution ids are never trusted: routes use the logged-in user's verified `institution_id` and check ownership before acting (e.g. donation safety/acceptance verify `institution_id == user.institution_id`).

## 24. Final development rule — DONE (with the limitations below)
Core workflow (forecast → donation → safety → marketplace → request → accept → pickup → delivery → analytics) was built and tested first and end-to-end. Code is commented and beginner-friendly. Tailwind CSS is the primary UI. `PROJECT_STRUCTURE.md` documents every file and route.

## Actual test results
`test_app.py`: **42 passed, 0 failed** (final run 27 Nov 2026). Coverage includes: landing/health, registration guards, login + lockout path, profile-picture upload, forecast + actuals, donation + safety (eligible and spoilage), marketplace filters, NGO request (success / duplicate / over-quantity), accept → assignment, volunteer pickup → delivery, QR first-use / reuse, emergency, matching, recipes, analytics, map API, sponsor → certificate, notifications, KYC submit + admin approval, logout + protected-page block, forgot-password demo link, 404. Live smoke test: landing/login/register 200, `/health` OK.

## Demo credentials
| Role | Email | Password |
|---|---|---|
| Super Admin | admin@annapurna.ai | Admin123! |
| Kitchen Manager | kitchen@annapurna.ai | Kitchen123! |
| Institution Admin | admin-inst@annapurna.ai | Admin123! |
| NGO / Recipient | ngo@annapurna.ai | Ngo12345! |
| Volunteer | volunteer@annapurna.ai | Volunteer123! |
| Sponsor | sponsor@annapurna.ai | Sponsor123! |

## Known limitations
1. **Forecast training data is synthetic** (1,200 rows, seed 42) — labelled as demonstration data everywhere. Real deployment needs real canteen history and retraining.
2. **No real email** — password-reset links are shown on screen in demo mode; wire an SMTP provider for production.
3. **No live weather feed** — temperature is a manual input.
4. **Distances are straight-line** (Haversine); no road routing service is configured.
5. **Single-file SQLite + Flask dev server** — fine for demo; production needs a WSGI server, a stronger `SECRET_KEY` (env var), HTTPS, and real file storage for KYC documents.
6. **Charts are tables** (trend/category lists) rather than chart-library graphs; they update from the same filtered queries.
7. **Demo coordinates** (Pune) are used for seeded institutions/NGOs and labelled as such.
8. **No payment gateway** — sponsor contributions are recorded as records, not processed payments.
9. **Volunteer assignment** is claim-based (volunteers accept unassigned assignments); there is no automatic dispatcher.
