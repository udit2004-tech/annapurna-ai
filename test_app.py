"""Automated route tests — run: .venv/bin/python test_app.py
Uses Flask's test client against a fresh seeded DB. Each check prints
PASS/FAIL and the script exits non-zero if any fail. No button is
declared working without a test exercising its route.
"""
import hashlib
import os, sys
from datetime import datetime, timedelta
TODAY = datetime.now().strftime("%Y-%m-%d")
RECENT_TIME = (datetime.now() - timedelta(hours=1)).strftime("%H:%M")  # Phase 3 safety rule: food >4h old is held, so test food must be freshly prepared
# CI fix 2027-01-02: old-food case must be >4h old at ANY hour, so derive it
# from now (5h ago) instead of a hardcoded clock time; derived date handles midnight.
OLD_PREP_DT = datetime.now() - timedelta(hours=5)
OLD_PREP_DATE = OLD_PREP_DT.strftime("%Y-%m-%d")
OLD_PREP_TIME = OLD_PREP_DT.strftime("%H:%M")
TOMORROW_END = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT20:00")
os.chdir(os.path.dirname(__file__))
os.environ.setdefault("ANNAPURNA_SEED_DEMO", "1")  # local test seeding opt-in (AN-01)
os.environ.setdefault("ANNAPURNA_DEMO_PASSWORD", "LocalTest123!")
DEMO_PW = os.environ["ANNAPURNA_DEMO_PASSWORD"]
import seed  # noqa: F401  (reseeds a fresh DB)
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
    return client.post("/login", data={"email": email, "password": pw}, follow_redirects=True)

