"""Annapurna AI Pro v4 tests — run: .venv/bin/python test_v4.py
Fresh seeded DB, Flask test client, every v4 module exercised end-to-end.
"""
import io
import os
import sqlite3
import sys
os.chdir(os.path.dirname(__file__))
os.environ.setdefault("ANNAPURNA_SEED_DEMO", "1")  # local test seeding opt-in (AN-01)
os.environ.setdefault("ANNAPURNA_DEMO_PASSWORD", "LocalTest123!")
DEMO_PW = os.environ["ANNAPURNA_DEMO_PASSWORD"]
import seed  # noqa: F401
import app as appmod

client = appmod.app.test_client()

import re as _re
_raw_post = client.post
def _csrf_post(path, *a, **kw):
    """Browser-equivalent POST: fetch the page CSRF token and submit it."""
    data = kw.get("data")
    if data is None or (isinstance(data, dict) and "csrf_token" not in data):
        m = _re.search(rb'name="csrf-token" content="([^"]+)"', client.get("/login").data)
        if m:
            kw["data"] = {**(data or {}), "csrf_token": m.group(1).decode()}
    return _raw_post(path, *a, **kw)
client.post = _csrf_post
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra and not cond else ""))


def login(email, pw):
    client.get("/logout")
    return client.post("/login", data={"email": email, "password": pw}, follow_redirects=True)


def db():
    c = sqlite3.connect("annapurna.db"); c.row_factory = sqlite3.Row; return c


# 1 PWA + security headers + hub
r = client.get("/static/manifest.json")
check("PWA manifest served", r.status_code == 200 and b"Annapurna" in r.data)
r = client.get("/sw.js")
check("service worker served at root scope", r.status_code == 200
      and r.headers.get("Service-Worker-Allowed") == "/")
r = client.get("/")
check("security headers present", r.headers.get("X-Content-Type-Options") == "nosniff"
      and r.headers.get("X-Frame-Options") == "SAMEORIGIN")
check("landing shows v4 tagline", b"Save Food. Share Hope" in r.data)
r = client.get("/v4/offline")
check("offline page honest", r.status_code == 200 and b"offline" in r.data.lower())

login("kitchen@annapurna.ai", DEMO_PW)
r = client.get("/v4")
check("v4 hub renders with counts", r.status_code == 200 and b"Smart Food Ecosystem" in r.data)
r = client.get("/v4/voice")
check("voice assistant page with unsupported handling", r.status_code == 200
      and b"SpeechRecognition" in r.data and b"not supported" in r.data)

# 2 spoilage + temperature log
r = client.get("/v4/spoilage")
check("spoilage page never certifies safe", r.status_code == 200 and b"never certifies" in r.data)
did = db().execute("SELECT id FROM donations WHERE status='eligible' LIMIT 1").fetchone()["id"]
r = client.post(f"/v4/donations/{did}/temperature", data={"temperature": "65"}, follow_redirects=True)
check("temperature log saved", b"logged for donation" in r.data
      and db().execute("SELECT COUNT(*) c FROM donation_temp_logs WHERE donation_id=?",
                       (did,)).fetchone()["c"] == 1)

# 3 route + heatmap + waste + impact + rewards
r = client.get("/v4/route")
check("route optimization renders stops", r.status_code == 200 and b"Route Optimization" in r.data)
r = client.get("/v4/heatmap")
check("heatmap renders points", r.status_code == 200 and b"Heatmap" in r.data)
r = client.get("/v4/waste-analytics")
check("waste analytics with recommendations", r.status_code == 200 and b"Recommendations" in r.data)
r = client.get("/v4/impact")
check("impact shows methodology", r.status_code == 200 and b"Methodology" in r.data and b"0.45" in r.data)
r = client.get("/v4/rewards")
check("rewards leaderboard renders", r.status_code == 200 and b"verified outcomes" in r.data)

# 4 fridges: deposit, expired refused, temperature alert
r = client.get("/v4/fridges")
check("fridges page shows demo fridge", r.status_code == 200 and b"Demo Community Fridge" in r.data)
fid = db().execute("SELECT id FROM community_fridges LIMIT 1").fetchone()["id"]
r = client.post(f"/v4/fridges/{fid}/record",
                data={"kind": "deposit", "food_name": "Test Milk", "quantity": "2",
                      "expiry_date": "2099-01-01"}, follow_redirects=True)
check("fridge deposit recorded", b"Deposit recorded" in r.data)
r = client.post(f"/v4/fridges/{fid}/record",
                data={"kind": "deposit", "food_name": "Old Milk", "quantity": "2",
                      "expiry_date": "2020-01-01"}, follow_redirects=True)
check("expired fridge deposit refused", b"must not be deposited" in r.data)
r = client.post(f"/v4/fridges/{fid}/temperature", data={"temperature": "9"}, follow_redirects=True)
check("fridge temp above 5C flagged", b"above 5" in r.data)

# 5 rescue events: create, assign, complete
r = client.post("/v4/events", data={"name": "Test Wedding Surplus", "event_type": "wedding",
                                    "event_date": "2099-01-01T18:00", "location": "Bareilly",
                                    "estimated_kg": "40"}, follow_redirects=True)
check("rescue event created", b"planned" in r.data)
eid = db().execute("SELECT id FROM food_rescue_events WHERE name='Test Wedding Surplus'").fetchone()["id"]
ngo_id = db().execute("SELECT id FROM users WHERE role='ngo'").fetchone()["id"]
r = client.post(f"/v4/events/{eid}/assign", data={"ngo_id": str(ngo_id)}, follow_redirects=True)
check("rescue event NGO assigned", b"assigned" in r.data)
r = client.post(f"/v4/events/{eid}/complete", data={"actual_kg": "36"}, follow_redirects=True)
check("rescue event completed with meals estimate", b"36 kg rescued" in r.data)

