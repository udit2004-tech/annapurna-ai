# Annapurna AI API v1

Base: `/api/v1`. All responses use one envelope:
`{"ok": true, "data": ...}` or `{"ok": false, "error": "..."}`.
Public endpoints expose eligible food only — never beneficiary personal
data, phone numbers or expired/unsafe donations.

| Endpoint | Auth | Description |
|---|---|---|
| `GET /api/v1/health` | none | Status, version, server time |
| `GET /api/v1/donations?q=&category=&food_type=&page=&per_page=` | none | Eligible/requested donations, paginated (max 50/page), sorted by pickup deadline |
| `GET /api/v1/donations/<id>/spoilage` | none | Conservative spoilage-risk score, band, reasons (never a safety certificate) |
| `GET /api/v1/impact` | none | Delivered kg, meals/CO2e estimates, donor/NGO/volunteer counts |
| `GET /api/v1/fridges` | none | Active community fridges |
| `GET /api/v1/me` | session | Current user id, name, role; 401 when logged out |

Example:
```bash
curl "http://127.0.0.1:5000/api/v1/donations?category=rice&per_page=5"
```
Versioning: breaking changes go to `/api/v2`; v1 stays stable.
