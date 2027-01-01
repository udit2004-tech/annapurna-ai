"""Seed LOCAL demo data only.
Run: ANNAPURNA_SEED_DEMO=1 ANNAPURNA_DEMO_PASSWORD='<choose-locally>' .venv/bin/python seed.py
Refuses to run without the explicit opt-in, and always refuses on
production/public hosts (Vercel/Render/production env). Demo passwords
are never hardcoded or published: they come from ANNAPURNA_DEMO_PASSWORD
or are generated once and printed to this local terminal only.
Resets the local annapurna.db. Coordinates are labelled demo (Pune).
"""
import os
import secrets as _secrets
import sqlite3
import sys

if os.environ.get("ANNAPURNA_SEED_DEMO") != "1":
    sys.exit("Refusing to seed: set ANNAPURNA_SEED_DEMO=1 for local demo seeding only.")
if (os.environ.get("VERCEL") or os.environ.get("RENDER")
        or os.environ.get("ANNAPURNA_ENV", "").lower() == "production"
        or os.environ.get("FLASK_ENV", "").lower() == "production"):
    sys.exit("Refusing to seed demo accounts on a production/public host.")
DEMO_PASSWORD = os.environ.get("ANNAPURNA_DEMO_PASSWORD") or (_secrets.token_urlsafe(12) + "Aa1!")
from werkzeug.security import generate_password_hash

from database import DB_PATH, init_db

if os.path.exists(DB_PATH):
    os.remove(DB_PATH)
init_db()
conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

def user(name, email, pw, role, inst=None, **kw):
    cur = conn.execute(
        "INSERT INTO users (name, email, password_hash, role, status, institution_id, phone, city, capacity_kg, lat, lng, dietary) "
        "VALUES (?,?,?,?, 'active', ?, ?, ?, ?, ?, ?, ?)",
        (name, email, generate_password_hash(pw), role, inst, kw.get("phone", "9876543210"),
         kw.get("city", "Pune"), kw.get("capacity_kg", 0), kw.get("lat"), kw.get("lng"), kw.get("dietary", "")))
    return cur.lastrowid

def inst(name, typ, city="Pune", lat=18.5204, lng=73.8567, cap=200):
    cur = conn.execute("INSERT INTO institutions (name, type, email, city, lat, lng, capacity_kg) VALUES (?,?,?,?,?,?,?)",
                       (name, typ, name.lower().replace(" ", "") + "@example.in", city, lat, lng, cap))
    return cur.lastrowid

i1 = inst("Shree Canteen, Pune", "institution", lat=18.5204, lng=73.8567)
i2 = inst("Seva Food Foundation", "ngo", lat=18.5314, lng=73.8446, cap=150)
i3 = inst("Annapurna Community Kitchen", "kitchen", lat=18.5018, lng=73.8630, cap=300)

admin = user("Super Admin", "admin@annapurna.ai", DEMO_PASSWORD, "super_admin")
kitchen = user("Kavita Kitchen", "kitchen@annapurna.ai", DEMO_PASSWORD, "kitchen_manager", i1, capacity_kg=200)
inst_admin = user("Ravi Admin", "admin-inst@annapurna.ai", DEMO_PASSWORD, "institution_admin", i1)
ngo = user("Seva NGO", "ngo@annapurna.ai", DEMO_PASSWORD, "ngo", i2, capacity_kg=150, lat=18.5314, lng=73.8446, dietary="veg")
vol = user("Asha Volunteer", "volunteer@annapurna.ai", DEMO_PASSWORD, "volunteer", None, lat=18.5204, lng=73.8567)
spon = user("Meera Sponsor", "sponsor@annapurna.ai", DEMO_PASSWORD, "sponsor")

# Approved KYC for the demo institution + NGO (so they are active, not pending)
for uid, org in ((kitchen, "Shree Canteen, Pune"), (ngo, "Seva Food Foundation")):
    conn.execute("INSERT INTO kyc_applications (user_id, role_type, org_name, address, operating_area, representative, status, reviewer_id) VALUES (?,?,?,?,?,?, 'approved', ?)",
                 (uid, "kitchen_manager" if uid == kitchen else "ngo", org, "Pune, Maharashtra", "Pune", "Representative", admin))