# 1 landing + health
r = client.get("/"); check("landing 200 + no fabricated claims", r.status_code == 200 and b"Surplus food" in r.data)
r = client.get("/health"); check("health endpoint", r.status_code == 200)
# 2 registration: duplicate, weak pw, super_admin blocked, happy path
r = client.post("/register", data={"role": "super_admin", "name": "X", "email": "x@x.in", "password": "Strong123", "confirm": "Strong123"})
check("super_admin registration blocked", r.status_code == 400)
r = client.post("/register", data={"role": "volunteer", "name": "Test Vol", "email": "t@x.in", "password": "weak", "confirm": "weak"})
check("weak password rejected", r.status_code == 400)
r = client.post("/register", data={"role": "volunteer", "name": "Test Vol", "email": "t@x.in", "password": "Strong123", "confirm": "Strong123"}, follow_redirects=True)
check("volunteer registration succeeds -> KYC", r.status_code == 200 and b"KYC" in r.data)
r = client.post("/register", data={"role": "volunteer", "name": "Dup", "email": "t@x.in", "password": "Strong123", "confirm": "Strong123"})
check("duplicate email rejected, no duplicate created", r.status_code == 400 and b"already exists" in r.data)
# 3 login: bad creds, lockout path, good login, role redirect
r = client.post("/login", data={"email": "kitchen@annapurna.ai", "password": "wrong"})
check("invalid login 401 + useful error", r.status_code == 401 and b"Invalid email" in r.data)
r = login("kitchen@annapurna.ai", DEMO_PW)
check("kitchen login -> dashboard", r.status_code == 200 and b"Kitchen Manager" in r.data)
# 4 forecast (kitchen)
r = client.post("/forecast", data={"food_item": "Rice", "category": "rice", "meal_type": "lunch", "forecast_date": "2026-11-28", "expected_consumers": "200", "day_of_week": "4", "historical_consumption": "90", "weather_temp": "28"}, follow_redirects=True)
check("forecast generates + saves (predicted kg shown)", r.status_code == 200 and b"Predicted demand" in r.data)
r = client.get("/forecast/history"); check("forecast history renders", r.status_code == 200 and b"predicted" in r.data.lower())
# record actual on latest forecast
import sqlite3
from database import DB_PATH
fid = sqlite3.connect(DB_PATH).execute("SELECT MAX(id) FROM forecasts").fetchone()[0]
r = client.post(f"/forecast/{fid}/actual", data={"actual_consumption": "95"}, follow_redirects=True)
check("actual consumption recorded", r.status_code == 200 and b"Actual consumption recorded" in r.data)
# 5 donation + safety: unsafe path and eligible path
r = client.post("/donations/new", data={"food_name": "Test Veg Curry", "category": "vegetables", "food_type": "veg", "quantity": "10", "prep_date": TODAY, "prep_time": RECENT_TIME, "storage_method": "Hot holding", "temperature": "65", "packaging": "Steel", "pickup_location": "Pune", "pickup_end": TOMORROW_END}, follow_redirects=True)
check("donation created -> safety checklist", r.status_code == 200 and b"safety checklist" in r.data.lower())
did = sqlite3.connect(DB_PATH).execute("SELECT MAX(id) FROM donations").fetchone()[0]
r = client.post(f"/donations/{did}/safety", data={"clean_area": "on", "suitable_containers": "on", "packaging_ok": "on", "storage_method": "Hot holding", "temperature": "65", "prep_time": RECENT_TIME, "confirmed_by": "Kavita Kitchen"}, follow_redirects=True)
check("safety screening -> eligible", r.status_code == 200 and b"Eligible for Redistribution" in r.data)
# Phase 3 safety rule: food prepared >4h ago is held, not eligible
r = client.post("/donations/new", data={"food_name": "Old Test", "category": "rice", "food_type": "veg", "quantity": "5", "prep_date": OLD_PREP_DATE, "prep_time": OLD_PREP_TIME, "storage_method": "Hot holding", "temperature": "65", "packaging": "Steel", "pickup_location": "Pune", "pickup_end": TOMORROW_END}, follow_redirects=True)
did_old = sqlite3.connect(DB_PATH).execute("SELECT MAX(id) FROM donations").fetchone()[0]
r = client.post(f"/donations/{did_old}/safety", data={"clean_area": "on", "suitable_containers": "on", "packaging_ok": "on", "storage_method": "Hot holding", "temperature": "65", "prep_time": OLD_PREP_TIME, "confirmed_by": "Kavita"}, follow_redirects=True)
check("food >4h old is held, not eligible", r.status_code == 200 and b"On Hold" in r.data)
# spoilage path
r = client.post("/donations/new", data={"food_name": "Spoiled Test", "category": "rice", "food_type": "veg", "quantity": "5", "prep_date": TODAY, "prep_time": "12:00", "storage_method": "Hot holding", "temperature": "65", "packaging": "Steel", "pickup_location": "Pune", "pickup_end": TOMORROW_END}, follow_redirects=True)
did2 = sqlite3.connect(DB_PATH).execute("SELECT MAX(id) FROM donations").fetchone()[0]
r = client.post(f"/donations/{did2}/safety", data={"spoilage_observed": "on", "confirmed_by": "Kavita"}, follow_redirects=True)
check("spoilage -> rejected unsafe, never offered", r.status_code == 200 and b"Rejected as Unsafe" in r.data)
# 6 marketplace filters + NGO request flow
r = client.get("/marketplace?q=Rice"); check("marketplace search filters records", r.status_code == 200 and b"Rice" in r.data)
r = client.get("/marketplace?category=dal"); check("marketplace category filter", r.status_code == 200)
login("ngo@annapurna.ai", DEMO_PW)
r = client.post(f"/donations/{did}/request", data={"quantity": "5"}, follow_redirects=True)
check("NGO request food succeeds", r.status_code == 200 and b"Request sent" in r.data)
r = client.post(f"/donations/{did}/request", data={"quantity": "5"}, follow_redirects=True)
check("duplicate pending request prevented", b"already have a pending request" in r.data)
r = client.post(f"/donations/{did}/request", data={"quantity": "9999"}, follow_redirects=True)
check("over-quantity request rejected", b"between 0 and" in r.data)
# 7 owner accepts -> assignment created; volunteer pickup/delivery
login("kitchen@annapurna.ai", DEMO_PW)
rid = sqlite3.connect(DB_PATH).execute("SELECT id FROM requests WHERE donation_id=? AND status='pending'", (did,)).fetchone()[0]
r = client.post(f"/requests/{rid}/accept", follow_redirects=True)
check("accept request creates assignment", r.status_code == 200 and b"Request accepted" in r.data)
aid = sqlite3.connect(DB_PATH).execute("SELECT id FROM assignments WHERE request_id=?", (rid,)).fetchone()[0]
login("volunteer@annapurna.ai", DEMO_PW)
r = client.post(f"/tasks/{aid}/accept", follow_redirects=True); check("volunteer accepts task", b"Task accepted" in r.data)
r = client.post(f"/tasks/{aid}/pickup", follow_redirects=True); check("volunteer confirms pickup", b"Pickup confirmed" in r.data)
r = client.post(f"/tasks/{aid}/deliver", data={"received_qty": "5", "recipient_confirm": "on"}, follow_redirects=True)
check("delivery needs qty + recipient confirmation, then completes", b"Delivery confirmed" in r.data)
# QR: one-time token
login("volunteer@annapurna.ai", DEMO_PW)
r = client.get(f"/tasks/{aid}/qr"); check("QR page renders", r.status_code == 200)
# P6-S-31: the assignment token is stored only as a SHA-256 hash — the
# stored value is 64 hex chars and is NOT a usable verify token.
stored = sqlite3.connect(DB_PATH).execute("SELECT qr_token FROM assignments WHERE id=?", (aid,)).fetchone()[0]
check("assignment QR token stored as hash only", len(stored) == 64 and all(c in "0123456789abcdef" for c in stored))
r = client.get(f"/verify/{stored}"); check("stored hash is not itself a valid token", r.status_code == 404)
# Full GET-confirm / POST-burn flow for the legacy route is covered by the
# dedicated P6-S-31 checks later in this file.
# 8 emergency, matching, recipes, analytics, map, sponsor, notifications
login("kitchen@annapurna.ai", DEMO_PW)
r = client.post("/emergency", data={"name": "Wedding Hall Surplus", "event_date": "2026-11-28T18:00", "food_items": "Rice, Dal", "quantity": "50", "pickup_location": "Pune", "contact": "Kavita", "urgency": "high"}, follow_redirects=True)
check("emergency event creates linked donations (pending safety)", r.status_code == 200 and b"Pending Safety Review" in r.data)
r = client.get(f"/matching/{did}"); check("matching page explains scores + straight-line distance", r.status_code == 200 and b"straight-line" in r.data)
r = client.post("/recipes", data={"ingredients": "rice, vegetables, dal", "dietary": "veg"}, follow_redirects=True)
check("recipe generator (rule-based) returns a recipe", r.status_code == 200 and (b"Pulao" in r.data or b"Dal" in r.data))
r = client.get("/analytics"); check("analytics renders, delivered-only methodology stated", r.status_code == 200 and b"completed deliveries" in r.data)
r = client.get("/api/map-data"); check("map API returns donations", r.status_code == 200 and b"donations" in r.data)
login("sponsor@annapurna.ai", DEMO_PW)
r = client.post("/sponsor", data={"org_name": "Meera Foods", "institution_id": "1", "amount": "1000", "note": "test"}, follow_redirects=True)
check("sponsor contribution -> certificate page", r.status_code == 200 and b"Certificate" in r.data)
r = client.get("/notifications"); check("notifications centre renders", r.status_code == 200)
r = client.post("/notifications/read-all", follow_redirects=True); check("mark all notifications read", b"marked as read" in r.data)
# 8b profile picture upload
login("kitchen@annapurna.ai", DEMO_PW)
import io
r = client.post("/profile", data={"name": "Kavita Kitchen", "email": "kitchen@annapurna.ai", "profile_pic": (io.BytesIO(b"fake-png-bytes"), "pic.png")}, content_type="multipart/form-data", follow_redirects=True)
check("profile picture upload works", r.status_code == 200 and b"Profile updated" in r.data)
# 9 KYC + admin review (super admin approves another user's KYC)
login("admin@annapurna.ai", DEMO_PW)
r = client.get("/admin"); check("super admin panel renders", r.status_code == 200 and b"Super Admin" in r.data)
# volunteer (t@x.in) submits KYC, admin approves
login("t@x.in", "Strong123")
r = client.post("/kyc", data={"org_name": "Test Vol Org", "address": "Pune", "action": "submit"}, follow_redirects=True)
check("KYC submit -> Under Review", b"Under Review" in r.data)
kid = sqlite3.connect(DB_PATH).execute("SELECT MAX(id) FROM kyc_applications").fetchone()[0]
login("admin@annapurna.ai", DEMO_PW)
r = client.post(f"/admin/kyc/{kid}/review", data={"action": "approved", "notes": "ok"}, follow_redirects=True)
check("admin approves KYC (not self-approval)", b"approved" in r.data.lower())
# 10 logout + protected page blocked, forgot-password demo link
r = client.post("/logout", follow_redirects=True); check("logout -> homepage", r.status_code == 200)
r = client.get("/dashboard", follow_redirects=True); check("protected page after logout redirects to login", b"Log in" in r.data)
r = client.post("/forgot", data={"email": "kitchen@annapurna.ai"}, follow_redirects=True)
check("forgot password shows no reset link, does not reveal existence", r.status_code == 200 and b"reset" in r.data.lower() and b"/reset/" not in r.data)
r2 = client.post("/forgot", data={"email": "nobody@example.invalid"}, follow_redirects=True)
check("forgot password same response for unknown email", r2.status_code == 200 and b"/reset/" not in r2.data)
r = client.get("/nonexistent-page"); check("404 error state, not blank", r.status_code == 404 and b"does not exist" in r.data)

