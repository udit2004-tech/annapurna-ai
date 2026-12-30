# Security Guide

- **Passwords:** Werkzeug PBKDF2 hashing (`generate_password_hash`); strength rule 8+ chars with upper/lower/digit; repeated failed logins lock the account temporarily.
- **RBAC:** enforced on the server (`role_required` in `app.py`, `role_req` in `modules_v2.py`/`modules_pro.py`), not just by hiding buttons. Organisation tenancy: non-admins only see their own organisation's records (`scope_where` / `_scope_filter`).
- **QR/OTP:** Professional Edition tokens are cryptographically random (`secrets`), stored as **SHA-256 hashes only**, with expiry (QR 24 h, OTP 10 min), single-use and revocation. The legacy v1/v2 QR tokens remain for backward compatibility — new QR codes should use `/pro/qr/new`.
- **Uploads:** extension allow-list (PNG/JPG/PDF for KYC; PNG/JPG for recognition), 5 MB limit, `secure_filename`.
- **Location privacy:** volunteer GPS is opt-in only, browser GPS only (no background mobile tracking is claimed), positions expire after the admin-set retention period (default 24 h) and are visible only to managers/NGOs for assigned volunteers.
- **Secrets:** environment only (`.env.example` documents every variable); no real secret is in the repo. Google Maps browser key must be HTTP-referrer restricted; the server key never appears in JavaScript.
- **Audit:** every sensitive action writes to `audit_log` (viewable at `/pro/admin/audit` for super admins); delivery stages write to `delivery_events` (`/pro/deliveries/<id>`).
- **What this is not:** a food-safety checklist is screening, not FSSAI certification; the app claims no legal compliance or certification. Beneficiary names/phones are never exposed publicly.
- **Account deletion:** contact the platform admin — deletion is handled manually so linked donation/distribution history is not silently orphaned (documented limitation: no self-serve deletion UI yet).
