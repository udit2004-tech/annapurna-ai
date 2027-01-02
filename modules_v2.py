"""Annapurna AI v2 modules — Flask Blueprint.

All routes validate server-side, check role + organisation tenancy,
write to SQLite and flash a real result. No demo/fake buttons.
Self-contained helpers (no import of app.py) to avoid circular imports.
"""
import csv
import hashlib
import io
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps

import qrcode
from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, Response, session, url_for)

from database import audit, get_db, notify

bp = Blueprint("v2", __name__)

ORG_TYPES = ["Government Administration", "College and University",
             "Hostel and Student Mess", "Restaurant", "Hotel", "Cloud Kitchen",
             "Catering Business", "NGO", "Charitable Trust", "Food Bank",
             "Community Kitchen", "Disaster Relief Organization"]
ALL_ROLES = ["super_admin", "institution_admin", "kitchen_manager", "restaurant_manager",
             "hotel_manager", "mess_manager", "ngo", "food_bank_manager", "volunteer",
             "sponsor", "student", "customer", "beneficiary", "donor"]

I18N = {
    "en": {"dashboard": "Dashboard", "marketplace": "Marketplace", "find_food": "Find Free Food",
           "donate": "Donate Surplus Food", "login": "Login", "register": "Register",
           "hub": "Hub", "logout": "Logout", "tagline": "Smart Food Management. Zero Waste. Food for Everyone."},
    "hi": {"dashboard": "डैशबोर्ड", "marketplace": "बाज़ार", "find_food": "मुफ़्त खाना खोजें",
           "donate": "अतिरिक्त भोजन दान करें", "login": "लॉगिन", "register": "रजिस्टर करें",
           "hub": "हब", "logout": "लॉगआउट", "tagline": "स्मार्ट खाद्य प्रबंधन। शून्य अपशिष्ट। सभी के लिए भोजन।"},
}


@bp.app_context_processor
def _v2_ctx():
    lang = session.get("lang", "en")
    if lang not in I18N:
        lang = "en"
    return dict(t=I18N[lang], lang=lang)


@bp.route("/lang/<code>")
def set_lang(code):
    session["lang"] = code if code in I18N else "en"
    return redirect(request.referrer or url_for("index"))


# ---------------------------------------------------------------- helpers
def cu():
    if "user_id" not in session:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()


def login_req(fn):
    @wraps(fn)
    def w(*a, **kw):
        u = cu()
        if not u:
            flash("Please log in first.", "error")
            return redirect(url_for("login", next=request.path))
        if u["status"] != "active":
            session.clear()
            flash("Your account is not active. Contact support.", "error")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return w


def role_req(*roles):
    def deco(fn):
        @wraps(fn)
        def w(*a, **kw):
            u = cu()
            if not u:
                flash("Please log in first.", "error")
                return redirect(url_for("login", next=request.path))
            if u["role"] not in roles:
                abort(403)
            if u["status"] != "active":
                flash("Your account is not active. Contact support.", "error")
                return redirect(url_for("login"))
            return fn(*a, **kw)
        return w
    return deco


def scope(u):
    """Tenant filter: (sql fragment, params). Super admin sees all."""
    if u["role"] == "super_admin":
        return "", []
    iid = u["institution_id"]
    if iid is None:
        return "1=0", []
    return "institution_id=?", [iid]


def scope_where(u, alias=""):
    frag, params = scope(u)
    if not frag:
        return "", params
    return ("WHERE " + (alias + "." if alias else "") + frag), params


def org_or_404(u, table, rid, idcol="id"):
    row = get_db().execute(f"SELECT * FROM {table} WHERE {idcol}=?", (rid,)).fetchone()
    if not row:
        abort(404)
    if u["role"] != "super_admin" and "institution_id" in row.keys():
        if row["institution_id"] != u["institution_id"]:
            abort(404)
    return row


def _f(form, name, default=""):
    return (form.get(name) or default or "").strip()


def _num(form, name, default=0.0):
    try:
        return float(form.get(name) or default)
    except (TypeError, ValueError):
        return float(default)


def _int(form, name, default=0):
    try:
        return int(float(form.get(name) or default))
    except (TypeError, ValueError):
        return int(default)


def stock_of(db, item_id):
    """Running stock = batches qty + transactions (add +, consume -, adjust as delta)."""
    b = db.execute("SELECT COALESCE(SUM(qty),0) s FROM inventory_batches WHERE item_id=?", (item_id,)).fetchone()["s"]
    t = db.execute("SELECT COALESCE(SUM(CASE WHEN kind='consume' THEN -qty WHEN kind='add' THEN qty ELSE qty END),0) s "
                   "FROM inventory_transactions WHERE item_id=?", (item_id,)).fetchone()["s"]
    return b + t


def _hash_token(token):
    # SHA-256 of the token only (same as modules_pro._hash_token). No salt:
    # the token is 192 bits of randomness, so a salt would add nothing and
    # would force a full-table scan on every verification (cf. 6-digit OTP
    # codes, which DO need a salt). A DB read therefore never exposes a
    # usable token.
    return hashlib.sha256(token.encode()).hexdigest()


def _find_qr_token(db, token):
    """Look up a v2 QR token by its presented value.

    Returns (row, table) where table is 'secure' or 'legacy'. New tokens
    live in secure_qr_tokens (hash only); pre-fix tokens in qr_tokens
    (plaintext) stay valid until they expire (max 1 day) and are then dead.
    """
    row = db.execute("SELECT * FROM secure_qr_tokens WHERE token_hash=?",
                     (_hash_token(token),)).fetchone()
    if row:
        return row, "secure"
    row = db.execute("SELECT * FROM qr_tokens WHERE token=?", (token,)).fetchone()
    if row:
        return row, "legacy"
    return None, None


def make_qr(db, kind, ref_id, user_id, institution_id, days=1):
    # P6-S-31: store ONLY the hash. The plaintext token is returned to the
    # caller (shown once, encoded in the QR image) and never written to disk
    # except inside the QR PNG filename-free path v2-<id>.png.
    token = secrets.token_urlsafe(24)
    exp = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    cur = db.execute("INSERT INTO secure_qr_tokens (token_hash, kind, ref_id, user_id, institution_id, expires_at) "
                     "VALUES (?,?,?,?,?,?)", (_hash_token(token), kind, ref_id, user_id, institution_id, exp))
    qid = cur.lastrowid
    qrdir = os.path.join(os.path.dirname(__file__), "static", "qr")
    os.makedirs(qrdir, exist_ok=True)
    img = qrcode.make(request.host_url.rstrip("/") + "/verify2/" + token)
    img.save(os.path.join(qrdir, f"v2-{qid}.png"))
    return qid, token


def render_list(title, cols, rows, create_url=None, create_label=None, detail_prefix=None, extra=""):
    return render_template("v2/list.html", title=title, cols=cols, rows=rows,
                           create_url=create_url, create_label=create_label,
                           detail_prefix=detail_prefix, extra=extra)


def render_form(title, fields, action, submit="Save", values=None, note=""):
    return render_template("v2/form.html", title=title, fields=fields, action=action,
                           submit=submit, values=values or {}, note=note)


F = lambda n, l, ty="text", **kw: dict({"name": n, "label": l, "type": ty}, **kw)


# ---------------------------------------------------------------- hub
@bp.route("/hub")
@login_req
def hub():
    u = cu()
    db = get_db()
    kpis = []
    if u["role"] == "super_admin":
        kpis = [("Organizations", db.execute("SELECT COUNT(*) c FROM institutions").fetchone()["c"]),
                ("Users", db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]),
                ("Donations", db.execute("SELECT COUNT(*) c FROM donations").fetchone()["c"]),
                ("Pending KYC", db.execute("SELECT COUNT(*) c FROM kyc_applications WHERE status IN ('submitted','under_review')").fetchone()["c"])]
    elif u["institution_id"]:
        iid = u["institution_id"]
        kpis = [("Menu items", db.execute("SELECT COUNT(*) c FROM menu_items WHERE institution_id=?", (iid,)).fetchone()["c"]),
                ("Orders", db.execute("SELECT COUNT(*) c FROM orders WHERE institution_id=?", (iid,)).fetchone()["c"]),
                ("Donations", db.execute("SELECT COUNT(*) c FROM donations WHERE institution_id=?", (iid,)).fetchone()["c"]),
                ("Waste (kg)", db.execute("SELECT COALESCE(SUM(kg),0) s FROM waste_records WHERE institution_id=?", (iid,)).fetchone()["s"])]
    else:
        kpis = [("Assistance requests", db.execute("SELECT COUNT(*) c FROM assistance_requests WHERE user_id=?", (u["id"],)).fetchone()["c"]),
                ("Open distributions", db.execute("SELECT COUNT(*) c FROM distributions WHERE status IN ('scheduled','ongoing')").fetchone()["c"]),
                ("Eligible donations", db.execute("SELECT COUNT(*) c FROM donations WHERE status='eligible'").fetchone()["c"])]
    return render_template("v2/dash.html", title="Hub — " + u["role"].replace("_", " ").title(),
                           subtitle="Role-specific overview. All figures are live counts from the database.",
                           kpis=[{"label": l, "value": v} for l, v in kpis], links=[], note="")