conn.execute("INSERT INTO sponsors (user_id, org_name, contact_person, total_contributed) VALUES (?,?,?,5000)", (spon, "Meera Foods Pvt Ltd", "Meera Sponsor"))
sp = conn.execute("SELECT id FROM sponsors WHERE user_id=?", (spon,)).fetchone()["id"]
conn.execute("INSERT INTO contributions (sponsor_id, institution_id, amount, note) VALUES (?,?,5000,'Demo contribution')", (sp, i1))

# One eligible demo donation (safety-screened) + one delivered, so analytics/marketplace are not empty
conn.execute("""INSERT INTO donations (institution_id, created_by, food_name, category, food_type, quantity, unit,
    portions, prep_date, prep_time, storage_method, temperature, packaging, allergens, pickup_location,
    pickup_end, contact_person, status, safety_status)
    VALUES (?,?,'Rice', 'rice', 'veg', 40, 'kg', 100, date('now','localtime'), '12:00', 'Hot holding', 65,
    'Steel containers', 'None', 'Shree Canteen, Pune', datetime('now','localtime','+4 hours'), 'Kavita Kitchen', 'eligible', 'Eligible for Redistribution')""",
    (i1, kitchen))
conn.execute("""INSERT INTO donations (institution_id, created_by, food_name, category, food_type, quantity, unit,
    portions, prep_date, prep_time, storage_method, temperature, packaging, allergens, pickup_location,
    pickup_end, contact_person, status, safety_status)
    VALUES (?,?,'Dal', 'dal', 'veg', 25, 'kg', 60, date('now','localtime','-1 day'), '12:00', 'Hot holding', 65,
    'Steel containers', 'None', 'Shree Canteen, Pune', datetime('now','localtime','-1 day'), 'Kavita Kitchen', 'delivered', 'Eligible for Redistribution')""",
    (i1, kitchen))
conn.execute("INSERT INTO forecasts (user_id, institution_id, food_item, category, meal_type, forecast_date, expected_consumers, day_of_week, weather_temp, historical_consumption, predicted_demand, recommended_qty, surplus, shortage, model_status, actual_consumption) VALUES (?,?,'Rice', 'rice', 'lunch', date('now','localtime'), 200, 4, 28, 90, 92.5, 97.1, 7.1, 0, 'Model prediction (synthetic demo training data)', 88.0)",
             (kitchen, i1))
# ---- v2 demo data (labelled demo in the UI) ----
i4 = inst("Spice Route Restaurant", "restaurant", lat=18.5204, lng=73.8567, cap=120)
i5 = inst("Grand Annapurna Hotel", "hotel", lat=18.5400, lng=73.8600, cap=80)
rest_mgr = user("Rohan Restaurant", "restaurant@annapurna.ai", DEMO_PASSWORD, "restaurant_manager", i4, capacity_kg=120)
hotel_mgr = user("Hema Hotel", "hotel@annapurna.ai", DEMO_PASSWORD, "hotel_manager", i5, capacity_kg=80)
bene = user("Demo Beneficiary", "beneficiary@annapurna.ai", DEMO_PASSWORD, "beneficiary", None)
donor_u = user("Dev Donor", "donor@annapurna.ai", DEMO_PASSWORD, "donor", i4)
for uid, org in ((rest_mgr, "Spice Route Restaurant"), (hotel_mgr, "Grand Annapurna Hotel")):
    conn.execute("INSERT INTO kyc_applications (user_id, role_type, org_name, address, operating_area, representative, status, reviewer_id) VALUES (?,?,?,?,?,?, 'approved', ?)",
                 (uid, "restaurant_manager" if uid == rest_mgr else "hotel_manager", org, "Pune, Maharashtra", "Pune", "Representative", admin))
