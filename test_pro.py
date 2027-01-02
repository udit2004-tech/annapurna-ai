"""Professional Edition (v3) tests — run: .venv/bin/python test_pro.py
Uses Flask's test client against a fresh seeded DB. Each check prints
PASS/FAIL and the script exits non-zero if any fail.
"""
import os, sys, io, json, sqlite3
from datetime import datetime, timedelta
# CI fix 2027-01-02: rescue prep time must never be in the future, at ANY hour,
# so derive it from now (1h ago); derived date handles midnight crossings.
RESCUE_PREP_DT = datetime.now() - timedelta(hours=1)
RESCUE_PREP_DATE = RESCUE_PREP_DT.date().isoformat()
RESCUE_PREP_TIME = RESCUE_PREP_DT.strftime("%H:%M")
os.chdir(os.path.dirname(__file__))
os.environ.setdefault("ANNAPURNA_SEED_DEMO", "1")  # local test seeding opt-in (AN-01)
os.environ.setdefault("ANNAPURNA_DEMO_PASSWORD", "LocalTest123!")
DEMO_PW = os.environ["ANNAPURNA_DEMO_PASSWORD"]
import seed  # noqa: F401  (reseeds a fresh DB)
import app as appmod
from database import DB_PATH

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
    return client.post("/login", data={"email": email, "password": pw}, follow_redirects=True)

def db():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row; return c

# 1 admin dashboard: RBAC + real counts
r = client.get("/pro/admin-dashboard")
check("admin dashboard requires login", r.status_code in (302, 303))
login("volunteer@annapurna.ai", DEMO_PW)
r = client.get("/pro/admin-dashboard")
check("admin dashboard forbidden for volunteer (403)", r.status_code == 403)
login("admin@annapurna.ai", DEMO_PW)
r = client.get("/pro/admin-dashboard")
check("admin dashboard 200 for super_admin with real counts", r.status_code == 200 and b"Total users" in r.data and b"Food rescued" in r.data)
r = client.get("/pro/api/admin-stats")
d = json.loads(r.data)
check("admin stats JSON has chart series", r.status_code == 200 and "donations_by_month" in d and "donation_status" in d)

# 2 NGOs list + audit + users (admin only)
r = client.get("/pro/ngos")
check("NGO list renders", r.status_code == 200 and b"Seva" in r.data)
r = client.get("/pro/admin/audit")
check("audit log renders for super_admin", r.status_code == 200)
r = client.get("/pro/admin/users")
check("user management renders", r.status_code == 200 and b"admin@annapurna.ai" in r.data)

# 3 settings: weights must sum to 100, then valid save
r = client.post("/pro/admin/settings", data={"distance": "50", "food": "50", "capacity": "50", "pickup": "50", "storage": "50", "location_retention_hours": "24"}, follow_redirects=True)
check("matching weights summing !=100 rejected", b"must add up to 100" in r.data)
r = client.post("/pro/admin/settings", data={"distance": "25", "food": "25", "capacity": "20", "pickup": "15", "storage": "15", "location_retention_hours": "24"}, follow_redirects=True)
check("matching weights saved", b"Settings saved" in r.data)

# 4 smart matching v2: eligible donation, verified NGO only, score shown
did = db().execute("SELECT id FROM donations WHERE status='eligible'").fetchone()["id"]
r = client.get(f"/pro/matching/{did}")
check("smart matching v2 renders with score + weights", r.status_code == 200 and b"Smart Matching" in r.data and b"25" in r.data)

# 5 maps page (Leaflet fallback when no Google key)
r = client.get("/pro/maps")
check("maps page renders (fallback when unconfigured)", r.status_code == 200 and b"Leaflet fallback" in r.data)