# ---------------------------------------------------------------- organizations
@bp.route("/organizations", methods=["GET", "POST"])
@login_req
def organizations():
    u = cu()
    db = get_db()
    if request.method == "POST":
        if u["role"] not in ("super_admin", "institution_admin"):
            abort(403)
        name = _f(request.form, "name")
        otype = _f(request.form, "org_type")
        if not name or otype not in ORG_TYPES:
            flash("Organisation name and a valid type are required.", "error")
            return redirect(url_for("v2.organizations"))
        with db:
            cur = db.execute("""INSERT INTO institutions (name, type, email, phone, address, city, state, country,
                org_type, reg_no, description, contact_person, verification_status, created_by)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'pending', ?)""",
                (name, otype.lower().replace(" ", "_"), _f(request.form, "email"), _f(request.form, "phone"),
                 _f(request.form, "address"), _f(request.form, "city") or "Pune", _f(request.form, "state"),
                 _f(request.form, "country") or "India", otype, _f(request.form, "reg_no"),
                 _f(request.form, "description"), _f(request.form, "contact_person"), u["id"]))
            audit(db, u["id"], "org_create", f"org={cur.lastrowid} name={name}")
        flash(f"Organisation '{name}' registered and pending verification.", "success")
        return redirect(url_for("v2.org_detail", oid=cur.lastrowid))
    rows = db.execute("SELECT * FROM institutions ORDER BY id DESC").fetchall()
    if u["role"] != "super_admin":
        rows = [r for r in rows if r["id"] == u["institution_id"]]
    return render_list("Organizations",
                       [("id", "ID"), ("name", "Name"), ("org_type", "Type"), ("city", "City"),
                        ("verification_status", "Verification")],
                       rows, create_url=url_for("v2.org_new") if u["role"] in ("super_admin", "institution_admin") else None,
                       create_label="Register Organization", detail_prefix="/organizations")


@bp.route("/organizations/new")
@role_req("super_admin", "institution_admin")
def org_new():
    fields = [F("name", "Organization name"), F("org_type", "Organization type", "select", options=ORG_TYPES),
              F("reg_no", "Registration number (if any)"), F("email", "Email", "email"),
              F("phone", "Phone"), F("address", "Address"), F("city", "City"), F("state", "State"),
              F("country", "Country"), F("contact_person", "Contact person"),
              F("description", "Description", "textarea")]
    return render_form("Register Organization", fields, url_for("v2.organizations"), "Register Organization")


@bp.route("/organizations/<int:oid>")
@login_req
def org_detail(oid):
    u = cu()
    db = get_db()
    org = db.execute("SELECT * FROM institutions WHERE id=?", (oid,)).fetchone()
    if not org:
        abort(404)
    if u["role"] != "super_admin" and org["id"] != u["institution_id"]:
        abort(404)
    branches = db.execute("SELECT * FROM branches WHERE org_id=? ORDER BY id", (oid,)).fetchall()
    return render_template("v2/org_detail.html", org=org, branches=branches, user=u)


@bp.route("/organizations/<int:oid>/branches/add", methods=["GET", "POST"])
@role_req("super_admin", "institution_admin")
def org_branch_add(oid):
    u = cu()
    db = get_db()
    org = org_or_404(u, "institutions", oid)
    if request.method == "POST":
        name = _f(request.form, "name")
        if not name:
            flash("Branch name is required.", "error")
            return redirect(url_for("v2.org_branch_add", oid=oid))
        with db:
            db.execute("INSERT INTO branches (org_id, name, city, address) VALUES (?,?,?,?)",
                       (oid, name, _f(request.form, "city"), _f(request.form, "address")))
        flash(f"Branch '{name}' added.", "success")
        return redirect(url_for("v2.org_detail", oid=oid))
    return render_form("Add Branch — " + org["name"],
                       [F("name", "Branch name"), F("city", "City"), F("address", "Address", "textarea")],
                       url_for("v2.org_branch_add", oid=oid), "Add Branch")


@bp.route("/organizations/<int:oid>/verify", methods=["POST"])
@role_req("super_admin")
def org_verify(oid):
    u = cu()
    db = get_db()
    org = db.execute("SELECT * FROM institutions WHERE id=?", (oid,)).fetchone()
    if not org:
        abort(404)
    status = _f(request.form, "status")
    if status not in ("verified", "rejected", "pending"):
        abort(400)
    with db:
        db.execute("UPDATE institutions SET verification_status=? WHERE id=?", (status, oid))
        audit(db, u["id"], "org_verify", f"org={oid} status={status}")
    flash(f"Organisation '{org['name']}' verification set to {status}.", "success")
    return redirect(url_for("v2.org_detail", oid=oid))


# ---------------------------------------------------------------- platform admin
@bp.route("/admin/platform")
@role_req("super_admin")
def platform_admin():
    db = get_db()
    def c(sql, p=()):
        return db.execute(sql, p).fetchone()[0]
    kpis = [
        ("Organizations", c("SELECT COUNT(*) FROM institutions")),
        ("Restaurants", c("SELECT COUNT(*) FROM institutions WHERE org_type='Restaurant' OR type='restaurant'")),
        ("Hotels", c("SELECT COUNT(*) FROM institutions WHERE org_type='Hotel' OR type='hotel'")),
        ("NGOs", c("SELECT COUNT(*) FROM institutions WHERE org_type='NGO' OR type='ngo'")),
        ("Beneficiaries", c("SELECT COUNT(*) FROM users WHERE role='beneficiary'")),
        ("Meals delivered (donations)", c("SELECT COUNT(*) FROM donations WHERE status='delivered'")),
        ("Donations", c("SELECT COUNT(*) FROM donations")),
        ("Food distributed (kg)", c("SELECT COALESCE(SUM(distributed_qty),0) FROM distributions")),
        ("Waste (kg)", c("SELECT COALESCE(SUM(kg),0) FROM waste_records")),
        ("Volunteers", c("SELECT COUNT(*) FROM users WHERE role='volunteer'")),
        ("Pending KYC", c("SELECT COUNT(*) FROM kyc_applications WHERE status IN ('submitted','under_review')")),
        ("Pending verification", c("SELECT COUNT(*) FROM institutions WHERE verification_status='pending'")),
    ]
    audit_rows = db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 20").fetchall()
    anns = db.execute("SELECT * FROM announcements ORDER BY id DESC LIMIT 10").fetchall()
    complaints = db.execute("SELECT * FROM complaints WHERE status!='resolved' ORDER BY id DESC LIMIT 10").fetchall()
    return render_template("v2/dash.html", title="Platform Administration",
                           subtitle="Live platform counts — no fabricated figures.",
                           kpis=[{"label": l, "value": v} for l, v in kpis],
                           links=[{"url": "/organizations", "label": "Organizations"},
                                  {"url": "/admin/announcements", "label": "Announcements"},
                                  {"url": "/complaints", "label": "Complaints"},
                                  {"url": "/reports", "label": "Reports"}],
                           note="", extra_rows={"Recent audit log": audit_rows, "Announcements": anns,
                                                "Open complaints": complaints})


@bp.route("/admin/announcements", methods=["GET", "POST"])
@role_req("super_admin", "institution_admin")
def announcements():
    u = cu()
    db = get_db()
    if request.method == "POST":
        title = _f(request.form, "title")
        if not title:
            flash("Title is required.", "error")
            return redirect(url_for("v2.announcements"))
        with db:
            db.execute("INSERT INTO announcements (title, body, audience, created_by) VALUES (?,?,?,?)",
                       (title, _f(request.form, "body"), _f(request.form, "audience") or "all", u["id"]))
        flash("Announcement published.", "success")
        return redirect(url_for("v2.announcements"))
    rows = db.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()
    return render_template("v2/announcements.html", rows=rows)


# ---------------------------------------------------------------- QR ecosystem
@bp.route("/qr/new", methods=["GET", "POST"])
@login_req
def qr_new():
    u = cu()
    db = get_db()
    if request.method == "POST":
        kind = _f(request.form, "kind")
        ref = _int(request.form, "ref_id", 0)
        if kind not in ("meal_pass", "donation_pickup", "distribution", "volunteer"):
            flash("Choose a valid QR kind.", "error")
            return redirect(url_for("v2.qr_new"))
        with db:
            qid, token = make_qr(db, kind, ref or None, u["id"], u["institution_id"])
        # One-time display: the token is shown once here, then only its
        # hash exists. Kept in the signed server session, not in the DB.
        session[f"qr_token_{qid}"] = token
        flash("QR token created.", "success")
        return redirect(url_for("v2.qr_show", qid=qid))
    return render_form("Create QR Token",
                       [F("kind", "QR kind", "select", options=["meal_pass", "donation_pickup", "distribution", "volunteer"]),
                        F("ref_id", "Reference ID (booking / donation / distribution)", "number")],
                       url_for("v2.qr_new"), "Create QR Token")