conn.execute("UPDATE institutions SET org_type='Restaurant', verification_status='verified' WHERE id=?", (i4,))
conn.execute("UPDATE institutions SET org_type='Hotel', verification_status='verified' WHERE id=?", (i5,))
conn.execute("UPDATE institutions SET org_type='NGO', verification_status='verified' WHERE id=?", (i2,))
conn.execute("INSERT INTO branches (org_id, name, city, address) VALUES (?,?,?,?)", (i4, "Spice Route — FC Road", "Pune", "FC Road, Pune"))
conn.execute("INSERT INTO menu_items (institution_id, name, category, price, food_type) VALUES (?,?,?,?,?)", (i4, "Veg Thali", "Main", 120, "veg"))
conn.execute("INSERT INTO menu_items (institution_id, name, category, price, food_type) VALUES (?,?,?,?,?)", (i4, "Paneer Curry", "Main", 180, "veg"))
mi = conn.execute("SELECT id FROM menu_items WHERE institution_id=? AND name='Veg Thali'", (i4,)).fetchone()["id"]
cur = conn.execute("INSERT INTO orders (institution_id, created_by, customer_name, source, total, status) VALUES (?,?,?,?,?, 'placed')",
                   (i4, rest_mgr, "Demo Customer", "dine_in", 240))
conn.execute("INSERT INTO order_items (order_id, menu_item_id, item_name, qty, price) VALUES (?,?,?,?,?)", (cur.lastrowid, mi, "Veg Thali", 2, 120))
conn.execute("INSERT INTO restaurant_tables (institution_id, table_no, seats) VALUES (?,?,?)", (i4, "T1", 4))
conn.execute("INSERT INTO rooms (institution_id, room_no, category, price) VALUES (?,?,?,?)", (i5, "101", "Standard", 2500))
conn.execute("INSERT INTO rooms (institution_id, room_no, category, price) VALUES (?,?,?,?)", (i5, "201", "Deluxe", 4500))
cur = conn.execute("INSERT INTO guests (institution_id, name, phone, email) VALUES (?,?,?,?)", (i5, "Demo Guest", "9876500001", "guest@example.in"))
gid = cur.lastrowid
rid = conn.execute("SELECT id FROM rooms WHERE institution_id=? AND room_no='101'", (i5,)).fetchone()["id"]
conn.execute("INSERT INTO reservations (institution_id, guest_id, room_id, check_in, check_out) VALUES (?,?,?,?,?)",
             (i5, gid, rid, "2026-12-01", "2026-12-03"))
conn.execute("INSERT INTO students (institution_id, name, hostel, room, phone) VALUES (?,?,?,?,?)", (i1, "Demo Student", "Hostel A", "101", "9876500002"))
sid = conn.execute("SELECT MAX(id) FROM students").fetchone()[0]
conn.execute("INSERT INTO meal_bookings (institution_id, student_id, meal_date, meal) VALUES (?,?,?,?)", (i1, sid, "2026-11-28", "lunch"))
cur = conn.execute("INSERT INTO campaigns (institution_id, created_by, name, description, start_date, end_date) VALUES (?,?,?,?,?,?)",
                   (i2, ngo, "Winter Food Drive", "Demo campaign", "2026-11-27", "2026-12-31"))
cid = cur.lastrowid
conn.execute("INSERT INTO distributions (institution_id, campaign_id, location, dist_date, capacity, distributed_qty, status) VALUES (?,?,?,?,?,?, 'scheduled')",
             (i2, cid, "Shivaji Nagar Community Hall, Pune", "2026-11-29", 100, 0))
conn.execute("INSERT INTO assistance_requests (name, phone, family_size, people_count, dietary, location, category, user_id) VALUES (?,?,?,?,?,?,?,?)",
             ("Demo Beneficiary", "9876500003", 4, 4, "veg", "Pune", "low_income", bene))
conn.execute("INSERT INTO inventory_items (institution_id, name, category, unit, low_stock_threshold) VALUES (?,?,?,?,?)", (i4, "Rice", "Grains", "kg", 10))
conn.execute("INSERT INTO inventory_items (institution_id, name, category, unit, low_stock_threshold) VALUES (?,?,?,?,?)", (i4, "Wheat Flour", "Grains", "kg", 10))
ri = conn.execute("SELECT id FROM inventory_items WHERE name='Rice'").fetchone()["id"]
wi = conn.execute("SELECT id FROM inventory_items WHERE name='Wheat Flour'").fetchone()["id"]
conn.execute("INSERT INTO inventory_batches (item_id, institution_id, qty, expiry_date, storage_location, cost) VALUES (?,?,?,?,?,?)",
             (ri, i4, 50, (conn.execute("SELECT date('now','localtime','+3 days')").fetchone()[0]), "Dry store", 2000))