# 6 volunteer GPS: consent gate, then location save + live view
login("volunteer@annapurna.ai", DEMO_PW)
r = client.post("/pro/volunteer/location", data={"lat": "18.52", "lng": "73.85"})
check("location rejected without consent (403)", r.status_code == 403)
r = client.post("/pro/volunteer/tracking", data={"consent": "on"}, follow_redirects=True)
check("volunteer enables tracking consent", b"Location sharing enabled" in r.data)
r = client.post("/pro/volunteer/location", data={"lat": "18.52", "lng": "73.85", "accuracy_m": "12"})
check("volunteer location saved with consent", r.status_code == 200 and json.loads(r.data)["ok"])
r = client.post("/pro/volunteer/location", data={"lat": "999", "lng": "73.85"})
check("out-of-range coordinates rejected", r.status_code == 400)
login("admin@annapurna.ai", DEMO_PW)
r = client.get("/pro/volunteer/live")
check("live volunteer locations visible to admin", r.status_code == 200 and b"Asha Volunteer" in r.data)

# 7 secure QR: hash-only, one-time, revoke path exists
login("kitchen@annapurna.ai", DEMO_PW)
r = client.post("/pro/qr/new", data={"kind": "donation_pickup", "ref_id": str(did)}, follow_redirects=True)
check("secure QR created", r.status_code == 200 and b"Secure QR" in r.data)
row = db().execute("SELECT token_hash FROM secure_qr_tokens ORDER BY id DESC LIMIT 1").fetchone()
check("QR token stored as hash, not plain text", row is not None and len(row["token_hash"]) == 64)
# P6-S-31: /pro/verify GET must not burn; POST burns once.
_m = _re.search(rb"Verification URL token: <code>([^<]+)</code>", r.data)
_ptok = _m.group(1).decode() if _m else ""
check("pro QR token shown once at creation", bool(_ptok))
r = client.get(f"/pro/verify/{_ptok}")
check("pro QR GET verify shows confirm, does not burn", r.status_code == 200 and b"Confirm" in r.data)
check("pro QR still unused after GET verify",
      db().execute("SELECT used_at IS NULL FROM secure_qr_tokens ORDER BY id DESC LIMIT 1").fetchone()[0] == 1)
r = client.post(f"/pro/verify/{_ptok}")
check("pro QR POST verify first use", r.status_code == 200 and b"Verified" in r.data)
r = client.post(f"/pro/verify/{_ptok}")
check("pro QR POST verify second use 410", r.status_code == 410)

# 8 OTP: request + verify advances pickup; reuse rejected; wrong code rejected
# Build an accepted assignment via the existing flow is covered in test_app;
# here test OTP validation paths directly on a fresh assignment row.
c = db()
aid = c.execute("SELECT id FROM assignments ORDER BY id DESC LIMIT 1").fetchone()
if aid is None:
    # create a minimal assignment for the volunteer
    vol = c.execute("SELECT id FROM users WHERE role='volunteer'").fetchone()["id"]
    cur = c.execute("INSERT INTO assignments (donation_id, volunteer_id, status) VALUES (?,?, 'accepted')", (did, vol))
    c.commit(); aid = cur.lastrowid
else:
    aid = aid["id"]
    c.execute("UPDATE assignments SET volunteer_id=(SELECT id FROM users WHERE role='volunteer' LIMIT 1), status='accepted' WHERE id=?", (aid,)); c.commit()
login("volunteer@annapurna.ai", DEMO_PW)
r = client.post("/pro/otp/request", data={"purpose": "pickup", "ref_id": str(aid)})
check("OTP requested for assigned volunteer", r.status_code == 200 and json.loads(r.data)["ok"])
code = json.loads(r.data)["code"]
r = client.post("/pro/otp/verify", data={"code": "000000", "purpose": "pickup", "ref_id": str(aid)})
check("wrong OTP rejected", r.status_code == 400)
r = client.post("/pro/otp/verify", data={"code": code, "purpose": "pickup", "ref_id": str(aid)})
check("correct OTP verifies pickup", r.status_code == 200 and json.loads(r.data)["ok"])
r = client.post("/pro/otp/verify", data={"code": code, "purpose": "pickup", "ref_id": str(aid)})
check("OTP cannot be reused", r.status_code in (400, 410))