# 6 emergency help: create + duplicate prevented + status
login("beneficiary@annapurna.ai", DEMO_PW)
r = client.post("/v4/emergency-help",
                data={"name": "Test", "phone": "9999999999", "location": "Bareilly",
                      "people_count": "10", "urgency": "critical"}, follow_redirects=True)
check("emergency request alerts NGOs", b"verified NGO" in r.data)
r = client.post("/v4/emergency-help",
                data={"name": "Test", "phone": "9999999999", "location": "Bareilly",
                      "people_count": "10", "urgency": "critical"}, follow_redirects=True)
check("duplicate emergency request prevented", b"duplicate" in r.data.lower())
rid = db().execute("SELECT id FROM emergency_food_requests LIMIT 1").fetchone()["id"]
login("ngo@annapurna.ai", DEMO_PW)
r = client.post(f"/v4/emergency-help/{rid}/status", data={"status": "fulfilled"},
                follow_redirects=True)
check("NGO marks emergency fulfilled", b"marked fulfilled" in r.data)

# 7 support tickets: create + admin respond
login("volunteer@annapurna.ai", DEMO_PW)
r = client.post("/v4/support", data={"category": "technical", "subject": "Test ticket",
                                     "description": "GPS page slow", "priority": "normal"},
                follow_redirects=True)
check("support ticket created", b"Support ticket" in r.data and b"created" in r.data)
tid = db().execute("SELECT id FROM support_tickets LIMIT 1").fetchone()["id"]
login("admin@annapurna.ai", DEMO_PW)
r = client.post(f"/v4/support/{tid}/respond",
                data={"status": "resolved", "admin_response": "Fixed in v4."},
                follow_redirects=True)
check("admin responds to ticket", b"updated to resolved" in r.data)

# 8 favourites, recurring, images, contribute, privacy
login("ngo@annapurna.ai", DEMO_PW)
r = client.post(f"/v4/favourites/{did}", follow_redirects=True)
check("favourite saved", b"Saved" in r.data)
login("kitchen@annapurna.ai", DEMO_PW)
r = client.post("/v4/recurring", data={"food_name": "Daily Rice", "quantity": "10",
                                       "frequency": "daily", "pickup_location": "Shree Canteen",
                                       "packaging": "Steel", "storage_method": "Hot holding"},
                follow_redirects=True)
check("recurring donation saved", b"saved" in r.data)
rec_id = db().execute("SELECT id FROM recurring_donations LIMIT 1").fetchone()["id"]
r = client.post(f"/v4/recurring/{rec_id}/generate", follow_redirects=True)
check("recurring generates safety-pending draft", b"safety checklist" in r.data.lower())
r = client.post(f"/v4/donations/{did}/images",
                data={"images": (io.BytesIO(b"\x89PNG\r\n"), "food.png")},
                content_type="multipart/form-data", follow_redirects=True)
check("donation image uploaded", b"image(s) uploaded" in r.data)
img = db().execute("SELECT filename FROM donation_images LIMIT 1").fetchone()["filename"]
r = client.get(f"/uploads/donations/{img}")
check("donation image served", r.status_code == 200)
r = client.post("/v4/contribute", data={"amount": "500", "purpose": "Transport"},
                follow_redirects=True)
check("contribution honest when Razorpay unconfigured",
      b"no payment was taken" in r.data or b"Razorpay" in r.data)
r = client.post("/v4/privacy", data={"location_sharing": "on"}, follow_redirects=True)
check("privacy consents saved", b"Privacy preferences saved" in r.data)
r = client.get("/v4/privacy/export")
check("data export JSON without password", r.status_code == 200
      and b"password" not in r.data.lower().replace(b"passwords", b""))

# 9 REST API v1
client.post("/logout")  # GET /logout is a confirmation page by design
r = client.get("/api/v1/health")
check("API health envelope", r.status_code == 200 and r.get_json()["ok"] is True)
r = client.get("/api/v1/donations?per_page=5")
j = r.get_json()
check("API donations eligible-only paginated", j["ok"] and "total" in j
      and all(d["status"] in ("eligible", "requested") for d in j["data"]))
# Phase 3: api_spoilage is login-gated and only for eligible/completed donations
login("kitchen@annapurna.ai", DEMO_PW)
_sp = db().execute("SELECT id FROM donations WHERE status IN ('eligible','delivered','picked_up') LIMIT 1").fetchone()
_sp_id = _sp["id"] if _sp else did
r = client.get(f"/api/v1/donations/{_sp_id}/spoilage")
check("API spoilage risk", r.get_json() is not None and r.get_json()["ok"] and "band" in r.get_json()["data"])
r = client.get("/api/v1/donations/99999/spoilage")
check("API spoilage unknown donation 404 (logged in)", r.status_code == 404)
client.post("/logout")
r = client.get(f"/api/v1/donations/{_sp_id}/spoilage")
check("API spoilage requires login", r.status_code in (302, 401))
r = client.get("/api/v1/impact")
check("API impact", r.get_json()["ok"] and "kg_rescued" in r.get_json()["data"])
r = client.get("/api/v1/fridges")
check("API fridges", r.get_json()["ok"] and len(r.get_json()["data"]) >= 1)
r = client.get("/api/v1/me")
check("API me requires auth (401)", r.status_code == 401 and r.get_json()["ok"] is False)
r = client.get("/api/v1/donations/99999/spoilage")
check("API unknown donation 404 (logged out -> login redirect)", r.status_code in (302, 401, 404))

print(f"\n{len(passed)} passed, {len(failed)} failed")
if failed:
    print("FAILED:", failed); sys.exit(1)