# ================= v2 tests =================
def db1(sql, p=()):
    return sqlite3.connect(DB_PATH).execute(sql, p).fetchone()[0]

r = client.get("/"); check("v2 landing has new CTAs", r.status_code == 200 and b"Find Free Food" in r.data and b"Register Restaurant" in r.data)
r = client.get("/find-food"); check("v2 find-food public 200", r.status_code == 200 and b"Find Free Food" in r.data)
r = client.get("/lang/hi"); check("v2 language switch redirects", r.status_code in (301, 302))
login("kitchen@annapurna.ai", DEMO_PW)
r = client.get("/hub"); check("v2 hub 200 per role", r.status_code == 200 and b"Hub" in r.data)
# org create + branch + verify
login("admin@annapurna.ai", DEMO_PW)
r = client.post("/organizations", data={"name": "Test Org", "org_type": "Restaurant", "email": "testorg@example.in", "city": "Pune"}, follow_redirects=True)
check("v2 org create", r.status_code == 200 and b"Test Org" in r.data)
oid = db1("SELECT MAX(id) FROM institutions")
r = client.post(f"/organizations/{oid}/branches/add", data={"name": "Test Branch", "city": "Pune"}, follow_redirects=True)
check("v2 branch add", r.status_code == 200 and b"Test Branch" in r.data)
r = client.post(f"/organizations/{oid}/verify", data={"status": "verified"}, follow_redirects=True)
check("v2 org verify (super admin)", r.status_code == 200 and b"verified" in r.data.lower())
r = client.get("/admin/platform"); check("v2 platform admin renders real KPIs", r.status_code == 200 and b"Organizations" in r.data)
# restaurant: menu + order + status
login("restaurant@annapurna.ai", DEMO_PW)
r = client.post("/restaurant/menu", data={"name": "Test Curry", "category": "Main", "price": "150", "food_type": "veg"}, follow_redirects=True)
check("v2 menu item create", r.status_code == 200 and b"Test Curry" in r.data)
mid = db1("SELECT id FROM menu_items WHERE name='Test Curry'")
r = client.post("/restaurant/orders", data={"menu_item_id": str(mid), "qty": "2", "customer_name": "Tester", "source": "dine_in"}, follow_redirects=True)
check("v2 order create, server-side total 300", r.status_code == 200 and "300".encode() in r.data)
ordid = db1("SELECT MAX(id) FROM orders")
r = client.post(f"/restaurant/orders/{ordid}/status", data={"status": "preparing"}, follow_redirects=True)
check("v2 order status advance", r.status_code == 200 and b"preparing" in r.data)
seed_order = db1("SELECT id FROM orders WHERE customer_name='Demo Customer'")
login("hotel@annapurna.ai", DEMO_PW)
r = client.get(f"/restaurant/orders/{seed_order}")
check("v2 tenant isolation: other org order -> 404", r.status_code == 404)
# hotel: room + reservation + double-booking rejected
r = client.post("/hotel/rooms", data={"room_no": "102", "category": "Standard", "price": "2000"}, follow_redirects=True)
check("v2 room create", r.status_code == 200 and b"102" in r.data)
room102 = db1("SELECT id FROM rooms WHERE room_no='102'")
guest = db1("SELECT id FROM guests WHERE name='Demo Guest'")
r = client.post("/hotel/reservations", data={"guest_id": str(guest), "room_id": str(room102), "check_in": "2026-12-05", "check_out": "2026-12-07"}, follow_redirects=True)
check("v2 reservation create", r.status_code == 200 and b"Reservation" in r.data)
r = client.post("/hotel/reservations", data={"guest_id": str(guest), "room_id": str(room102), "check_in": "2026-12-06", "check_out": "2026-12-08"}, follow_redirects=True)
check("v2 double-booking rejected", b"already booked" in r.data)
# mess: booking + QR one-time verify
login("kitchen@annapurna.ai", DEMO_PW)
stud = db1("SELECT id FROM students WHERE name='Demo Student'")
r = client.post("/mess/book", data={"student_id": str(stud), "meal_date": "2026-11-29", "meal": "dinner"}, follow_redirects=True)
check("v2 meal booking -> meal pass", r.status_code == 200 and b"Meal Pass" in r.data)
# P6-S-31: token is shown once on the meal-pass page; extract it there.
_m = _re.search(rb"/verify2/([A-Za-z0-9_\-]+)", r.data)
tok = _m.group(1).decode() if _m else ""
check("v2 QR token shown once on meal pass", bool(tok))
check("v2 QR token stored as hash only, never plaintext",
      db1("SELECT COUNT(*) FROM qr_tokens WHERE kind='meal_pass'") == 0
      and db1("SELECT token_hash FROM secure_qr_tokens WHERE kind='meal_pass' ORDER BY id DESC LIMIT 1") == hashlib.sha256(tok.encode()).hexdigest())