conn.execute("INSERT INTO inventory_batches (item_id, institution_id, qty, expiry_date, storage_location, cost) VALUES (?,?,?,?,?,?)",
             (wi, i4, 2, (conn.execute("SELECT date('now','localtime','+20 days')").fetchone()[0]), "Dry store", 100))
# Kitchen inventory expiring soon, so Rescue Before Expiry has a real demo row
# for the kitchen manager (who can complete the safety checklist).
conn.execute("INSERT INTO inventory_items (institution_id, name, category, unit, low_stock_threshold) VALUES (?,?,?,?,?)", (i1, "Mixed Vegetables", "Vegetables", "kg", 5))
vi = conn.execute("SELECT id FROM inventory_items WHERE name='Mixed Vegetables'").fetchone()["id"]
conn.execute("INSERT INTO inventory_batches (item_id, institution_id, qty, expiry_date, storage_location, cost) VALUES (?,?,?,?,?,?)",
             (vi, i1, 20, (conn.execute("SELECT date('now','localtime','+2 days')").fetchone()[0]), "Cold store", 600))
conn.execute("INSERT INTO suppliers (institution_id, name, contact, phone) VALUES (?,?,?,?)", (i4, "Pune Grains Traders", "Suresh", "9876500004"))
spid = conn.execute("SELECT MAX(id) FROM suppliers").fetchone()[0]
conn.execute("INSERT INTO purchase_orders (institution_id, supplier_id, items, total, status) VALUES (?,?,?,?, 'draft')",
             (i4, spid, "Rice 100 kg", 4000))
conn.execute("INSERT INTO waste_records (institution_id, category, kg, cost, note) VALUES (?,?,?,?,?)", (i4, "prep", 5, 150, "Demo prep waste"))
cur = conn.execute("INSERT INTO invoices (institution_id, customer, amount, status) VALUES (?,?,?, 'unpaid')", (i4, "Demo Customer", 240))
invid = cur.lastrowid
conn.execute("INSERT INTO payments (invoice_id, institution_id, amount, method, verified) VALUES (?,?,?,?,1)", (invid, i4, 240, "upi"))
conn.execute("UPDATE invoices SET status='paid' WHERE id=?", (invid,))
conn.execute("INSERT INTO expenses (institution_id, description, amount, category) VALUES (?,?,?,?)", (i4, "Vegetables purchase", 800, "Procurement"))
conn.execute("INSERT INTO feedback (institution_id, user_id, target_type, rating, text) VALUES (?,?,?,?,?)", (i4, rest_mgr, "restaurant", 5, "Demo feedback: food was fresh."))
conn.execute("INSERT INTO announcements (title, body, audience, created_by) VALUES (?,?,?,?)", ("Welcome to Annapurna AI v2", "Demo announcement: new modules are live.", "all", admin))
# v4 demo rows (labelled demo data): community fridge + planned rescue event
conn.execute("INSERT INTO community_fridges (name, location, lat, lng, capacity_kg, managed_by, institution_id) VALUES (?,?,?,?,?,?,?)",
             ("Demo Community Fridge — FC Road", "FC Road, Pune", 18.5314, 73.8446, 80, admin, i2))
fid = conn.execute("SELECT MAX(id) FROM community_fridges").fetchone()[0]
conn.execute("INSERT INTO fridge_records (fridge_id, user_id, kind, food_name, quantity, unit, expiry_date) VALUES (?,?,?,?,?,?,date('now','localtime','+1 day'))",
             (fid, kitchen, "deposit", "Demo Bread Packets", 5, "kg"))
conn.execute("INSERT INTO fridge_temp_logs (fridge_id, temperature, recorded_by) VALUES (?,?,?)", (fid, 4.2, admin))
conn.execute("INSERT INTO food_rescue_events (name, event_type, event_date, location, estimated_kg, contact_person, created_by) VALUES (?,?,?,?,?,?,?)",
             ("Demo College Fest Surplus", "college", (conn.execute("SELECT datetime('now','localtime','+3 days')").fetchone()[0]), "Future University, Bareilly", 60, "Demo Organizer", admin))
conn.commit()
conn.close()
print("Seeded local demo data. Demo account emails are in README; password is the ANNAPURNA_DEMO_PASSWORD you set (or generated for this local run only):", DEMO_PASSWORD)