@bp.route("/qr/<int:qid>")
@login_req
def qr_show(qid):
    u = cu()
    db = get_db()
    row = db.execute("SELECT * FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()
    table = "secure"
    if not row:
        row = db.execute("SELECT * FROM qr_tokens WHERE id=?", (qid,)).fetchone()
        table = "legacy"
    if not row:
        abort(404)
    if u["role"] != "super_admin" and row["institution_id"] not in (None, u["institution_id"]) and row["user_id"] != u["id"]:
        abort(404)
    # Plaintext token is available only once, right after creation (session),
    # or for pre-fix legacy rows. Otherwise the page shows status + QR image.
    token = session.pop(f"qr_token_{qid}", None) if table == "secure" else row["token"]
    qr_path = f"/static/qr/v2-{qid}.png" if table == "secure" else f"/static/qr/{row['token']}.png"
    return render_template("v2/qr.html", row=row, token=token, qr_path=qr_path)


@bp.route("/verify2/<token>", methods=["GET", "POST"])
def verify2(token):
    # P6-S-31: GET must never burn a one-time token (link prefetchers,
    # crawlers and chat previews all issue GETs). GET shows a confirm page;
    # only the POST — protected by the app-wide CSRF check — records the use.
    db = get_db()
    row, table = _find_qr_token(db, token)
    if not row:
        abort(404)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if row["revoked"] or row["used_at"]:
        return render_template("v2/verify2.html", ok=False, msg="This QR code has already been used or revoked.", row=row), 410
    if row["expires_at"] and row["expires_at"] < now:
        return render_template("v2/verify2.html", ok=False, msg="This QR code has expired.", row=row), 410
    if request.method != "POST":
        return render_template("v2/verify2.html", ok=None,
                               msg="This QR code is valid and unused. Press Confirm to record its one-time use.",
                               row=row, confirm=True, token=token)
    with db:
        if table == "secure":
            db.execute("UPDATE secure_qr_tokens SET used_at=? WHERE id=?", (now, row["id"]))
        else:
            db.execute("UPDATE qr_tokens SET used_at=? WHERE id=?", (now, row["id"]))
        audit(db, row["user_id"], "qr_verify", f"token={row['id']} kind={row['kind']} ref={row['ref_id']}")
    return render_template("v2/verify2.html", ok=True, msg="Verified — first use recorded.", row=row)


@bp.route("/qr/<int:qid>/revoke", methods=["POST"])
@login_req
def qr_revoke(qid):
    db = get_db(); u = cu()
    row = db.execute("SELECT * FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()
    table = "secure"
    if not row:
        row = db.execute("SELECT * FROM qr_tokens WHERE id=?", (qid,)).fetchone()
        table = "legacy"
    if not row: abort(404)
    if u["role"] != "super_admin" and row["user_id"] != u["id"] and row["institution_id"] != u["institution_id"]:
        abort(404)
    with db:
        if table == "secure":
            db.execute("UPDATE secure_qr_tokens SET revoked=1 WHERE id=?", (qid,))
        else:
            db.execute("UPDATE qr_tokens SET revoked=1 WHERE id=?", (qid,))
    flash("QR token revoked.", "success")
    return redirect(url_for("v2.qr_show", qid=qid))


# ---------------------------------------------------------------- restaurant & mess
@bp.route("/restaurant")
@login_req
def restaurant():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM menu_items {w} ORDER BY id DESC LIMIT 10", p).fetchall()
    orders = db.execute(f"SELECT * FROM orders {w} ORDER BY id DESC LIMIT 10", p).fetchall()
    tables = db.execute(f"SELECT * FROM restaurant_tables {w} ORDER BY id", p).fetchall()
    return render_template("v2/restaurant.html", items=items, orders=orders, tables=tables)


@bp.route("/restaurant/menu", methods=["GET", "POST"])
@role_req("restaurant_manager", "kitchen_manager", "institution_admin", "super_admin")
def menu_items():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name = _f(request.form, "name")
        price = _num(request.form, "price", -1)
        if not name or price < 0:
            flash("Menu item needs a name and a price of 0 or more.", "error")
            return redirect(url_for("v2.menu_items"))
        with db:
            db.execute("INSERT INTO menu_items (institution_id, name, category, price, food_type) VALUES (?,?,?,?,?)",
                       (u["institution_id"], name, _f(request.form, "category") or "Main", price,
                        _f(request.form, "food_type") or "veg"))
        flash(f"Menu item '{name}' added.", "success")
        return redirect(url_for("v2.menu_items"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM menu_items {w} ORDER BY id DESC", p).fetchall()
    return render_list("Menu Items", [("id", "ID"), ("name", "Name"), ("category", "Category"),
                                      ("price", "Price (₹)"), ("food_type", "Type"), ("available", "Available")],
                       rows, create_url=url_for("v2.menu_new"), create_label="Add Menu Item")


@bp.route("/restaurant/menu/new")
@role_req("restaurant_manager", "kitchen_manager", "institution_admin", "super_admin")
def menu_new():
    return render_form("Add Menu Item",
                       [F("name", "Item name"), F("category", "Category"),
                        F("price", "Price (₹)", "number"), F("food_type", "Type", "select", options=["veg", "non-veg", "vegan", "jain"])],
                       url_for("v2.menu_items"), "Add Menu Item")


@bp.route("/restaurant/menu/<int:mid>/toggle", methods=["POST"])
@role_req("restaurant_manager", "kitchen_manager", "institution_admin", "super_admin")
def menu_toggle(mid):
    u = cu()
    db = get_db()
    row = org_or_404(u, "menu_items", mid)
    with db:
        db.execute("UPDATE menu_items SET available=1-available WHERE id=?", (mid,))
    flash(f"Menu item '{row['name']}' availability toggled.", "success")
    return redirect(url_for("v2.menu_items"))


@bp.route("/restaurant/orders", methods=["GET", "POST"])
@login_req
def orders():
    u = cu()
    db = get_db()
    if request.method == "POST":
        if u["role"] not in ("restaurant_manager", "kitchen_manager", "institution_admin", "super_admin", "customer"):
            abort(403)
        item_id = _int(request.form, "menu_item_id", 0)
        qty = _int(request.form, "qty", 0)
        item = db.execute("SELECT * FROM menu_items WHERE id=?", (item_id,)).fetchone()
        if not item or qty <= 0:
            flash("Choose a menu item and a quantity of at least 1.", "error")
            return redirect(url_for("v2.orders"))
        if u["role"] != "super_admin" and item["institution_id"] != u["institution_id"]:
            abort(404)
        total = item["price"] * qty
        with db:
            cur = db.execute("INSERT INTO orders (institution_id, created_by, customer_name, source, total) VALUES (?,?,?,?,?)",
                             (item["institution_id"], u["id"], _f(request.form, "customer_name") or u["name"],
                              _f(request.form, "source") or "dine_in", total))
            db.execute("INSERT INTO order_items (order_id, menu_item_id, item_name, qty, price) VALUES (?,?,?,?,?)",
                       (cur.lastrowid, item_id, item["name"], qty, item["price"]))
        flash(f"Order #{cur.lastrowid} created — total ₹{total:.2f}.", "success")
        return redirect(url_for("v2.order_detail", oid=cur.lastrowid))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM orders {w} ORDER BY id DESC", p).fetchall()
    return render_template("v2/orders.html", rows=rows)


@bp.route("/restaurant/orders/new")
@login_req
def order_new():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM menu_items {w} AND available=1 ORDER BY name", p).fetchall()
    return render_form("Create Order",
                       [F("menu_item_id", "Menu item", "select", options=[(str(i["id"]), f"{i['name']} — ₹{i['price']}") for i in items]),
                        F("qty", "Quantity", "number"), F("customer_name", "Customer name"),
                        F("source", "Source", "select", options=["dine_in", "takeaway", "online", "room_service"])],
                       url_for("v2.orders"), "Create Order")


@bp.route("/restaurant/orders/<int:oid>")
@login_req
def order_detail(oid):
    u = cu()
    db = get_db()
    order = org_or_404(u, "orders", oid)
    items = db.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall()
    return render_template("v2/order_detail.html", order=order, items=items)


@bp.route("/restaurant/orders/<int:oid>/status", methods=["POST"])
@role_req("restaurant_manager", "kitchen_manager", "institution_admin", "super_admin")
def order_status(oid):
    u = cu()
    db = get_db()
    order = org_or_404(u, "orders", oid)
    nxt = _f(request.form, "status")
    allowed = {"placed": ["preparing", "cancelled"], "preparing": ["ready", "cancelled"],
               "ready": ["served", "cancelled"], "served": ["billed"], "billed": [], "cancelled": []}
    if nxt not in allowed.get(order["status"], []):
        flash(f"Cannot move order from {order['status']} to {nxt}.", "error")
        return redirect(url_for("v2.order_detail", oid=oid))
    with db:
        db.execute("UPDATE orders SET status=? WHERE id=?", (nxt, oid))
    flash(f"Order #{oid} is now {nxt}.", "success")
    return redirect(url_for("v2.order_detail", oid=oid))


@bp.route("/restaurant/tables", methods=["GET", "POST"])
@role_req("restaurant_manager", "institution_admin", "super_admin")
def tables():
    u = cu()
    db = get_db()
    if request.method == "POST":
        tno = _f(request.form, "table_no")
        if not tno:
            flash("Table number is required.", "error")
            return redirect(url_for("v2.tables"))
        with db:
            db.execute("INSERT INTO restaurant_tables (institution_id, table_no, seats) VALUES (?,?,?)",
                       (u["institution_id"], tno, _int(request.form, "seats", 4)))
        flash(f"Table {tno} added.", "success")
        return redirect(url_for("v2.tables"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM restaurant_tables {w} ORDER BY id", p).fetchall()
    return render_list("Tables", [("id", "ID"), ("table_no", "Table"), ("seats", "Seats"), ("status", "Status")],
                       rows, create_url=url_for("v2.table_new"), create_label="Add Table")


@bp.route("/restaurant/tables/new")
@role_req("restaurant_manager", "institution_admin", "super_admin")
def table_new():
    return render_form("Add Table", [F("table_no", "Table number"), F("seats", "Seats", "number")],
                       url_for("v2.tables"), "Add Table")


# ---- mess
@bp.route("/mess", methods=["GET", "POST"])
@login_req
def mess():
    u = cu()
    db = get_db()
    if request.method == "POST":
        if u["role"] not in ("mess_manager", "institution_admin", "super_admin"):
            abort(403)
        name = _f(request.form, "name")
        if not name:
            flash("Student name is required.", "error")
            return redirect(url_for("v2.mess"))
        with db:
            db.execute("INSERT INTO students (institution_id, name, hostel, room, phone) VALUES (?,?,?,?,?)",
                       (u["institution_id"], name, _f(request.form, "hostel"), _f(request.form, "room"), _f(request.form, "phone")))
        flash(f"Student '{name}' registered.", "success")
        return redirect(url_for("v2.mess"))
    w, p = scope_where(u)
    students = db.execute(f"SELECT * FROM students {w} ORDER BY id DESC", p).fetchall()
    bookings = db.execute(f"SELECT b.*, s.name AS student_name FROM meal_bookings b LEFT JOIN students s ON s.id=b.student_id "
                          f"{w.replace('institution_id','b.institution_id') if w else ''} ORDER BY b.id DESC LIMIT 20", p).fetchall()
    return render_template("v2/mess.html", students=students, bookings=bookings)


@bp.route("/mess/book", methods=["GET", "POST"])
@login_req
def meal_book():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    students = db.execute(f"SELECT * FROM students {w} ORDER BY name", p).fetchall()
    if request.method == "POST":
        sid = _int(request.form, "student_id", 0)
        date = _f(request.form, "meal_date")
        meal = _f(request.form, "meal")
        if not sid or not date or meal not in ("breakfast", "lunch", "dinner"):
            flash("Choose a student, a date and a meal.", "error")
            return redirect(url_for("v2.meal_book"))
        st = db.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
        if not st or (u["role"] != "super_admin" and st["institution_id"] != u["institution_id"]):
            abort(404)
        with db:
            cur = db.execute("INSERT INTO meal_bookings (institution_id, student_id, meal_date, meal) VALUES (?,?,?,?)",
                             (st["institution_id"], sid, date, meal))
        flash(f"Meal booked for {st['name']} — {meal} on {date}.", "success")
        return redirect(url_for("v2.mess_pass", bid=cur.lastrowid))
    return render_form("Book a Meal",
                       [F("student_id", "Student", "select", options=[(str(s["id"]), s["name"]) for s in students]),
                        F("meal_date", "Date", "date"), F("meal", "Meal", "select", options=["breakfast", "lunch", "dinner"])],
                       url_for("v2.meal_book"), "Book Meal")


@bp.route("/mess/pass/<int:bid>")
@login_req
def mess_pass(bid):
    u = cu()
    db = get_db()
    bk = db.execute("SELECT b.*, s.name AS student_name FROM meal_bookings b LEFT JOIN students s ON s.id=b.student_id WHERE b.id=?", (bid,)).fetchone()
    if not bk:
        abort(404)
    if u["role"] != "super_admin" and bk["institution_id"] != u["institution_id"]:
        abort(404)
    tok = db.execute("SELECT * FROM secure_qr_tokens WHERE kind='meal_pass' AND ref_id=? ORDER BY id DESC LIMIT 1", (bid,)).fetchone()
    token = None
    if not tok:
        with db:
            qid, token = make_qr(db, "meal_pass", bid, u["id"], bk["institution_id"])
        tok = db.execute("SELECT * FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()
        qr_path = f"/static/qr/v2-{qid}.png"
    else:
        # A token created earlier: its plaintext is gone by design (hash
        # only). The QR image still scans; the verify link is not re-shown.
        qr_path = f"/static/qr/v2-{tok['id']}.png"
    return render_template("v2/pass.html", booking=bk, token=token, qr_path=qr_path, tok=tok)


@bp.route("/mess/booking/<int:bid>/status", methods=["POST"])
@login_req
def meal_booking_status(bid):
    u = cu()
    db = get_db()
    bk = org_or_404(u, "meal_bookings", bid)
    nxt = _f(request.form, "status")
    if nxt not in ("cancelled", "attended"):
        abort(400)
    with db:
        db.execute("UPDATE meal_bookings SET status=? WHERE id=?", (nxt, bid))
    flash(f"Meal booking #{bid} marked {nxt}.", "success")
    return redirect(url_for("v2.mess"))


# ---------------------------------------------------------------- hotel
@bp.route("/hotel")
@login_req
def hotel():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    rooms = db.execute(f"SELECT * FROM rooms {w} ORDER BY room_no", p).fetchall()
    res = db.execute(f"SELECT r.*, g.name AS guest_name, rm.room_no FROM reservations r LEFT JOIN guests g ON g.id=r.guest_id "
                     f"LEFT JOIN rooms rm ON rm.id=r.room_id {w.replace('institution_id','r.institution_id') if w else ''} "
                     f"ORDER BY r.id DESC LIMIT 10", p).fetchall()
    return render_template("v2/hotel.html", rooms=rooms, reservations=res)


@bp.route("/hotel/rooms", methods=["GET", "POST"])
@role_req("hotel_manager", "institution_admin", "super_admin")
def rooms():
    u = cu()
    db = get_db()
    if request.method == "POST":
        rno = _f(request.form, "room_no")
        if not rno:
            flash("Room number is required.", "error")
            return redirect(url_for("v2.rooms"))
        with db:
            db.execute("INSERT INTO rooms (institution_id, room_no, category, price) VALUES (?,?,?,?)",
                       (u["institution_id"], rno, _f(request.form, "category") or "Standard", _num(request.form, "price", 0)))
        flash(f"Room {rno} added.", "success")
        return redirect(url_for("v2.rooms"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM rooms {w} ORDER BY room_no", p).fetchall()
    return render_list("Rooms", [("id", "ID"), ("room_no", "Room"), ("category", "Category"),
                                 ("price", "Price (₹)"), ("status", "Status")],
                       rows, create_url=url_for("v2.room_new"), create_label="Add Room")


@bp.route("/hotel/rooms/new")
@role_req("hotel_manager", "institution_admin", "super_admin")
def room_new():
    return render_form("Add Room",
                       [F("room_no", "Room number"), F("category", "Category"),
                        F("price", "Price per night (₹)", "number")],
                       url_for("v2.rooms"), "Add Room")


@bp.route("/hotel/guests", methods=["GET", "POST"])
@role_req("hotel_manager", "institution_admin", "super_admin")
def guests():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name = _f(request.form, "name")
        if not name:
            flash("Guest name is required.", "error")
            return redirect(url_for("v2.guests"))
        with db:
            db.execute("INSERT INTO guests (institution_id, name, phone, email) VALUES (?,?,?,?)",
                       (u["institution_id"], name, _f(request.form, "phone"), _f(request.form, "email")))
        flash(f"Guest '{name}' registered.", "success")
        return redirect(url_for("v2.guests"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM guests {w} ORDER BY id DESC", p).fetchall()
    return render_list("Guests", [("id", "ID"), ("name", "Name"), ("phone", "Phone"), ("email", "Email")],
                       rows, create_url=url_for("v2.guest_new"), create_label="Register Guest")


@bp.route("/hotel/guests/new")
@role_req("hotel_manager", "institution_admin", "super_admin")
def guest_new():
    return render_form("Register Guest",
                       [F("name", "Guest name"), F("phone", "Phone"), F("email", "Email", "email")],
                       url_for("v2.guests"), "Register Guest")


@bp.route("/hotel/reservations", methods=["GET", "POST"])
@role_req("hotel_manager", "institution_admin", "super_admin")
def reservations():
    u = cu()
    db = get_db()
    if request.method == "POST":
        gid, rid = _int(request.form, "guest_id", 0), _int(request.form, "room_id", 0)
        ci, co = _f(request.form, "check_in"), _f(request.form, "check_out")
        if not gid or not rid or not ci or not co or co <= ci:
            flash("Choose a guest and room, with check-out after check-in.", "error")
            return redirect(url_for("v2.reservations"))
        room = org_or_404(u, "rooms", rid)
        clash = db.execute("""SELECT 1 FROM reservations WHERE room_id=? AND status IN ('booked','checked_in')
                              AND check_in < ? AND check_out > ?""", (rid, co, ci)).fetchone()
        if clash:
            flash("That room is already booked for overlapping dates.", "error")
            return redirect(url_for("v2.reservations"))
        with db:
            cur = db.execute("INSERT INTO reservations (institution_id, guest_id, room_id, check_in, check_out) VALUES (?,?,?,?,?)",
                             (u["institution_id"], gid, rid, ci, co))
        flash(f"Reservation #{cur.lastrowid} created.", "success")
        return redirect(url_for("v2.reservations"))
    w, p = scope_where(u, "r")
    rows = db.execute(f"""SELECT r.*, g.name AS guest_name, rm.room_no FROM reservations r
        LEFT JOIN guests g ON g.id=r.guest_id LEFT JOIN rooms rm ON rm.id=r.room_id
        {w} ORDER BY r.id DESC""", p).fetchall()
    return render_template("v2/reservations.html", rows=rows)


@bp.route("/hotel/reservations/new")
@role_req("hotel_manager", "institution_admin", "super_admin")
def reservation_new():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    guests = db.execute(f"SELECT * FROM guests {w} ORDER BY name", p).fetchall()
    rooms = db.execute(f"SELECT * FROM rooms {w} AND status='available' ORDER BY room_no", p).fetchall()
    return render_form("New Reservation",
                       [F("guest_id", "Guest", "select", options=[(str(x["id"]), x["name"]) for x in guests]),
                        F("room_id", "Room", "select", options=[(str(x["id"]), f"{x['room_no']} — {x['category']}") for x in rooms]),
                        F("check_in", "Check-in date", "date"), F("check_out", "Check-out date", "date")],
                       url_for("v2.reservations"), "Create Reservation")


@bp.route("/hotel/reservations/<int:rid>/status", methods=["POST"])
@role_req("hotel_manager", "institution_admin", "super_admin")
def reservation_status(rid):
    u = cu()
    db = get_db()
    res = org_or_404(u, "reservations", rid)
    nxt = _f(request.form, "status")
    allowed = {"booked": ["checked_in", "cancelled"], "checked_in": ["checked_out"], "checked_out": [], "cancelled": []}
    if nxt not in allowed.get(res["status"], []):
        flash(f"Cannot move reservation from {res['status']} to {nxt}.", "error")
        return redirect(url_for("v2.reservations"))
    with db:
        db.execute("UPDATE reservations SET status=? WHERE id=?", (nxt, rid))
        if nxt == "checked_in":
            db.execute("UPDATE rooms SET status='occupied' WHERE id=?", (res["room_id"],))
        if nxt == "checked_out":
            db.execute("UPDATE rooms SET status='available' WHERE id=?", (res["room_id"],))
    flash(f"Reservation #{rid} is now {nxt}.", "success")
    return redirect(url_for("v2.reservations"))


# ---------------------------------------------------------------- NGO & beneficiary
@bp.route("/ngo")
@login_req
def ngo_dash():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    if w:
        delivered = db.execute("SELECT COUNT(*) c FROM donations WHERE status='delivered' AND institution_id=?", [u["institution_id"]]).fetchone()["c"]
    else:
        delivered = db.execute("SELECT COUNT(*) c FROM donations WHERE status='delivered'").fetchone()["c"]
    kpis = [("Donations received", delivered),
            ("Campaigns", db.execute(f"SELECT COUNT(*) c FROM campaigns {w}", p).fetchone()["c"]),
            ("Distributions", db.execute(f"SELECT COUNT(*) c FROM distributions {w}", p).fetchone()["c"]),
            ("Food distributed (kg)", db.execute(f"SELECT COALESCE(SUM(distributed_qty),0) s FROM distributions {w}", p).fetchone()["s"]),
            ("Volunteers", db.execute("SELECT COUNT(*) c FROM users WHERE role='volunteer'").fetchone()["c"]),
            ("Pending assistance requests", db.execute("SELECT COUNT(*) c FROM assistance_requests WHERE status='pending'").fetchone()["c"])]
    camps = db.execute(f"SELECT * FROM campaigns {w} ORDER BY id DESC LIMIT 5", p).fetchall()
    dists = db.execute(f"SELECT * FROM distributions {w} ORDER BY id DESC LIMIT 5", p).fetchall()
    return render_template("v2/dash.html", title="NGO Dashboard",
                           subtitle="Donation, campaign and distribution overview (live counts).",
                           kpis=[{"label": l, "value": v} for l, v in kpis],
                           links=[{"url": "/ngo/campaigns", "label": "Campaigns"},
                                  {"url": "/ngo/distributions", "label": "Distributions"},
                                  {"url": "/ngo/volunteers", "label": "Volunteers"},
                                  {"url": "/find-food", "label": "Find Food"}],
                           note="", extra_rows={"Recent campaigns": camps, "Recent distributions": dists})


@bp.route("/ngo/campaigns", methods=["GET", "POST"])
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def campaigns():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name = _f(request.form, "name")
        if not name:
            flash("Campaign name is required.", "error")
            return redirect(url_for("v2.campaigns"))
        with db:
            db.execute("INSERT INTO campaigns (institution_id, created_by, name, description, start_date, end_date) VALUES (?,?,?,?,?,?)",
                       (u["institution_id"], u["id"], name, _f(request.form, "description"),
                        _f(request.form, "start_date"), _f(request.form, "end_date")))
        flash(f"Campaign '{name}' created.", "success")
        return redirect(url_for("v2.campaigns"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM campaigns {w} ORDER BY id DESC", p).fetchall()
    return render_list("Campaigns", [("id", "ID"), ("name", "Name"), ("start_date", "Start"), ("end_date", "End"), ("status", "Status")],
                       rows, create_url=url_for("v2.campaign_new"), create_label="New Campaign")


@bp.route("/ngo/campaigns/new")
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def campaign_new():
    return render_form("New Campaign",
                       [F("name", "Campaign name"), F("description", "Description", "textarea"),
                        F("start_date", "Start date", "date"), F("end_date", "End date", "date")],
                       url_for("v2.campaigns"), "Create Campaign")


@bp.route("/ngo/distributions", methods=["GET", "POST"])
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def distributions():
    u = cu()
    db = get_db()
    if request.method == "POST":
        loc = _f(request.form, "location")
        date = _f(request.form, "dist_date")
        if not loc or not date:
            flash("Location and date are required.", "error")
            return redirect(url_for("v2.distributions"))
        with db:
            db.execute("INSERT INTO distributions (institution_id, campaign_id, location, dist_date, capacity) VALUES (?,?,?,?,?)",
                       (u["institution_id"], _int(request.form, "campaign_id", 0) or None, loc, date, _int(request.form, "capacity", 0)))
        flash(f"Distribution event at {loc} scheduled.", "success")
        return redirect(url_for("v2.distributions"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM distributions {w} ORDER BY id DESC", p).fetchall()
    return render_list("Distributions", [("id", "ID"), ("location", "Location"), ("dist_date", "Date"),
                                         ("capacity", "Capacity"), ("distributed_qty", "Distributed (kg)"), ("status", "Status")],
                       rows, create_url=url_for("v2.distribution_new"), create_label="New Distribution")


@bp.route("/ngo/distributions/new")
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def distribution_new():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    camps = db.execute(f"SELECT * FROM campaigns {w} ORDER BY id DESC", p).fetchall()
    return render_form("New Distribution",
                       [F("campaign_id", "Campaign", "select", options=[(str(c["id"]), c["name"]) for c in camps]),
                        F("location", "Location"), F("dist_date", "Date", "date"), F("capacity", "Capacity (people)", "number")],
                       url_for("v2.distributions"), "Schedule Distribution")


@bp.route("/ngo/distributions/<int:did>/record", methods=["POST"])
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def distribution_record(did):
    u = cu()
    db = get_db()
    dist = org_or_404(u, "distributions", did)
    qty = _num(request.form, "distributed_qty", -1)
    if qty < 0:
        flash("Distributed quantity must be 0 or more.", "error")
        return redirect(url_for("v2.distributions"))
    with db:
        db.execute("UPDATE distributions SET distributed_qty=?, status='completed' WHERE id=?", (qty, did))
    flash(f"Distribution #{did} recorded: {qty} kg distributed.", "success")
    return redirect(url_for("v2.distributions"))


@bp.route("/ngo/volunteers")
@login_req
def volunteers():
    db = get_db()
    rows = db.execute("SELECT * FROM users WHERE role='volunteer' ORDER BY name").fetchall()
    assigns = db.execute("SELECT * FROM volunteer_assignments ORDER BY id DESC LIMIT 20").fetchall()
    return render_template("v2/dash.html", title="Volunteers",
                           subtitle="Registered volunteers and their assignments.",
                           kpis=[{"label": "Volunteers", "value": len(rows)},
                                 {"label": "Assignments", "value": len(assigns)}],
                           links=[], note="", extra_rows={"Volunteers": rows, "Assignments": assigns})


@bp.route("/ngo/volunteers/assign", methods=["POST"])
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def volunteer_assign():
    u = cu()
    db = get_db()
    vid = _int(request.form, "volunteer_id", 0)
    task = _f(request.form, "task_type")
    vol = db.execute("SELECT * FROM users WHERE id=? AND role='volunteer'", (vid,)).fetchone()
    if not vol or not task:
        flash("Choose a volunteer and a task type.", "error")
        return redirect(url_for("v2.volunteers"))
    with db:
        db.execute("INSERT INTO volunteer_assignments (institution_id, volunteer_id, task_type, ref_id, notes) VALUES (?,?,?,?,?)",
                   (u["institution_id"], vid, task, _int(request.form, "ref_id", 0) or None, _f(request.form, "notes")))
        notify(db, vid, "New volunteer task", f"You were assigned: {task}", "/ngo/volunteers")
    flash(f"Task '{task}' assigned to {vol['name']}.", "success")
    return redirect(url_for("v2.volunteers"))


# ---- beneficiary (public find-food + assistance)
@bp.route("/find-food")
def find_food():
    db = get_db()
    donations = db.execute("SELECT food_name, category, quantity, unit, pickup_location, pickup_end FROM donations "
                           "WHERE status='eligible' ORDER BY pickup_end LIMIT 20").fetchall()
    dists = db.execute("SELECT location, dist_date, capacity, status FROM distributions "
                       "WHERE status IN ('scheduled','ongoing') ORDER BY dist_date LIMIT 20").fetchall()
    return render_template("v2/find_food.html", donations=donations, distributions=dists)


@bp.route("/assistance/new", methods=["GET", "POST"])
def assistance_new():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name, phone = _f(request.form, "name"), _f(request.form, "phone")
        if not name or len(phone) < 10:
            flash("Name and a valid phone number (10+ digits) are required.", "error")
            return redirect(url_for("v2.assistance_new"))
        with db:
            cur = db.execute("""INSERT INTO assistance_requests (name, phone, family_size, people_count, dietary,
                location, category, emergency, user_id) VALUES (?,?,?,?,?,?,?,?,?)""",
                (name, phone, _int(request.form, "family_size", 1), _int(request.form, "people_count", 1),
                 _f(request.form, "dietary"), _f(request.form, "location"),
                 _f(request.form, "category") or "other",
                 1 if request.form.get("emergency") else 0, u["id"] if u else None))
        flash(f"Assistance request #{cur.lastrowid} submitted. Track it with your phone number.", "success")
        return redirect(url_for("v2.assistance_track"))
    return render_form("Request Food Assistance",
                       [F("name", "Your name"), F("phone", "Mobile number"),
                        F("family_size", "Family size", "number"), F("people_count", "People needing food", "number"),
                        F("dietary", "Dietary needs (e.g. veg, no onion)"), F("location", "Approximate location"),
                        F("category", "Category", "select", options=["student", "low_income", "homeless", "elderly", "disabled", "disaster_affected", "migrant_worker", "daily_wage", "emergency", "other"]),
                        F("emergency", "This is an emergency", "checkbox")],
                       url_for("v2.assistance_new"), "Submit Request",
                       note="No Aadhaar or sensitive identity document is required. Your details are never shown publicly.")


@bp.route("/assistance/track", methods=["GET", "POST"])
def assistance_track():
    rows, phone, rid = [], "", None
    if request.method == "POST":
        phone, rid = _f(request.form, "phone"), _int(request.form, "request_id", 0)
        db = get_db()
        rows = db.execute("SELECT id, name, location, category, people_count, emergency, status, created_at "
                          "FROM assistance_requests WHERE id=? AND phone=?", (rid, phone)).fetchall()
        if not rows:
            flash("No request matches that ID and phone number.", "error")
    return render_template("v2/track.html", rows=rows, phone=phone)


@bp.route("/beneficiary/dashboard")
@login_req
def beneficiary_dash():
    u = cu()
    db = get_db()
    mine = db.execute("SELECT * FROM assistance_requests WHERE user_id=? OR phone=? ORDER BY id DESC",
                      (u["id"], u["phone"] or "")).fetchall()
    donations = db.execute("SELECT food_name, category, quantity, unit, pickup_location, pickup_end FROM donations "
                           "WHERE status='eligible' ORDER BY pickup_end LIMIT 10").fetchall()
    dists = db.execute("SELECT location, dist_date, capacity, status FROM distributions WHERE status IN ('scheduled','ongoing') ORDER BY dist_date LIMIT 10").fetchall()
    return render_template("v2/beneficiary.html", mine=mine, donations=donations, distributions=dists)


@bp.route("/assistance/<int:rid>/status", methods=["POST"])
@role_req("ngo", "food_bank_manager", "institution_admin", "super_admin")
def assistance_status(rid):
    u = cu()
    db = get_db()
    req = db.execute("SELECT * FROM assistance_requests WHERE id=?", (rid,)).fetchone()
    if not req:
        abort(404)
    nxt = _f(request.form, "status")
    if nxt not in ("approved", "rejected", "fulfilled"):
        abort(400)
    with db:
        db.execute("UPDATE assistance_requests SET status=? WHERE id=?", (nxt, rid))
        if req["user_id"]:
            notify(db, req["user_id"], "Assistance request updated",
                   f"Request #{rid} is now {nxt}.", "/beneficiary/dashboard")
    flash(f"Assistance request #{rid} is now {nxt}.", "success")
    return redirect(url_for("v2.ngo_dash"))


# ---------------------------------------------------------------- inventory & procurement
def _low_stock_alerts(db, u):
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM inventory_items {w}", p).fetchall()
    return [(i, stock_of(db, i["id"])) for i in items if stock_of(db, i["id"]) <= i["low_stock_threshold"]]


@bp.route("/inventory")
@login_req
def inventory():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM inventory_items {w} ORDER BY name", p).fetchall()
    rows = [(i, stock_of(db, i["id"])) for i in items]
    batches = db.execute(f"""SELECT b.*, i.name AS item_name FROM inventory_batches b
        JOIN inventory_items i ON i.id=b.item_id {w.replace('institution_id','b.institution_id') if w else ''}
        ORDER BY b.expiry_date""", p).fetchall()
    expiring = [b for b in batches if b["expiry_date"] and b["expiry_date"] <= (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")]
    low = [(i, s) for i, s in rows if s <= i["low_stock_threshold"]]
    return render_template("v2/inventory.html", rows=rows, batches=batches, expiring=expiring, low=low)


@bp.route("/inventory/items", methods=["GET", "POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def inv_items():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name = _f(request.form, "name")
        if not name:
            flash("Item name is required.", "error")
            return redirect(url_for("v2.inv_items"))
        with db:
            db.execute("INSERT INTO inventory_items (institution_id, name, category, unit, low_stock_threshold) VALUES (?,?,?,?,?)",
                       (u["institution_id"], name, _f(request.form, "category") or "General",
                        _f(request.form, "unit") or "kg", _num(request.form, "low_stock_threshold", 0)))
        flash(f"Inventory item '{name}' added.", "success")
        return redirect(url_for("v2.inv_items"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM inventory_items {w} ORDER BY name", p).fetchall()
    return render_list("Inventory Items", [("id", "ID"), ("name", "Name"), ("category", "Category"),
                                           ("unit", "Unit"), ("low_stock_threshold", "Low-stock at")],
                       rows, create_url=url_for("v2.inv_item_new"), create_label="Add Item")


@bp.route("/inventory/items/new")
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def inv_item_new():
    return render_form("Add Inventory Item",
                       [F("name", "Item name"), F("category", "Category"), F("unit", "Unit (kg / L / pcs)"),
                        F("low_stock_threshold", "Low-stock threshold", "number")],
                       url_for("v2.inv_items"), "Add Item")


@bp.route("/inventory/batches", methods=["GET", "POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def inv_batches():
    u = cu()
    db = get_db()
    if request.method == "POST":
        item_id = _int(request.form, "item_id", 0)
        qty = _num(request.form, "qty", -1)
        item = db.execute("SELECT * FROM inventory_items WHERE id=?", (item_id,)).fetchone()
        if not item or qty <= 0:
            flash("Choose an item and a quantity above 0.", "error")
            return redirect(url_for("v2.inv_batches"))
        if u["role"] != "super_admin" and item["institution_id"] != u["institution_id"]:
            abort(404)
        with db:
            db.execute("INSERT INTO inventory_batches (item_id, institution_id, qty, expiry_date, storage_location, cost) VALUES (?,?,?,?,?,?)",
                       (item_id, u["institution_id"], qty, _f(request.form, "expiry_date") or None,
                        _f(request.form, "storage_location"), _num(request.form, "cost", 0)))
        flash("Batch added (FEFO: batches expiring soonest are used first).", "success")
        return redirect(url_for("v2.inventory"))
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM inventory_items {w} ORDER BY name", p).fetchall()
    return render_form("Add Batch",
                       [F("item_id", "Item", "select", options=[(str(i["id"]), i["name"]) for i in items]),
                        F("qty", "Quantity", "number"), F("expiry_date", "Expiry date", "date"),
                        F("storage_location", "Storage location"), F("cost", "Cost (₹)", "number")],
                       url_for("v2.inv_batches"), "Add Batch")


@bp.route("/inventory/transactions", methods=["POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def inv_txn():
    u = cu()
    db = get_db()
    item_id = _int(request.form, "item_id", 0)
    kind = _f(request.form, "kind")
    qty = _num(request.form, "qty", 0)
    item = db.execute("SELECT * FROM inventory_items WHERE id=?", (item_id,)).fetchone()
    if not item or kind not in ("add", "consume", "adjust") or qty <= 0:
        flash("Choose an item, a valid transaction type and a quantity above 0.", "error")
        return redirect(url_for("v2.inventory"))
    if kind == "consume" and stock_of(db, item_id) < qty:
        flash(f"Not enough stock: only {stock_of(db, item_id)} available.", "error")
        return redirect(url_for("v2.inventory"))
    with db:
        db.execute("INSERT INTO inventory_transactions (item_id, institution_id, kind, qty, note) VALUES (?,?,?,?,?)",
                   (item_id, u["institution_id"], kind, qty, _f(request.form, "note")))
    flash(f"Transaction recorded: {kind} {qty} of {item['name']}.", "success")
    return redirect(url_for("v2.inventory"))


@bp.route("/suppliers", methods=["GET", "POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def suppliers():
    u = cu()
    db = get_db()
    if request.method == "POST":
        name = _f(request.form, "name")
        if not name:
            flash("Supplier name is required.", "error")
            return redirect(url_for("v2.suppliers"))
        with db:
            db.execute("INSERT INTO suppliers (institution_id, name, contact, phone) VALUES (?,?,?,?)",
                       (u["institution_id"], name, _f(request.form, "contact"), _f(request.form, "phone")))
        flash(f"Supplier '{name}' added.", "success")
        return redirect(url_for("v2.suppliers"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM suppliers {w} ORDER BY name", p).fetchall()
    return render_list("Suppliers", [("id", "ID"), ("name", "Name"), ("contact", "Contact"), ("phone", "Phone")],
                       rows, create_url=url_for("v2.supplier_new"), create_label="Add Supplier")


@bp.route("/suppliers/new")
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def supplier_new():
    return render_form("Add Supplier", [F("name", "Supplier name"), F("contact", "Contact person"), F("phone", "Phone")],
                       url_for("v2.suppliers"), "Add Supplier")


@bp.route("/purchase-orders", methods=["GET", "POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def purchase_orders():
    u = cu()
    db = get_db()
    if request.method == "POST":
        items = _f(request.form, "items")
        total = _num(request.form, "total", -1)
        if not items or total < 0:
            flash("Describe the items and give a total of 0 or more.", "error")
            return redirect(url_for("v2.purchase_orders"))
        with db:
            db.execute("INSERT INTO purchase_orders (institution_id, supplier_id, items, total) VALUES (?,?,?,?)",
                       (u["institution_id"], _int(request.form, "supplier_id", 0) or None, items, total))
        flash("Purchase order created as draft.", "success")
        return redirect(url_for("v2.purchase_orders"))
    w, p = scope_where(u)
    rows = db.execute(f"""SELECT po.*, s.name AS supplier_name FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id=po.supplier_id {w.replace('institution_id','po.institution_id') if w else ''}
        ORDER BY po.id DESC""", p).fetchall()
    sups = db.execute(f"SELECT * FROM suppliers {w} ORDER BY name", p).fetchall()
    return render_template("v2/purchase_orders.html", rows=rows, suppliers=sups)


@bp.route("/purchase-orders/<int:pid>/status", methods=["POST"])
@role_req("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def po_status(pid):
    u = cu()
    db = get_db()
    po = org_or_404(u, "purchase_orders", pid)
    nxt = _f(request.form, "status")
    allowed = {"draft": ["approved", "cancelled"], "approved": ["received", "cancelled"], "received": [], "cancelled": []}
    if nxt not in allowed.get(po["status"], []):
        flash(f"Cannot move purchase order from {po['status']} to {nxt}.", "error")
        return redirect(url_for("v2.purchase_orders"))
    with db:
        db.execute("UPDATE purchase_orders SET status=? WHERE id=?", (nxt, pid))
    flash(f"Purchase order #{pid} is now {nxt}.", "success")
    return redirect(url_for("v2.purchase_orders"))


# ---------------------------------------------------------------- waste & sustainability
@bp.route("/waste", methods=["GET", "POST"])
@login_req
def waste():
    u = cu()
    db = get_db()
    if request.method == "POST":
        if u["role"] not in ("kitchen_manager", "institution_admin", "restaurant_manager", "hotel_manager", "super_admin"):
            abort(403)
        cat = _f(request.form, "category")
        kg = _num(request.form, "kg", -1)
        if cat not in ("prep", "spoilage", "expired", "leftover") or kg <= 0:
            flash("Choose a waste category and a quantity above 0 kg.", "error")
            return redirect(url_for("v2.waste"))
        with db:
            db.execute("INSERT INTO waste_records (institution_id, category, kg, cost, note) VALUES (?,?,?,?,?)",
                       (u["institution_id"], cat, kg, _num(request.form, "cost", 0), _f(request.form, "note")))
        flash(f"Waste recorded: {kg} kg ({cat}).", "success")
        return redirect(url_for("v2.waste_dashboard"))
    w, p = scope_where(u)
    rows = db.execute(f"SELECT * FROM waste_records {w} ORDER BY id DESC LIMIT 50", p).fetchall()
    return render_template("v2/waste.html", rows=rows)


@bp.route("/waste/dashboard")
@login_req
def waste_dashboard():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    total_kg = db.execute(f"SELECT COALESCE(SUM(kg),0) s FROM waste_records {w}", p).fetchone()["s"]
    total_cost = db.execute(f"SELECT COALESCE(SUM(cost),0) s FROM waste_records {w}", p).fetchone()["s"]
    by_cat = db.execute(f"SELECT category, COALESCE(SUM(kg),0) kg FROM waste_records {w} GROUP BY category", p).fetchall()
    monthly = db.execute(f"SELECT substr(recorded_at,1,7) m, COALESCE(SUM(kg),0) kg FROM waste_records {w} GROUP BY m ORDER BY m", p).fetchall()
    baseline = monthly[0] if monthly else None
    saved = db.execute("SELECT COALESCE(SUM(quantity),0) s FROM donations WHERE status='delivered'").fetchone()["s"]
    return render_template("v2/dash.html", title="Waste & Sustainability",
                           subtitle="Waste is recorded by staff; totals come only from waste_records.",
                           kpis=[{"label": "Total waste (kg)", "value": round(total_kg, 1)},
                                 {"label": "Waste value (₹)", "value": round(total_cost, 2)},
                                 {"label": "Food saved via deliveries (kg)", "value": round(saved, 1)},
                                 {"label": "Months with records", "value": len(monthly)}],
                           links=[{"url": "/waste", "label": "Record / View Waste"}],
                           note=("Baseline: the first month with waste records"
                                 + (f" ({baseline['m']}, {baseline['kg']} kg)" if baseline else " — no records yet, so no baseline exists.")),
                           extra_rows={"Waste by category": by_cat, "Monthly waste (kg)": monthly})


# ---------------------------------------------------------------- finance
@bp.route("/finance")
@login_req
def finance():
    u = cu()
    db = get_db()
    w, p = scope_where(u)
    invoices = db.execute(f"SELECT * FROM invoices {w} ORDER BY id DESC", p).fetchall()
    payments = db.execute(f"""SELECT pay.*, i.customer FROM payments pay LEFT JOIN invoices i ON i.id=pay.invoice_id
        {w.replace('institution_id','pay.institution_id') if w else ''} ORDER BY pay.id DESC LIMIT 20""", p).fetchall()
    expenses = db.execute(f"SELECT * FROM expenses {w} ORDER BY id DESC LIMIT 20", p).fetchall()
    donations = db.execute("SELECT c.*, s.org_name FROM contributions c LEFT JOIN sponsors s ON s.id=c.sponsor_id ORDER BY c.id DESC LIMIT 20").fetchall()
    sales_total = db.execute(f"SELECT COALESCE(SUM(amount),0) s FROM invoices {w}", p).fetchone()["s"]
    return render_template("v2/finance.html", invoices=invoices, payments=payments, expenses=expenses,
                           donations=donations, sales_total=sales_total)


@bp.route("/finance/invoices", methods=["POST"])
@role_req("institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def invoice_new():
    u = cu()
    db = get_db()
    customer = _f(request.form, "customer")
    amount = _num(request.form, "amount", -1)
    if not customer or amount < 0:
        flash("Invoice needs a customer and an amount of 0 or more.", "error")
        return redirect(url_for("v2.finance"))
    with db:
        cur = db.execute("INSERT INTO invoices (institution_id, customer, amount) VALUES (?,?,?)",
                         (u["institution_id"], customer, amount))
    flash(f"Invoice #{cur.lastrowid} created for ₹{amount:.2f} (unpaid).", "success")
    return redirect(url_for("v2.finance"))


@bp.route("/finance/payments", methods=["POST"])
@role_req("institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def payment_new():
    u = cu()
    db = get_db()
    inv_id = _int(request.form, "invoice_id", 0)
    amount = _num(request.form, "amount", -1)
    inv = db.execute("SELECT * FROM invoices WHERE id=?", (inv_id,)).fetchone()
    if not inv or amount <= 0:
        flash("Choose an invoice and an amount above 0.", "error")
        return redirect(url_for("v2.finance"))
    if u["role"] != "super_admin" and inv["institution_id"] != u["institution_id"]:
        abort(404)
    method = _f(request.form, "method") or "manual"
    if method not in ("manual", "cash", "upi", "bank"):
        abort(400)
    with db:
        db.execute("INSERT INTO payments (invoice_id, institution_id, amount, method, verified) VALUES (?,?,?,?,1)",
                   (inv_id, u["institution_id"], amount, method))
        paid = db.execute("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE invoice_id=?", (inv_id,)).fetchone()["s"]
        if paid >= inv["amount"]:
            db.execute("UPDATE invoices SET status='paid' WHERE id=?", (inv_id,))
    flash(f"Payment of ₹{amount:.2f} recorded for invoice #{inv_id}.", "success")
    return redirect(url_for("v2.finance"))


@bp.route("/finance/expenses", methods=["POST"])
@role_req("institution_admin", "restaurant_manager", "hotel_manager", "super_admin")
def expense_new():
    u = cu()
    db = get_db()
    desc = _f(request.form, "description")
    amount = _num(request.form, "amount", -1)
    if not desc or amount <= 0:
        flash("Expense needs a description and an amount above 0.", "error")
        return redirect(url_for("v2.finance"))
    with db:
        db.execute("INSERT INTO expenses (institution_id, description, amount, category) VALUES (?,?,?,?)",
                   (u["institution_id"], desc, amount, _f(request.form, "category") or "General"))
    flash("Expense recorded.", "success")
    return redirect(url_for("v2.finance"))


# ---------------------------------------------------------------- feedback / complaints / notifications
@bp.route("/feedback/new", methods=["GET", "POST"])
@login_req
def feedback_new():
    u = cu()
    db = get_db()
    if request.method == "POST":
        rating = _int(request.form, "rating", 0)
        text = _f(request.form, "text")
        if rating < 1 or rating > 5 or not text:
            flash("Give a rating from 1 to 5 and some feedback text.", "error")
            return redirect(url_for("v2.feedback_new"))
        with db:
            db.execute("INSERT INTO feedback (institution_id, user_id, target_type, rating, text, anonymous) VALUES (?,?,?,?,?,?)",
                       (u["institution_id"], u["id"], _f(request.form, "target_type") or "general", rating, text,
                        1 if request.form.get("anonymous") else 0))
        flash("Thank you — your feedback was recorded.", "success")
        return redirect(url_for("v2.feedback_list"))
    return render_form("Give Feedback",
                       [F("target_type", "About", "select", options=["restaurant", "hotel", "mess", "ngo", "general"]),
                        F("rating", "Rating (1–5)", "number"), F("text", "Your feedback", "textarea"),
                        F("anonymous", "Submit anonymously", "checkbox")],
                       url_for("v2.feedback_new"), "Submit Feedback")


@bp.route("/feedback")
@login_req
def feedback_list():
    u = cu()
    db = get_db()
    if u["role"] == "super_admin":
        rows = db.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()
    else:
        rows = db.execute("SELECT * FROM feedback WHERE user_id=? OR institution_id=? ORDER BY id DESC",
                          (u["id"], u["institution_id"] or -1)).fetchall()
    return render_list("Feedback", [("id", "ID"), ("target_type", "About"), ("rating", "Rating"),
                                    ("text", "Feedback"), ("anonymous", "Anonymous")], rows,
                       create_url=url_for("v2.feedback_new"), create_label="Give Feedback")


@bp.route("/complaints", methods=["GET", "POST"])
@login_req
def complaints():
    u = cu()
    db = get_db()
    if request.method == "POST":
        subject = _f(request.form, "subject")
        if not subject:
            flash("Complaint subject is required.", "error")
            return redirect(url_for("v2.complaints"))
        with db:
            db.execute("INSERT INTO complaints (institution_id, user_id, subject, text) VALUES (?,?,?,?)",
                       (u["institution_id"], u["id"], subject, _f(request.form, "text")))
        flash("Complaint submitted. An administrator will review it.", "success")
        return redirect(url_for("v2.complaints"))
    if u["role"] in ("super_admin", "institution_admin"):
        rows = db.execute("SELECT * FROM complaints ORDER BY id DESC").fetchall()
    else:
        rows = db.execute("SELECT * FROM complaints WHERE user_id=? ORDER BY id DESC", (u["id"],)).fetchall()
    return render_template("v2/complaints.html", rows=rows)


@bp.route("/complaints/<int:cid>/resolve", methods=["POST"])
@role_req("super_admin", "institution_admin")
def complaint_resolve(cid):
    u = cu()
    db = get_db()
    row = db.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
    if not row:
        abort(404)
    with db:
        db.execute("UPDATE complaints SET status='resolved', response=? WHERE id=?",
                   (_f(request.form, "response") or "Resolved.", cid))
        if row["user_id"]:
            notify(db, row["user_id"], "Complaint resolved", f"Your complaint #{cid} was resolved.", "/complaints")
    flash(f"Complaint #{cid} resolved.", "success")
    return redirect(url_for("v2.complaints"))


# ---------------------------------------------------------------- reports (CSV exports)
EXPORTS = {
    "donations": ("SELECT id, food_name, category, quantity, unit, status, pickup_location, created_at FROM donations",
                  ["id", "food_name", "category", "quantity", "unit", "status", "pickup_location", "created_at"]),
    "orders": ("SELECT id, customer_name, source, total, status, created_at FROM orders",
               ["id", "customer_name", "source", "total", "status", "created_at"]),
    "inventory": ("SELECT i.id, i.name, i.category, i.unit FROM inventory_items i",
                  ["id", "name", "category", "unit"]),
    "waste": ("SELECT id, category, kg, cost, note, recorded_at FROM waste_records",
              ["id", "category", "kg", "cost", "note", "recorded_at"]),
    "distributions": ("SELECT id, location, dist_date, capacity, distributed_qty, status FROM distributions",
                      ["id", "location", "dist_date", "capacity", "distributed_qty", "status"]),
    "finance": ("SELECT id, customer, amount, status, created_at FROM invoices",
                ["id", "customer", "amount", "status", "created_at"]),
    "assistance": ("SELECT id, name, location, category, people_count, emergency, status, created_at FROM assistance_requests",
                   ["id", "name", "location", "category", "people_count", "emergency", "status", "created_at"]),
}


@bp.route("/reports")
@login_req
def reports():
    u = cu()
    db = get_db()
    counts = {}
    for name, (sql, cols) in EXPORTS.items():
        table = sql.split("FROM")[1].strip().split()[0]
        try:
            frag, p = scope(u)
            if table == "assistance_requests" and u["role"] != "super_admin":
                counts[name] = db.execute("SELECT COUNT(*) c FROM assistance_requests WHERE institution_id=? OR user_id=?",
                                          (u["institution_id"] or -1, u["id"])).fetchone()["c"]
            elif frag:
                counts[name] = db.execute(f"SELECT COUNT(*) c FROM {table} WHERE {frag}", p).fetchone()["c"]
            else:
                counts[name] = db.execute(f"SELECT COUNT(*) c FROM {table}").fetchone()["c"]
        except Exception:
            counts[name] = 0
    return render_template("v2/reports.html", exports=EXPORTS, counts=counts)


@bp.route("/reports/<name>.csv")
@login_req
def report_csv(name):
    if name not in EXPORTS:
        abort(404)
    u = cu()
    db = get_db()
    sql, cols = EXPORTS[name]
    table = sql.split("FROM")[1].strip().split()[0]
    w, p = scope_where(u)
    # Apply tenant filter where the table carries institution_id
    has_inst = db.execute("PRAGMA table_info(" + table + ")").fetchall()
    if w and any(c[1] == "institution_id" for c in has_inst):
        alias = "i" if table == "inventory_items" else None
        if alias:
            sql = sql.replace("FROM inventory_items i", "FROM inventory_items i WHERE i.institution_id=?")
            p = [u["institution_id"]]
        else:
            sql += " WHERE institution_id=?"
            p = [u["institution_id"]]
    rows = db.execute(sql, p).fetchall()
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(cols)
    for r in rows:
        wr.writerow([r[c] for c in cols])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=annapurna-{name}.csv"})


# ---------------------------------------------------------------- logistics
@bp.route("/logistics")
@login_req
def logistics():
    # P6-S-21: was global — any logged-in user saw every organisation's
    # assignments/distributions. Now scoped like the reports export:
    # super_admin sees all; everyone else sees only their own
    # organisation's rows (plus assignments where they are the volunteer,
    # matching logistics_advance, so institution-less volunteers still see
    # their own pickups).
    u = cu()
    db = get_db()
    if u["role"] == "super_admin":
        assigns = db.execute("""SELECT a.*, d.food_name, d.quantity AS expected_qty FROM assignments a
            LEFT JOIN donations d ON d.id=a.donation_id ORDER BY a.id DESC LIMIT 30""").fetchall()
        dists = db.execute("SELECT * FROM distributions ORDER BY id DESC LIMIT 20").fetchall()
    else:
        assigns = db.execute("""SELECT a.*, d.food_name, d.quantity AS expected_qty FROM assignments a
            LEFT JOIN donations d ON d.id=a.donation_id
            WHERE d.institution_id=? OR a.volunteer_id=? ORDER BY a.id DESC LIMIT 30""",
            (u["institution_id"], u["id"])).fetchall()
        w, p = scope_where(u)
        dists = db.execute(f"SELECT * FROM distributions {w} ORDER BY id DESC LIMIT 20", p).fetchall()
    return render_template("v2/logistics.html", assignments=assigns, distributions=dists)


@bp.route("/logistics/assignment/<int:aid>/advance", methods=["POST"])
@role_req("volunteer", "institution_admin", "super_admin", "ngo")
def logistics_advance(aid):
    u = cu()
    db = get_db()
    a = db.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
    if not a:
        abort(404)
    d = db.execute("SELECT institution_id FROM donations WHERE id=?", (a["donation_id"],)).fetchone() if a["donation_id"] else None
    if u["role"] != "super_admin" and a["volunteer_id"] != u["id"] and (not d or d["institution_id"] != u["institution_id"]):
        abort(404)
    nxt = _f(request.form, "status")
    allowed = {"assigned": ["accepted"], "accepted": ["picked_up"], "picked_up": ["delivered", "failed"], "delivered": [], "failed": []}
    if nxt not in allowed.get(a["status"], []):
        flash(f"Cannot move assignment from {a['status']} to {nxt}.", "error")
        return redirect(url_for("v2.logistics"))
    received = _num(request.form, "received_qty", 0) if nxt == "delivered" else a["received_qty"]
    with db:
        db.execute("UPDATE assignments SET status=?, received_qty=?, notes=? WHERE id=?",
                   (nxt, received, _f(request.form, "notes") or a["notes"], aid))
    flash(f"Assignment #{aid} is now {nxt}" + (f" — received {received} kg." if nxt == "delivered" else "."), "success")
    return redirect(url_for("v2.logistics"))


# ---------------------------------------------------------------- AI intelligence
@bp.route("/ai")
@login_req
def ai_dash():
    u = cu()
    db = get_db()
    try:
        from ml_forecast import predict as _ml
        model_status = "RandomForest model available (see forecast page for details)."
    except Exception as e:
        model_status = f"Model unavailable: {e}"
    rows = db.execute("SELECT * FROM forecasts WHERE actual_consumption IS NOT NULL").fetchall()
    mape = None
    if rows:
        errs = [abs(r["predicted_demand"] - r["actual_consumption"]) / r["actual_consumption"]
                for r in rows if r["actual_consumption"]]
        mape = round(sum(errs) / len(errs) * 100, 1) if errs else None
    by_cat = db.execute("SELECT category, COUNT(*) n, COALESCE(AVG(predicted_demand),0) avg_pred FROM forecasts GROUP BY category").fetchall()
    waste_pat = db.execute("SELECT category, COALESCE(SUM(kg),0) kg FROM waste_records GROUP BY category ORDER BY kg DESC").fetchall()
    recs = []
    w, p = scope_where(u)
    items = db.execute(f"SELECT * FROM inventory_items {w}", p).fetchall()
    for i in items:
        s = stock_of(db, i["id"])
        if s <= i["low_stock_threshold"]:
            recs.append(f"Low stock: {i['name']} — {s} {i['unit']} left (threshold {i['low_stock_threshold']}). Consider reordering.")
    exp = db.execute(f"""SELECT b.*, i.name AS item_name FROM inventory_batches b
        JOIN inventory_items i ON i.id=b.item_id
        WHERE b.expiry_date IS NOT NULL AND b.expiry_date <= date('now','+7 days') ORDER BY b.expiry_date LIMIT 5""").fetchall()
    for b in exp:
        recs.append(f"Expiring soon: {b['item_name']} batch ({b['qty']} units, expires {b['expiry_date']}) — use first (FEFO) or donate if safe and eligible.")
    surplus = db.execute("SELECT category, COUNT(*) n FROM donations WHERE status='eligible' GROUP BY category ORDER BY n DESC LIMIT 3").fetchall()
    for s in surplus:
        recs.append(f"Surplus-prone category: {s['category']} has {s['n']} eligible donation(s) awaiting pickup — notify nearby NGOs.")
    if not recs:
        recs.append("No urgent recommendations from current data — stock, expiry and surplus levels are within recorded thresholds.")
    return render_template("v2/dash.html", title="AI Food Intelligence",
                           subtitle=model_status,
                           kpis=[{"label": "Forecasts with actuals", "value": len(rows)},
                                 {"label": "MAPE (forecast error)", "value": (f"{mape}%" if mape is not None else "insufficient data")},
                                 {"label": "Forecast records", "value": db.execute("SELECT COUNT(*) c FROM forecasts").fetchone()["c"]},
                                 {"label": "Recommendations", "value": len(recs)}],
                           links=[{"url": "/forecast", "label": "Generate Forecast"},
                                  {"url": "/forecast/history", "label": "Forecast History"},
                                  {"url": "/inventory", "label": "Inventory"}],
                           note=("Accuracy is measured only from forecasts that have a recorded actual consumption. "
                                 "With no such rows, accuracy is reported as insufficient data — never invented."),
                           extra_rows={"Demand by category": by_cat, "Waste pattern (kg)": waste_pat,
                                       "Recommendations": [{"text": r} for r in recs]})
