"""Database layer for Annapurna AI.

Beginner-friendly design: plain sqlite3, one connection per request
(stored on Flask's ``g``), foreign keys ON, and every write that touches
more than one table wrapped in a transaction (``with conn:``).
No user-supplied institution id is ever trusted: callers must first check
membership / permission and only then pass the verified id in.
"""
import os
import sqlite3
from pathlib import Path

# Vercel's filesystem is read-only except /tmp, so the demo database
# lives there (it resets on cold starts). Locally it stays in the
# project folder. ANNAPURNA_DB overrides either.
if os.environ.get("ANNAPURNA_DB"):
    DB_PATH = Path(os.environ["ANNAPURNA_DB"])
elif os.environ.get("VERCEL"):
    DB_PATH = Path("/tmp/annapurna.db")
else:
    DB_PATH = Path(__file__).parent / "annapurna.db"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS institutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    email TEXT,
    address TEXT,
    city TEXT DEFAULT 'Pune',
    lat REAL DEFAULT 18.5204,
    lng REAL DEFAULT 73.8567,
    capacity_kg REAL DEFAULT 100,
    created_by INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('super_admin','institution_admin','kitchen_manager','ngo','volunteer','sponsor')),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','pending','suspended','rejected')),
    institution_id INTEGER REFERENCES institutions(id),
    phone TEXT,
    address TEXT,
    city TEXT,
    service_area TEXT,
    availability TEXT,
    dietary TEXT,
    capacity_kg REAL DEFAULT 0,
    lat REAL,
    lng REAL,
    profile_pic TEXT,
    failed_logins INTEGER DEFAULT 0,
    locked_until TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS kyc_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    role_type TEXT NOT NULL,
    org_name TEXT NOT NULL,
    org_type TEXT,
    address TEXT,
    operating_area TEXT,
    representative TEXT,
    registration_no TEXT,
    documents TEXT DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK(status IN ('draft','submitted','under_review','info_required','approved','rejected','suspended')),
    reviewer_id INTEGER REFERENCES users(id),
    review_notes TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    institution_id INTEGER REFERENCES institutions(id),
    food_item TEXT NOT NULL,
    category TEXT NOT NULL,
    meal_type TEXT NOT NULL,
    forecast_date TEXT NOT NULL,
    expected_consumers INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,
    weather_temp REAL,
    historical_consumption REAL,
    predicted_demand REAL NOT NULL,
    recommended_qty REAL NOT NULL,
    surplus REAL NOT NULL,
    shortage REAL NOT NULL,
    model_status TEXT NOT NULL,
    actual_consumption REAL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS donations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    institution_id INTEGER REFERENCES institutions(id),
    created_by INTEGER NOT NULL REFERENCES users(id),
    food_name TEXT NOT NULL,
    category TEXT NOT NULL,
    food_type TEXT NOT NULL CHECK(food_type IN ('veg','non-veg','vegan','jain')),
    quantity REAL NOT NULL CHECK(quantity > 0),
    unit TEXT NOT NULL DEFAULT 'kg',
    portions INTEGER,
    prep_date TEXT,  -- nullable (Phase 3): recurring drafts have no prep date until the manager enters it
    prep_time TEXT,
    storage_method TEXT,
    temperature REAL,
    packaging TEXT,
    allergens TEXT,
    pickup_location TEXT NOT NULL,
    lat REAL DEFAULT 18.5204,
    lng REAL DEFAULT 73.8567,
    pickup_start TEXT,
    pickup_end TEXT NOT NULL,
    contact_person TEXT,
    contact_phone TEXT,
    instructions TEXT,
    status TEXT NOT NULL DEFAULT 'pending_safety'
        CHECK(status IN ('draft','pending_safety','eligible','info_needed','on_hold','rejected_unsafe','requested','accepted','picked_up','delivered','expired','cancelled')),
    safety_status TEXT NOT NULL DEFAULT 'Pending Safety Review',
    emergency_event_id INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS safety_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donation_id INTEGER NOT NULL REFERENCES donations(id),
    checked_by INTEGER REFERENCES users(id),
    clean_area INTEGER DEFAULT 0,
    suitable_containers INTEGER DEFAULT 0,
    packaging_ok INTEGER DEFAULT 0,
    storage_info TEXT,
    prep_time TEXT,
    temperature REAL,
    transport_plan TEXT,
    allergen_disclosure TEXT,
    spoilage_observed INTEGER DEFAULT 0,
    confirmed_by TEXT,
    status TEXT NOT NULL,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donation_id INTEGER NOT NULL REFERENCES donations(id),
    ngo_id INTEGER REFERENCES institutions(id),
    requested_by INTEGER NOT NULL REFERENCES users(id),
    quantity REAL NOT NULL CHECK(quantity > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending','accepted','rejected','cancelled','completed')),
    reason TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(donation_id, requested_by, status)
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donation_id INTEGER NOT NULL REFERENCES donations(id),
    request_id INTEGER REFERENCES requests(id),
    volunteer_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'assigned'
        CHECK(status IN ('assigned','accepted','picked_up','delivered','failed')),
    pickup_at TEXT,
    delivery_at TEXT,
    received_qty REAL,
    qr_token TEXT UNIQUE,
    qr_expires TEXT,
    qr_used INTEGER DEFAULT 0,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS emergency_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_by INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    event_date TEXT NOT NULL,
    food_items TEXT NOT NULL,
    quantity REAL NOT NULL,
    pickup_location TEXT NOT NULL,
    contact TEXT,
    urgency TEXT NOT NULL DEFAULT 'high',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    body TEXT,
    link TEXT,
    is_read INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sponsors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    org_name TEXT NOT NULL,
    contact_person TEXT,
    total_contributed REAL DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sponsor_id INTEGER NOT NULL REFERENCES sponsors(id),
    institution_id INTEGER REFERENCES institutions(id),
    amount REAL NOT NULL CHECK(amount > 0),
    note TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT UNIQUE, email TEXT, used INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS branches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, org_id INTEGER NOT NULL REFERENCES institutions(id),
    name TEXT NOT NULL, city TEXT, address TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT, audience TEXT DEFAULT 'all',
    created_by INTEGER REFERENCES users(id), created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    name TEXT NOT NULL, category TEXT DEFAULT 'Main', price REAL NOT NULL CHECK(price>=0),
    food_type TEXT DEFAULT 'veg' CHECK(food_type IN ('veg','non-veg','vegan','jain')),
    available INTEGER DEFAULT 1, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS restaurant_tables (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    table_no TEXT NOT NULL, seats INTEGER DEFAULT 4, status TEXT DEFAULT 'free',
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    created_by INTEGER REFERENCES users(id), customer_name TEXT, source TEXT DEFAULT 'dine_in',
    total REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'placed'
    CHECK(status IN ('placed','preparing','ready','served','billed','cancelled')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
    menu_item_id INTEGER REFERENCES menu_items(id), item_name TEXT, qty INTEGER NOT NULL CHECK(qty>0),
    price REAL NOT NULL);
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    name TEXT NOT NULL, hostel TEXT, room TEXT, phone TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS meal_bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    student_id INTEGER REFERENCES students(id), meal_date TEXT NOT NULL,
    meal TEXT NOT NULL CHECK(meal IN ('breakfast','lunch','dinner')),
    status TEXT NOT NULL DEFAULT 'booked' CHECK(status IN ('booked','cancelled','attended')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    room_no TEXT NOT NULL, category TEXT DEFAULT 'Standard', price REAL DEFAULT 0,
    status TEXT DEFAULT 'available' CHECK(status IN ('available','occupied','maintenance')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    name TEXT NOT NULL, phone TEXT, email TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    guest_id INTEGER REFERENCES guests(id), room_id INTEGER REFERENCES rooms(id),
    check_in TEXT NOT NULL, check_out TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked' CHECK(status IN ('booked','checked_in','checked_out','cancelled')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS campaigns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    created_by INTEGER REFERENCES users(id), name TEXT NOT NULL, description TEXT,
    start_date TEXT, end_date TEXT, status TEXT DEFAULT 'active',
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS distributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    campaign_id INTEGER REFERENCES campaigns(id), location TEXT NOT NULL,
    dist_date TEXT NOT NULL, capacity INTEGER DEFAULT 0, distributed_qty REAL DEFAULT 0,
    status TEXT DEFAULT 'scheduled' CHECK(status IN ('scheduled','ongoing','completed','cancelled')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS volunteer_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    volunteer_id INTEGER REFERENCES users(id), task_type TEXT, ref_id INTEGER,
    status TEXT DEFAULT 'assigned' CHECK(status IN ('assigned','accepted','completed','failed')),
    notes TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS qr_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK(kind IN ('meal_pass','donation_pickup','distribution','volunteer')),
    ref_id INTEGER, user_id INTEGER REFERENCES users(id),
    institution_id INTEGER REFERENCES institutions(id),
    expires_at TEXT, used_at TEXT, revoked INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS inventory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    name TEXT NOT NULL, category TEXT DEFAULT 'General', unit TEXT DEFAULT 'kg',
    low_stock_threshold REAL DEFAULT 0, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS inventory_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER NOT NULL REFERENCES inventory_items(id),
    institution_id INTEGER REFERENCES institutions(id), qty REAL NOT NULL,
    expiry_date TEXT, storage_location TEXT, cost REAL DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS inventory_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER NOT NULL REFERENCES inventory_items(id),
    institution_id INTEGER REFERENCES institutions(id), batch_id INTEGER REFERENCES inventory_batches(id),
    kind TEXT NOT NULL CHECK(kind IN ('add','consume','adjust')), qty REAL NOT NULL, note TEXT,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    name TEXT NOT NULL, contact TEXT, phone TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    supplier_id INTEGER REFERENCES suppliers(id), items TEXT, total REAL DEFAULT 0,
    status TEXT DEFAULT 'draft' CHECK(status IN ('draft','approved','received','cancelled')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS waste_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    category TEXT NOT NULL CHECK(category IN ('prep','spoilage','expired','leftover')),
    kg REAL NOT NULL CHECK(kg>0), cost REAL DEFAULT 0, note TEXT,
    recorded_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    customer TEXT NOT NULL, amount REAL NOT NULL CHECK(amount>=0),
    status TEXT DEFAULT 'unpaid' CHECK(status IN ('paid','unpaid','overdue')),
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, invoice_id INTEGER REFERENCES invoices(id),
    institution_id INTEGER REFERENCES institutions(id), amount REAL NOT NULL CHECK(amount>0),
    method TEXT DEFAULT 'manual' CHECK(method IN ('manual','cash','upi','bank')),
    verified INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    description TEXT NOT NULL, amount REAL NOT NULL CHECK(amount>0),
    category TEXT DEFAULT 'General', created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    user_id INTEGER REFERENCES users(id), target_type TEXT, rating INTEGER CHECK(rating BETWEEN 1 AND 5),
    text TEXT, anonymous INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT, institution_id INTEGER REFERENCES institutions(id),
    user_id INTEGER REFERENCES users(id), subject TEXT NOT NULL, text TEXT,
    status TEXT DEFAULT 'open' CHECK(status IN ('open','in_progress','resolved')),
    response TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS assistance_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT NOT NULL,
    family_size INTEGER DEFAULT 1, people_count INTEGER DEFAULT 1, dietary TEXT,
    location TEXT, category TEXT DEFAULT 'other', emergency INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','fulfilled')),
    user_id INTEGER REFERENCES users(id), institution_id INTEGER REFERENCES institutions(id),
    created_at TEXT DEFAULT (datetime('now')));

-- Professional Edition (v3, additive only — no existing table is altered
-- except by the idempotent _migrate() column adds below).
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS volunteer_positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, volunteer_id INTEGER NOT NULL REFERENCES users(id),
    lat REAL NOT NULL, lng REAL NOT NULL, accuracy_m REAL,
    assignment_id INTEGER REFERENCES assignments(id),
    shared_with_consent INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS otp_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE,
    purpose TEXT NOT NULL CHECK(purpose IN ('pickup','delivery','beneficiary_collection','volunteer_identity')),
    ref_id INTEGER NOT NULL, user_id INTEGER REFERENCES users(id),
    expires_at TEXT NOT NULL, used_at TEXT, attempts INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS secure_qr_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT, token_hash TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL, ref_id INTEGER, user_id INTEGER REFERENCES users(id),
    institution_id INTEGER REFERENCES institutions(id),
    expires_at TEXT, used_at TEXT, revoked INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS delivery_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, assignment_id INTEGER REFERENCES assignments(id),
    donation_id INTEGER REFERENCES donations(id), stage TEXT NOT NULL,
    actor_id INTEGER REFERENCES users(id), details TEXT,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
    role TEXT NOT NULL CHECK(role IN ('user','assistant')), lang TEXT DEFAULT 'en',
    message TEXT NOT NULL, topic TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS recognition_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
    filename TEXT, predicted_category TEXT, confidence REAL,
    alternatives TEXT, user_correction TEXT, model_status TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS notification_preferences (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    in_app INTEGER DEFAULT 1, whatsapp INTEGER DEFAULT 0, push INTEGER DEFAULT 0,
    whatsapp_number TEXT, updated_at TEXT DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS notification_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
    event TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL,
    details TEXT, created_at TEXT DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS idx_vol_pos_vol ON volunteer_positions(volunteer_id, created_at);
CREATE INDEX IF NOT EXISTS idx_otp_hash ON otp_verifications(token_hash);
CREATE INDEX IF NOT EXISTS idx_sqr_hash ON secure_qr_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_deliv_assign ON delivery_events(assignment_id);
"""


def get_db():
    """Open (or reuse) a SQLite connection for this request."""
    from flask import g
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_error=None):
    from flask import g
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()
    conn.close()

def _migrate(conn):
    """v2 migrations: expand users role CHECK, add org columns. Idempotent."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(institutions)")]
    for col, ddl in [("org_type", "TEXT"), ("reg_no", "TEXT"), ("phone", "TEXT"),
                     ("state", "TEXT"), ("country", "TEXT DEFAULT 'India'"),
                     ("description", "TEXT"), ("contact_person", "TEXT"),
                     ("verification_status", "TEXT DEFAULT 'pending'")]:
        if col not in cols:
            conn.execute(f"ALTER TABLE institutions ADD COLUMN {col} {ddl}")
    # v3 (Professional Edition): NGO profile + volunteer-tracking consent columns.
    ucols = [r[1] for r in conn.execute("PRAGMA table_info(users)")]
    for col, ddl in [("transport_available", "INTEGER DEFAULT 0"),
                     ("storage_facilities", "TEXT"),
                     ("operating_hours", "TEXT"),
                     ("tracking_consent", "INTEGER DEFAULT 0"),
                     ("whatsapp_opt_in", "INTEGER DEFAULT 0")]:
        if col not in ucols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    # Rescue Before Expiry: link a donation back to its inventory batch so
    # the same batch cannot be donated twice while a donation is active.
    dcols = [r[1] for r in conn.execute("PRAGMA table_info(donations)")]
    if "source_batch_id" not in dcols:
        conn.execute("ALTER TABLE donations ADD COLUMN source_batch_id INTEGER REFERENCES inventory_batches(id)")
    # v4 (Smart Food Ecosystem): additive tables only, nothing existing changed.
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS community_fridges (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, location TEXT NOT NULL,
        lat REAL, lng REAL, capacity_kg REAL DEFAULT 50, status TEXT DEFAULT 'active'
            CHECK(status IN ('active','maintenance','inactive')),
        managed_by INTEGER REFERENCES users(id), institution_id INTEGER REFERENCES institutions(id),
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS fridge_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT, fridge_id INTEGER NOT NULL REFERENCES community_fridges(id),
        user_id INTEGER REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('deposit','collect')),
        food_name TEXT NOT NULL, quantity REAL NOT NULL CHECK(quantity > 0), unit TEXT DEFAULT 'kg',
        expiry_date TEXT, created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS fridge_temp_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, fridge_id INTEGER NOT NULL REFERENCES community_fridges(id),
        temperature REAL NOT NULL, recorded_by INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS food_rescue_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        event_type TEXT NOT NULL CHECK(event_type IN ('wedding','birthday','corporate','college','conference','community','other')),
        event_date TEXT NOT NULL, location TEXT NOT NULL, estimated_kg REAL DEFAULT 0,
        contact_person TEXT, contact_phone TEXT, ngo_id INTEGER REFERENCES users(id),
        volunteer_id INTEGER REFERENCES users(id), created_by INTEGER REFERENCES users(id),
        status TEXT DEFAULT 'planned' CHECK(status IN ('planned','assigned','completed','cancelled')),
        actual_kg REAL, notes TEXT, created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS emergency_food_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
        name TEXT NOT NULL, phone TEXT NOT NULL, location TEXT NOT NULL,
        people_count INTEGER NOT NULL CHECK(people_count > 0),
        urgency TEXT DEFAULT 'high' CHECK(urgency IN ('critical','high','medium')),
        description TEXT, status TEXT DEFAULT 'open'
            CHECK(status IN ('open','assigned','fulfilled','closed')),
        assigned_ngo_id INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS support_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        category TEXT NOT NULL, subject TEXT NOT NULL, description TEXT NOT NULL,
        priority TEXT DEFAULT 'normal' CHECK(priority IN ('low','normal','high','urgent')),
        status TEXT DEFAULT 'open' CHECK(status IN ('open','in_progress','resolved','closed')),
        admin_response TEXT, responded_by INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS favourites (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        donation_id INTEGER NOT NULL REFERENCES donations(id),
        created_at TEXT DEFAULT (datetime('now')), UNIQUE(user_id, donation_id));
    CREATE TABLE IF NOT EXISTS recurring_donations (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        institution_id INTEGER REFERENCES institutions(id), food_name TEXT NOT NULL,
        category TEXT DEFAULT 'mixed', food_type TEXT DEFAULT 'veg',
        quantity REAL NOT NULL CHECK(quantity > 0), unit TEXT DEFAULT 'kg',
        frequency TEXT DEFAULT 'weekly' CHECK(frequency IN ('daily','weekly','monthly')),
        pickup_location TEXT NOT NULL, packaging TEXT, storage_method TEXT,
        active INTEGER DEFAULT 1, last_generated TEXT,
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS donation_images (
        id INTEGER PRIMARY KEY AUTOINCREMENT, donation_id INTEGER NOT NULL REFERENCES donations(id),
        filename TEXT NOT NULL, uploaded_by INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS donation_temp_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, donation_id INTEGER NOT NULL REFERENCES donations(id),
        temperature REAL NOT NULL, recorded_by INTEGER REFERENCES users(id),
        created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS contribution_intents (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
        amount REAL NOT NULL CHECK(amount > 0), purpose TEXT, ngo_id INTEGER REFERENCES users(id),
        status TEXT DEFAULT 'pending_gateway'
            CHECK(status IN ('pending_gateway','paid','failed','refunded')),
        gateway_ref TEXT, created_at TEXT DEFAULT (datetime('now')));
    CREATE TABLE IF NOT EXISTS user_consents (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
        consent_key TEXT NOT NULL, granted INTEGER DEFAULT 0,
        updated_at TEXT DEFAULT (datetime('now')), UNIQUE(user_id, consent_key));
    CREATE INDEX IF NOT EXISTS idx_fridge_records_fridge ON fridge_records(fridge_id);
    CREATE INDEX IF NOT EXISTS idx_emergency_status ON emergency_food_requests(status);
    CREATE INDEX IF NOT EXISTS idx_tickets_status ON support_tickets(status);
    CREATE INDEX IF NOT EXISTS idx_favourites_user ON favourites(user_id);
    """)
    # v3 defaults: configurable matching weights (prompt §7) + location retention.
    defaults = {"matching_w_distance": "25", "matching_w_food": "25",
                "matching_w_capacity": "20", "matching_w_pickup": "15",
                "matching_w_storage": "15", "location_retention_hours": "24"}
    for k, v in defaults.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?,?)", (k, v))
    # Phase 3 migration: donations.prep_date must be nullable so recurring
    # drafts can exist with no prep date/time until the manager enters real values.
    _dinfo = conn.execute("PRAGMA table_info(donations)").fetchall()
    _prep = [r for r in _dinfo if r[1] == "prep_date"]
    if _prep and _prep[0][3]:
        _cols = ", ".join(r[1] for r in _dinfo)
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("CREATE TABLE donations_new AS SELECT * FROM donations")
        # rebuild with the same columns except prep_date NOT NULL -> nullable:
        _ddl = (conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='donations'").fetchone()[0]
                .replace("prep_date TEXT NOT NULL", "prep_date TEXT"))
        conn.execute("DROP TABLE donations")
        conn.execute(_ddl)
        conn.execute(f"INSERT INTO donations ({_cols}) SELECT {_cols} FROM donations_new")
        conn.execute("DROP TABLE donations_new")
        conn.execute("PRAGMA foreign_keys=ON")
    sql = (conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'")
           .fetchone() or [None])[0] or ""
    if "restaurant_manager" not in sql:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("""CREATE TABLE users_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('super_admin','institution_admin','kitchen_manager',
            'restaurant_manager','hotel_manager','mess_manager','ngo','food_bank_manager',
            'volunteer','sponsor','student','customer','beneficiary','donor')),
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','pending','suspended','rejected')),
            institution_id INTEGER REFERENCES institutions(id), phone TEXT, address TEXT, city TEXT,
            service_area TEXT, availability TEXT, dietary TEXT, capacity_kg REAL DEFAULT 0,
            lat REAL, lng REAL, profile_pic TEXT, failed_logins INTEGER DEFAULT 0,
            locked_until TEXT, transport_available INTEGER DEFAULT 0, storage_facilities TEXT,
            operating_hours TEXT, tracking_consent INTEGER DEFAULT 0, whatsapp_opt_in INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')))""")
        conn.execute("""INSERT INTO users_new (id,name,email,password_hash,role,status,institution_id,
            phone,address,city,service_area,availability,dietary,capacity_kg,lat,lng,profile_pic,
            failed_logins,locked_until,transport_available,storage_facilities,operating_hours,
            tracking_consent,whatsapp_opt_in,created_at)
            SELECT id,name,email,password_hash,role,status,institution_id,phone,address,city,
            service_area,availability,dietary,capacity_kg,lat,lng,profile_pic,failed_logins,
            locked_until,transport_available,storage_facilities,operating_hours,
            tracking_consent,whatsapp_opt_in,created_at FROM users""")
        conn.execute("DROP TABLE users")
        conn.execute("ALTER TABLE users_new RENAME TO users")
        conn.execute("PRAGMA foreign_keys=ON")



def notify(conn, user_id, title, body="", link=""):
    """Insert one in-app notification. Never a fake real-time push."""
    if user_id:
        conn.execute(
            "INSERT INTO notifications (user_id, title, body, link) VALUES (?,?,?,?)",
            (user_id, title, body, link),
        )


def audit(conn, user_id, action, details=""):
    conn.execute(
        "INSERT INTO audit_log (user_id, action, details) VALUES (?,?,?)",
        (user_id, action, details),
    )