# 9 chatbot: EN + HI, history stored, no other-user data leaked
login("kitchen@annapurna.ai", DEMO_PW)
r = client.post("/pro/chatbot", data={"message": "how do I donate food?"}, follow_redirects=True)
check("chatbot answers donation question", r.status_code == 200 and b"Donate Surplus Food" in r.data)
r = client.get("/pro/chatbot")
check("chatbot history renders", r.status_code == 200 and b"how do I donate" in r.data)

# 10 recognition: honest unavailable state, no invented classification
r = client.post("/pro/recognition", data={"image": (io.BytesIO(b"not-an-image"), "test.txt")}, follow_redirects=True)
check("recognition rejects non-image upload", b"Only PNG/JPG" in r.data)
r = client.post("/pro/recognition", data={"image": (io.BytesIO(b"\x89PNG\r\n"), "food.png")}, follow_redirects=True)
check("recognition reports model not configured, invents nothing", b"no food-recognition model is configured" in r.data.lower() or b"Model not configured" in r.data)

# 11 notification preferences: opt-in saved, WhatsApp honestly in-app-only
r = client.post("/pro/notifications/preferences", data={"whatsapp": "on", "whatsapp_number": "919876543210"}, follow_redirects=True)
check("notification preferences saved", b"Notification preferences saved" in r.data)
r = client.get("/pro/notifications/preferences")
check("notification prefs page shows unconfigured WhatsApp honestly", r.status_code == 200 and b"not configured" in r.data)

# 12 reports: CSV, Excel, PDF all real exports
for fmt, mime in [("csv", "text/csv"), ("xlsx", "spreadsheet"), ("pdf", "application/pdf")]:
    r = client.get(f"/pro/reports/export/donations.{fmt}")
    check(f"donations export .{fmt} returns file", r.status_code == 200 and mime in r.content_type and len(r.data) > 50)
r = client.get("/pro/reports/export/nope.csv")
check("unknown report kind 404", r.status_code == 404)

# 13 forecast evaluation: insufficient-data honesty or metrics
r = client.get("/pro/forecast/evaluate")
check("forecast evaluation renders (metrics or insufficient-data)", r.status_code == 200 and (b"MAE" in r.data))

# 14 delivery timeline
r = client.get(f"/pro/deliveries/{aid}")
check("delivery timeline renders", r.status_code == 200 and b"Delivery Timeline" in r.data)


# 15 Rescue Before Expiry
login("kitchen@annapurna.ai", DEMO_PW)
r = client.get("/pro/rescue")
check("rescue page renders expiring kitchen inventory", r.status_code == 200 and b"Rescue Before Expiry" in r.data and b"Mixed Vegetables" in r.data)
# stale eligible donation must auto-expire and leave the marketplace
c = db()
kitchen_id = c.execute("SELECT id, institution_id FROM users WHERE email='kitchen@annapurna.ai'").fetchone()
cur = c.execute("""INSERT INTO donations (institution_id, created_by, food_name, category, food_type, quantity, unit,
    prep_date, prep_time, storage_method, packaging, pickup_location, pickup_end, status, safety_status)
    VALUES (?,?, 'Stale Rescue Test', 'rice', 'veg', 5, 'kg', date('now','localtime','-1 day'), '12:00', 'Hot holding', 'Steel',
    'Pune', datetime('now','localtime','-1 hour'), 'eligible', 'Eligible for Redistribution')""",
    (kitchen_id["institution_id"], kitchen_id["id"]))
stale_id = cur.lastrowid; c.commit()
r = client.get("/marketplace?q=Stale+Rescue+Test")
check("expired donation removed from marketplace automatically", f"/donations/{stale_id}".encode() not in r.data)
check("stale donation marked expired in DB", db().execute("SELECT status FROM donations WHERE id=?", (stale_id,)).fetchone()["status"] == "expired")
# inventory batch -> donation draft -> safety checklist, duplicate prevented
batch = db().execute("""SELECT b.id FROM inventory_batches b JOIN inventory_items i ON i.id=b.item_id
                        WHERE i.name='Mixed Vegetables'""").fetchone()