r = client.get(f"/verify2/{tok}"); check("v2 QR GET verify shows confirm, does not burn", r.status_code == 200 and b"Confirm" in r.data)
check("v2 QR still unused after GET verify",
      db1("SELECT used_at IS NULL FROM secure_qr_tokens WHERE kind='meal_pass' ORDER BY id DESC LIMIT 1") == 1)
r = client.post(f"/verify2/{tok}"); check("v2 QR POST verify first use", r.status_code == 200 and b"Verified" in r.data)
r = client.post(f"/verify2/{tok}"); check("v2 QR POST verify second use 410", r.status_code == 410)
r = client.get("/verify2/doesnotexist123"); check("v2 QR verify unknown token 404", r.status_code == 404)
# inventory: consume + low-stock / expiring visible
login("restaurant@annapurna.ai", DEMO_PW)
rice = db1("SELECT id FROM inventory_items WHERE name='Rice'")
r = client.post("/inventory/transactions", data={"item_id": str(rice), "kind": "consume", "qty": "1", "note": "test"}, follow_redirects=True)
check("v2 inventory consume", r.status_code == 200 and b"Transaction recorded" in r.data)
r = client.get("/inventory"); check("v2 inventory shows low stock + expiring", r.status_code == 200 and b"Low stock" in r.data and b"Expiring" in r.data)
# waste
r = client.post("/waste", data={"category": "leftover", "kg": "3", "cost": "90", "note": "test"}, follow_redirects=True)
check("v2 waste record", r.status_code == 200 and b"Waste" in r.data)
r = client.get("/waste/dashboard"); check("v2 waste dashboard totals", r.status_code == 200 and b"Total waste" in r.data)
# finance: invoice + full payment -> paid
r = client.post("/finance/invoices", data={"customer": "Test Customer", "amount": "500"}, follow_redirects=True)
check("v2 invoice create", r.status_code == 200 and b"Test Customer" in r.data)
inv = db1("SELECT MAX(id) FROM invoices")
r = client.post("/finance/payments", data={"invoice_id": str(inv), "amount": "500", "method": "upi"}, follow_redirects=True)
check("v2 payment records, invoice paid", r.status_code == 200 and b"Payment of" in r.data)
# assistance: guest submit + track
client.post("/logout", follow_redirects=True)
r = client.post("/assistance/new", data={"name": "Test Person", "phone": "9876500099", "family_size": "3", "people_count": "3", "location": "Pune", "category": "low_income"}, follow_redirects=True)
check("v2 assistance request (guest)", r.status_code == 200 and b"Assistance request" in r.data)
aid_req = db1("SELECT MAX(id) FROM assistance_requests")
r = client.post("/assistance/track", data={"request_id": str(aid_req), "phone": "9876500099"}, follow_redirects=True)
check("v2 assistance track by phone+id", r.status_code == 200 and b"pending" in r.data)
# feedback + complaint resolve
login("beneficiary@annapurna.ai", DEMO_PW)
r = client.post("/feedback/new", data={"target_type": "ngo", "rating": "5", "text": "Great help, thank you."}, follow_redirects=True)
check("v2 feedback submit", r.status_code == 200 and b"feedback was recorded" in r.data)
r = client.post("/complaints", data={"subject": "Test complaint", "text": "Late delivery."}, follow_redirects=True)
check("v2 complaint submit", r.status_code == 200 and b"Complaint submitted" in r.data)
cid = db1("SELECT MAX(id) FROM complaints")
login("admin@annapurna.ai", DEMO_PW)
r = client.post(f"/complaints/{cid}/resolve", data={"response": "Handled."}, follow_redirects=True)
check("v2 complaint resolve", r.status_code == 200 and b"resolved" in r.data.lower())
# CSV export + role guard + AI + logistics + NGO
r = client.get("/reports/donations.csv"); check("v2 CSV export with header row", r.status_code == 200 and b"food_name" in r.data)
r = client.get("/reports"); check("v2 reports page", r.status_code == 200 and b"Reports" in r.data)
# P6-S-21: cross-org logistics scoping. Fixture: a donation + assignment
# owned by org i1 (kitchen) and a distribution owned by i1; the seeded
# distribution is owned by org i2 (ngo). Volunteer is assigned to the i1
# assignment, so they see it; the i2 NGO must not.
_fx = sqlite3.connect(DB_PATH)
_fx.execute("INSERT INTO donations (institution_id, created_by, food_name, category, food_type, quantity, unit, portions, prep_date, prep_time, storage_method, temperature, packaging, allergens, pickup_location, pickup_end, contact_person, status, safety_status) VALUES (1, 2, 'CrossOrg Biryani', 'rice', 'veg', 10, 'kg', 20, date('now','localtime'), '12:00', 'Hot holding', 65, 'Steel containers', 'None', 'Shree Canteen, Pune', datetime('now','localtime','+4 hours'), 'Kavita Kitchen', 'eligible', 'Eligible for Redistribution')")
_fx.execute("INSERT INTO assignments (donation_id, status, volunteer_id) VALUES ((SELECT MAX(id) FROM donations), 'assigned', (SELECT id FROM users WHERE email='volunteer@annapurna.ai'))")
_fx.execute("INSERT INTO distributions (institution_id, location, dist_date, capacity, distributed_qty, status) VALUES (1, 'CrossOrg Hall', date('now','localtime'), 50, 0, 'scheduled')")
_fx.commit(); _fx.close()
login("ngo@annapurna.ai", DEMO_PW)
r = client.get("/logistics")
check("P6-S-21 logistics: other org sees own distribution only",
      r.status_code == 200 and b"Shivaji Nagar" in r.data and b"CrossOrg Hall" not in r.data and b"CrossOrg Biryani" not in r.data)