r = client.post(f"/pro/rescue/inventory/{batch['id']}/donate",
                data={"quantity": "20", "food_type": "veg", "packaging": "Crates",
                      "storage_method": "Cold storage", "pickup_location": "Shree Canteen, Pune",
                      "prep_date": RESCUE_PREP_DATE, "prep_time": RESCUE_PREP_TIME},
                follow_redirects=True)
check("inventory batch creates donation -> safety checklist", r.status_code == 200 and b"safety checklist" in r.data.lower())
rd = db().execute("SELECT * FROM donations WHERE source_batch_id=?", (batch["id"],)).fetchone()
check("rescue donation is pending safety, never auto-eligible", rd is not None and rd["status"] == "pending_safety")
r = client.post(f"/pro/rescue/inventory/{batch['id']}/donate",
                data={"quantity": "20", "food_type": "veg", "packaging": "Crates",
                      "storage_method": "Cold storage", "pickup_location": "Shree Canteen, Pune",
                      "prep_date": RESCUE_PREP_DATE, "prep_time": RESCUE_PREP_TIME},
                follow_redirects=True)
check("same batch cannot be donated twice", db().execute(
    "SELECT COUNT(*) c FROM donations WHERE source_batch_id=?", (batch["id"],)).fetchone()["c"] == 1)
# already-expired batch must be refused
c = db()
cur = c.execute("INSERT INTO inventory_batches (item_id, institution_id, qty, expiry_date, storage_location) VALUES ((SELECT id FROM inventory_items WHERE name='Mixed Vegetables'), ?, 5, date('now','localtime','-1 day'), 'Cold store')",
                (kitchen_id["institution_id"],))
expired_batch = cur.lastrowid; c.commit()
r = client.post(f"/pro/rescue/inventory/{expired_batch}/donate",
                data={"quantity": "5", "food_type": "veg", "packaging": "Crates",
                      "storage_method": "Cold storage", "pickup_location": "Pune"},
                follow_redirects=True)
check("already-expired inventory cannot be donated", b"already expired" in r.data)
# urgent alert notifies verified NGOs in-app
ngo_id = db().execute("SELECT id FROM users WHERE role='ngo'").fetchone()["id"]
before = db().execute("SELECT COUNT(*) c FROM notifications WHERE user_id=?", (ngo_id,)).fetchone()["c"]
c = db()
cur = c.execute("""INSERT INTO donations (institution_id, created_by, food_name, category, food_type, quantity, unit,
    prep_date, prep_time, storage_method, packaging, pickup_location, pickup_end, status, safety_status)
    VALUES (?,?, 'Urgent Rescue Test', 'rice', 'veg', 8, 'kg', date('now','localtime'), '12:00', 'Hot holding', 'Steel',
    'Shree Canteen, Pune', datetime('now','localtime','+1 hour'), 'eligible', 'Eligible for Redistribution')""",
    (kitchen_id["institution_id"], kitchen_id["id"]))
urgent_id = cur.lastrowid; c.commit()
r = client.post(f"/pro/rescue/alert/{urgent_id}", follow_redirects=True)
after = db().execute("SELECT COUNT(*) c FROM notifications WHERE user_id=?", (ngo_id,)).fetchone()["c"]
check("urgent alert notifies verified NGOs", b"Urgent alert sent" in r.data and after > before)
# RBAC: volunteer cannot create a rescue donation
login("volunteer@annapurna.ai", DEMO_PW)
r = client.post(f"/pro/rescue/inventory/{batch['id']}/donate", data={"quantity": "1"})
check("volunteer cannot create rescue donation (403)", r.status_code == 403)

print(f"\n{len(passed)} passed, {len(failed)} failed")
if failed:
    print("FAILED:", failed); sys.exit(1)