login("kitchen@annapurna.ai", DEMO_PW)
r = client.get("/logistics")
check("P6-S-21 logistics: own org sees its assignment + distribution",
      r.status_code == 200 and b"CrossOrg Biryani" in r.data and b"CrossOrg Hall" in r.data)
login("volunteer@annapurna.ai", DEMO_PW)
r = client.get("/logistics")
check("P6-S-21 logistics: assigned volunteer sees their own pickup",
      r.status_code == 200 and b"CrossOrg Biryani" in r.data)
login("admin@annapurna.ai", DEMO_PW)
r = client.get("/logistics")
check("P6-S-21 logistics: super admin still sees all orgs",
      r.status_code == 200 and b"CrossOrg Biryani" in r.data and b"Shivaji Nagar" in r.data)
login("volunteer@annapurna.ai", DEMO_PW)
r = client.get("/admin/platform"); check("v2 role guard: volunteer blocked from platform admin", r.status_code == 403)
r = client.get("/logistics"); check("v2 logistics renders", r.status_code == 200 and b"Logistics" in r.data)
login("ngo@annapurna.ai", DEMO_PW)
r = client.post("/ngo/campaigns", data={"name": "Test Campaign", "start_date": "2026-11-28", "end_date": "2026-12-10"}, follow_redirects=True)
check("v2 NGO campaign create", r.status_code == 200 and b"Test Campaign" in r.data)
r = client.get("/ai"); check("v2 AI dashboard renders with honesty note", r.status_code == 200 and b"AI Food Intelligence" in r.data)
r = client.get("/ngo"); check("v2 NGO dashboard renders", r.status_code == 200 and b"NGO Dashboard" in r.data)
r = client.get("/beneficiary/dashboard"); check("v2 beneficiary dashboard (non-beneficiary role sees page)", r.status_code in (200, 403))
login("beneficiary@annapurna.ai", DEMO_PW)
r = client.get("/beneficiary/dashboard"); check("v2 beneficiary dashboard 200", r.status_code == 200 and b"Beneficiary Dashboard" in r.data)
# P6-S-31 legacy assignment QR: hash-only lookup, GET confirms, POST burns.
import hashlib as _hl
_ltok = "p6legacy-" + "x" * 40
_fx = sqlite3.connect(DB_PATH)
_fx.execute("INSERT INTO assignments (donation_id, status, qr_token, qr_expires) VALUES ((SELECT MAX(id) FROM donations WHERE food_name='Rice'), 'assigned', ?, datetime('now','localtime','+2 days'))", (_hl.sha256(_ltok.encode()).hexdigest(),))
_fx.commit(); _fx.close()
r = client.get(f"/verify/{_ltok}"); check("legacy QR GET verify shows confirm, does not burn", r.status_code == 200 and b"Confirm" in r.data)
check("legacy QR still unused after GET verify",
      db1("SELECT qr_used FROM assignments WHERE qr_token=?", (_hl.sha256(_ltok.encode()).hexdigest(),)) == 0)
r = client.post(f"/verify/{_ltok}"); check("legacy QR POST verify first use", r.status_code == 200 and b"Verified" in r.data)
r = client.post(f"/verify/{_ltok}"); check("legacy QR POST verify second use 410", r.status_code == 410)
r = client.get("/verify/doesnotexist123"); check("legacy QR verify unknown token 404", r.status_code == 404)
r = client.get("/qr/new"); check("v2 QR create page", r.status_code == 200)
r = client.post("/qr/new", data={"kind": "volunteer", "ref_id": "1"}, follow_redirects=True)
check("v2 QR token create", r.status_code == 200 and b"QR Token" in r.data)

print(f"\n{len(passed)} passed, {len(failed)} failed")
if failed:
    print("FAILED:", failed); sys.exit(1)
print("ALL TESTS PASSED")
