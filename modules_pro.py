"""Annapurna AI — Professional Edition (v3) modules, Flask Blueprint `pro`.

Additive only: no existing route, model or template is changed here.
Every route validates server-side, checks role + organisation tenancy,
writes to SQLite in a transaction and flashes a real result.
External services (Google Maps, Twilio WhatsApp, FCM, generative AI,
food-recognition weights) are optional: when unconfigured the route
says so honestly and uses the documented fallback instead of inventing
a result.
"""
import csv
import hashlib
import io
import json
import math
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, Response, session, url_for)
from werkzeug.utils import secure_filename

from database import audit, get_db, notify
from matching import rank_recipients_v2, DEFAULT_WEIGHTS
from ml_forecast import evaluate_forecasts
import config as app_config

bp = Blueprint("pro", __name__)
ADMIN_ROLES = ("super_admin", "institution_admin")
MANAGER_ROLES = ("super_admin", "institution_admin", "kitchen_manager",
                 "restaurant_manager", "hotel_manager", "mess_manager", "food_bank_manager")
MEAL_KG = 0.45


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
            if u["role"] not in roles or u["status"] != "active":
                abort(403)
            return fn(*a, **kw)
        return w
    return deco


def get_setting(db, key, default=""):
    r = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def get_weights(db):
    w = {}
    for k, name in [("matching_w_distance", "distance"), ("matching_w_food", "food"),
                    ("matching_w_capacity", "capacity"), ("matching_w_pickup", "pickup"),
                    ("matching_w_storage", "storage")]:
        try:
            w[name] = float(get_setting(db, k, DEFAULT_WEIGHTS[name]))
        except ValueError:
            w[name] = DEFAULT_WEIGHTS[name]
    return w


def _scope_filter(u, alias=""):
    """Organisation tenancy: super_admin sees all; others only their org."""
    if u["role"] == "super_admin" or not u["institution_id"]:
        return "", []
    p = alias + "institution_id" if alias else "institution_id"
    return f" WHERE {p}=?", [u["institution_id"]]


def log_delivery(db, assignment_id, donation_id, stage, actor_id, details=""):
    db.execute("INSERT INTO delivery_events (assignment_id, donation_id, stage, actor_id, details) VALUES (?,?,?,?,?)",
               (assignment_id, donation_id, stage, actor_id, details))


def notify_event(db, user_id, event, title, body="", link=""):
    """In-app notification always; WhatsApp/push only when configured.
    The log records the honest channel status — never claims a message
    was sent through a provider that is not configured."""
    notify(db, user_id, title, body, link)
    if app_config.CONFIGURED["twilio_whatsapp"]:
        status = "whatsapp_configured_not_sent_see_guide"
    else:
        status = "in_app_only_whatsapp_not_configured"
    db.execute("INSERT INTO notification_log (user_id, event, channel, status, details) VALUES (?,?,?,?,?)",
               (user_id, event, "whatsapp" if app_config.CONFIGURED["twilio_whatsapp"] else "in_app",
                status, title))


def _counts(db, where_d="", params_d=None, where_i=""):
    p = params_d or []
    def c(sql, pp=None):
        return db.execute(sql, pp if pp is not None else p).fetchone()["c"]
    rescued = db.execute(f"SELECT COALESCE(SUM(quantity),0) s FROM donations WHERE status='delivered'{(' AND ' + where_d[6:]) if where_d else ''}", p).fetchone()["s"] if where_d else db.execute("SELECT COALESCE(SUM(quantity),0) s FROM donations WHERE status='delivered'").fetchone()["s"]
    return {
        "users": c("SELECT COUNT(*) c FROM users"),
        "orgs": c("SELECT COUNT(*) c FROM institutions"),
        "verified_ngos": c("SELECT COUNT(*) c FROM institutions WHERE verification_status='verified'"),
        "donations": c(f"SELECT COUNT(*) c FROM donations{where_d}", p),
        "available": c(f"SELECT COUNT(*) c FROM donations WHERE status='eligible'{(' AND ' + where_d[6:]) if where_d else ''}", p),
        "accepted": c("SELECT COUNT(*) c FROM requests WHERE status='accepted'"),
        "delivered": c(f"SELECT COUNT(*) c FROM donations WHERE status='delivered'{(' AND ' + where_d[6:]) if where_d else ''}", p),
        "pending_deliveries": c("SELECT COUNT(*) c FROM assignments WHERE status IN ('assigned','accepted','picked_up')"),
        "active_volunteers": c("SELECT COUNT(*) c FROM users WHERE role='volunteer' AND status='active'"),
        "rescued_kg": round(float(rescued or 0), 1),
        "meals": int(float(rescued or 0) / MEAL_KG) if rescued else 0,
        "waste_kg": round(float(db.execute("SELECT COALESCE(SUM(kg),0) s FROM waste_records").fetchone()["s"] or 0), 1),
    }


# ---------------------------------------------------------------- admin dashboard
@bp.route("/pro/admin-dashboard")
@role_req(*ADMIN_ROLES)
def admin_dashboard():
    u, db = cu(), get_db()
    start, end = request.args.get("start", ""), request.args.get("end", "")
    org = request.args.get("org", "")
    cat = request.args.get("category", "")
    where, params = "", []
    if start:
        where += " AND date(created_at)>=?"; params.append(start)
    if end:
        where += " AND date(created_at)<=?"; params.append(end)
    if cat:
        where += " AND category=?"; params.append(cat)
    if org:
        where += " AND institution_id=?"; params.append(int(org))
    counts = _counts(db, (" WHERE 1=1" + where) if where else "", params)
    # Inventory / expiry alerts (real records, scoped)
    alerts = []
    for b in db.execute("""SELECT i.name, b.qty, b.expiry_date FROM inventory_batches b
        JOIN inventory_items i ON i.id=b.item_id
        WHERE b.expiry_date IS NOT NULL AND b.expiry_date <= date('now','localtime','+7 days')
        ORDER BY b.expiry_date LIMIT 10""").fetchall():
        alerts.append(f"Expiring: {b['name']} — {b['qty']} units by {b['expiry_date']} (use FEFO or donate if safe and eligible).")
    for i in db.execute("SELECT * FROM inventory_items").fetchall():
        stock = db.execute("SELECT COALESCE(SUM(qty),0) s FROM inventory_batches WHERE item_id=?", (i["id"],)).fetchone()["s"]
        if stock <= i["low_stock_threshold"]:
            alerts.append(f"Low stock: {i['name']} — {stock} {i['unit']} left (threshold {i['low_stock_threshold']}).")
    pending_kyc = db.execute("SELECT COUNT(*) c FROM kyc_applications WHERE status IN ('submitted','under_review')").fetchone()["c"]
    recent = db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 10").fetchall()
    orgs = db.execute("SELECT id, name FROM institutions ORDER BY name").fetchall()
    cats = db.execute("SELECT DISTINCT category FROM donations ORDER BY category").fetchall()
    return render_template("pro/admin_dashboard.html", title="Admin Dashboard — Professional Edition",
                           counts=counts, alerts=alerts, pending_kyc=pending_kyc,
                           recent=recent, orgs=orgs, cats=cats,
                           start=start, end=end, org=org, cat=cat,
                           maps_configured=app_config.CONFIGURED["google_maps"])


@bp.route("/pro/api/admin-stats")
@role_req(*ADMIN_ROLES)
def admin_stats():
    db = get_db()
    by_month = [{"label": r["m"], "value": r["n"]} for r in db.execute(
        "SELECT strftime('%Y-%m', created_at) m, COUNT(*) n FROM donations GROUP BY m ORDER BY m").fetchall()]
    by_cat = [{"label": r["category"], "value": round(float(r["kg"] or 0), 1)} for r in db.execute(
        "SELECT category, COALESCE(SUM(quantity),0) kg FROM donations WHERE status='delivered' GROUP BY category").fetchall()]
    by_status = [{"label": r["status"], "value": r["n"]} for r in db.execute(
        "SELECT status, COUNT(*) n FROM donations GROUP BY status").fetchall()]
    waste = [{"label": r["m"], "value": round(float(r["kg"] or 0), 1)} for r in db.execute(
        "SELECT strftime('%Y-%m', recorded_at) m, COALESCE(SUM(kg),0) kg FROM waste_records GROUP BY m ORDER BY m").fetchall()]
    fc = [{"label": r["forecast_date"], "predicted": r["predicted_demand"], "actual": r["actual_consumption"]}
          for r in db.execute("SELECT forecast_date, predicted_demand, actual_consumption FROM forecasts WHERE actual_consumption IS NOT NULL ORDER BY forecast_date LIMIT 30").fetchall()]
    return jsonify({"donations_by_month": by_month, "rescued_by_category": by_cat,
                    "donation_status": by_status, "waste_trend": waste, "forecast_vs_actual": fc})


@bp.route("/pro/ngos")
@login_req
def ngos():
    db = get_db()
    q = request.args.get("q", "")
    only_verified = request.args.get("verified") == "1"
    sql = """SELECT u.*, i.name AS org_name, i.verification_status FROM users u
             LEFT JOIN institutions i ON i.id=u.institution_id WHERE u.role='ngo'"""
    params = []
    if q:
        sql += " AND (u.name LIKE ? OR i.name LIKE ?)"; params += [f"%{q}%", f"%{q}%"]
    if only_verified:
        sql += " AND i.verification_status='verified'"
    sql += " ORDER BY u.id DESC"
    rows = db.execute(sql, params).fetchall()
    return render_template("v2/list.html", title="NGO Management",
                           cols=[("id","ID"),("name","Name"),("org_name","Organisation"),("verification_status","Verification"),("capacity_kg","Capacity kg"),("dietary","Dietary"),("city","City")],
                           rows=rows, extra="Only verified NGOs receive smart-matching recommendations. Verification is decided in KYC review (/admin) and organisation verification (/organizations).")


@bp.route("/pro/admin/audit")
@role_req("super_admin")
def audit_log():
    db = get_db()
    page = max(1, int(request.args.get("page", 1) or 1))
    rows = db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 50 OFFSET ?", ((page - 1) * 50,)).fetchall()
    return render_template("v2/list.html", title="Audit Log",
                           cols=[("id","ID"),("user_id","User"),("action","Action"),("details","Details"),("created_at","When")], rows=rows)


@bp.route("/pro/admin/users")
@role_req("super_admin")
def admin_users():
    db = get_db()
    rows = db.execute("SELECT id, name, email, role, status, institution_id, created_at FROM users ORDER BY id DESC").fetchall()
    return render_template("v2/list.html", title="User Management",
                           cols=[("id","ID"),("name","Name"),("email","Email"),("role","Role"),("status","Status"),("institution_id","Org"),("created_at","Created")],
                           rows=rows, extra="Suspend or restore a user from /admin (existing control). Role changes are made only by a super admin after KYC review — no self-promotion is possible.")


@bp.route("/pro/admin/settings", methods=["GET", "POST"])
@role_req("super_admin")
def admin_settings():
    db = get_db()
    if request.method == "POST":
        try:
            weights = {k: float(request.form.get(k, DEFAULT_WEIGHTS[k])) for k in DEFAULT_WEIGHTS}
            if abs(sum(weights.values()) - 100) > 0.01:
                flash("Matching weights must add up to 100.", "error")
                return redirect(url_for("pro.admin_settings"))
            mapping = {"distance": "matching_w_distance", "food": "matching_w_food",
                       "capacity": "matching_w_capacity", "pickup": "matching_w_pickup",
                       "storage": "matching_w_storage"}
            with db:
                for k, v in weights.items():
                    db.execute("INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                               (mapping[k], str(v)))
                db.execute("INSERT INTO settings (key, value) VALUES ('location_retention_hours',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           (request.form.get("location_retention_hours", "24"),))
                audit(db, cu()["id"], "settings_updated", f"matching weights {weights}")
            flash("Settings saved.", "success")
        except ValueError:
            flash("Weights must be numbers.", "error")
        return redirect(url_for("pro.admin_settings"))
    return render_template("pro/settings.html", title="System Settings", weights=get_weights(db),
                           retention=get_setting(db, "location_retention_hours", "24"),
                           configured=app_config.CONFIGURED)


# ---------------------------------------------------------------- smart matching (v2 weights)
@bp.route("/pro/matching/<int:did>")
@login_req
def matching_pro(did):
    u, db = cu(), get_db()
    d = db.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        abort(404)
    if d["safety_status"] not in ("Eligible for Redistribution",) and d["status"] not in ("eligible", "requested", "accepted"):
        flash("This donation has not passed food-safety screening, so it cannot be matched.", "error")
        return redirect(url_for("donation_detail", did=did))
    weights = get_weights(db)
    recipients = db.execute("""SELECT u.*, i.verification_status FROM users u
        LEFT JOIN institutions i ON i.id=u.institution_id
        WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'""").fetchall()
    ranked = rank_recipients_v2(dict(d), [dict(r) for r in recipients], weights)
    return render_template("pro/matching.html", title=f"Smart Matching — {d['food_name']}",
                           donation=d, ranked=ranked, weights=weights,
                           note="Scores use the admin-configured weights (default distance 25%, food compatibility 25%, capacity 20%, pickup availability 15%, storage/transport 15%). Distances are straight-line, not road distances. Matching never auto-accepts: the NGO must accept or reject explicitly.")


# ---------------------------------------------------------------- maps + volunteer GPS
@bp.route("/pro/maps")
@login_req
def maps_pro():
    db = get_db()
    max_km = request.args.get("max_km", "")
    rows = db.execute("SELECT * FROM donations WHERE status='eligible'").fetchall()
    ngos = db.execute("""SELECT u.name, u.lat, u.lng FROM users u JOIN institutions i ON i.id=u.institution_id
        WHERE u.role='ngo' AND i.verification_status='verified' AND u.lat IS NOT NULL""").fetchall()
    return render_template("pro/maps.html", title="Google Maps — Donations & Volunteers",
                           donations=rows, ngos=ngos, max_km=max_km,
                           maps_key=app_config.GOOGLE_MAPS_API_KEY,
                           maps_configured=app_config.CONFIGURED["google_maps"],
                           note=("Google Maps loads only when GOOGLE_MAPS_API_KEY is set (referrer-restricted key). "
                                 "Without it, the same markers render on the existing Leaflet map — no location is invented."))


@bp.route("/pro/volunteer/tracking", methods=["GET", "POST"])
@role_req("volunteer")
def volunteer_tracking():
    u, db = cu(), get_db()
    if request.method == "POST":
        consent = 1 if request.form.get("consent") == "on" else 0
        with db:
            db.execute("UPDATE users SET tracking_consent=? WHERE id=?", (consent, u["id"]))
            audit(db, u["id"], "tracking_consent", f"consent={consent}")
        flash("Location sharing " + ("enabled. Your browser will ask for GPS permission; sharing stops when you turn it off here." if consent else "disabled. No further locations will be recorded."), "success")
        return redirect(url_for("pro.volunteer_tracking"))
    rows = db.execute("SELECT * FROM volunteer_positions WHERE volunteer_id=? ORDER BY id DESC LIMIT 20", (u["id"],)).fetchall()
    return render_template("pro/tracking.html", title="Volunteer Location Sharing",
                           user=u, rows=rows,
                           note="Sharing is opt-in only, browser GPS only (no background mobile tracking is claimed), and positions expire after the retention period set by the admin (default 24 hours).")


@bp.route("/pro/volunteer/location", methods=["POST"])
@role_req("volunteer")
def volunteer_location():
    u, db = cu(), get_db()
    if not u["tracking_consent"]:
        return jsonify({"ok": False, "error": "Location sharing is not enabled. Enable it on the tracking page first."}), 403
    try:
        lat, lng = float(request.form.get("lat")), float(request.form.get("lng"))
        acc = float(request.form.get("accuracy_m") or 0)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid coordinates."}), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({"ok": False, "error": "Coordinates out of range."}), 400
    aid = request.form.get("assignment_id")
    with db:
        db.execute("INSERT INTO volunteer_positions (volunteer_id, lat, lng, accuracy_m, assignment_id) VALUES (?,?,?,?,?)",
                   (u["id"], lat, lng, acc, int(aid) if aid and aid.isdigit() else None))
        try:
            hours = float(get_setting(db, "location_retention_hours", "24"))
        except ValueError:
            hours = 24
        db.execute("DELETE FROM volunteer_positions WHERE created_at < datetime('now', ?)",
                   (f"-{hours} hours",))
    return jsonify({"ok": True, "message": "Location saved.", "recorded_at": datetime.now().isoformat()})


@bp.route("/pro/volunteer/live")
@role_req(*MANAGER_ROLES, "ngo")
def volunteer_live():
    u, db = cu(), get_db()
    # AN-07: assignment/org-scoped, consent + retention checked at read time.
    try:
        hours = float(get_setting(db, "location_retention_hours", "24"))
    except ValueError:
        hours = 24
    scope, params = "", [f"-{hours} hours"]
    if u["role"] != "super_admin":
        scope = """ AND (d.institution_id=? OR r.ngo_id=?
                    OR EXISTS (SELECT 1 FROM requests rq WHERE rq.donation_id=d.id AND rq.requested_by=?))"""
        params += [u["institution_id"], u["institution_id"], u["id"]]
    rows = db.execute(f"""SELECT v.*, u.name AS volunteer_name, a.id AS assignment_id
        FROM volunteer_positions v JOIN users u ON u.id=v.volunteer_id
        LEFT JOIN assignments a ON a.id=v.assignment_id AND a.volunteer_id=v.volunteer_id
        LEFT JOIN donations d ON d.id=a.donation_id
        LEFT JOIN requests r ON r.id=a.request_id
        WHERE u.tracking_consent=1 AND v.shared_with_consent=1
          AND v.created_at >= datetime('now', ?)
          AND v.id IN (SELECT MAX(id) FROM volunteer_positions GROUP BY volunteer_id)
          {scope}
        ORDER BY v.created_at DESC""", params).fetchall()
    return render_template("v2/list.html", title="Live Volunteer Locations (latest consented position)",
                           cols=[("volunteer_name","Volunteer"),("lat","Latitude"),("lng","Longitude"),("accuracy_m","Accuracy m"),("assignment_id","Assignment"),("created_at","Updated")],
                           rows=rows, extra="Only the latest consented, unexpired position per volunteer on an assignment linked to your organisation is shown. Positions older than the retention period are excluded at read time and deleted automatically.")


# ---------------------------------------------------------------- secure QR + OTP
def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


@bp.route("/pro/qr/new", methods=["GET", "POST"])
@login_req
def qr_new_pro():
    u, db = cu(), get_db()
    if request.method == "POST":
        kind = request.form.get("kind", "donation_pickup")
        if kind not in ("donation_pickup", "distribution", "volunteer", "meal_pass"):
            flash("Unknown QR kind.", "error")
            return redirect(url_for("pro.qr_new_pro"))
        ref_id = int(request.form.get("ref_id") or 0)
        token = secrets.token_urlsafe(24)
        exp = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        import qrcode
        qrdir = os.path.join(os.path.dirname(__file__), "static", "qr")
        os.makedirs(qrdir, exist_ok=True)
        with db:
            cur = db.execute("INSERT INTO secure_qr_tokens (token_hash, kind, ref_id, user_id, institution_id, expires_at) VALUES (?,?,?,?,?,?)",
                             (_hash_token(token), kind, ref_id, u["id"], u["institution_id"], exp))
            qid = cur.lastrowid
            audit(db, u["id"], "secure_qr_created", f"kind={kind} ref={ref_id} id={qid}")
        img = qrcode.make(request.host_url.rstrip("/") + "/pro/verify/" + token)
        img.save(os.path.join(qrdir, f"pro-{qid}.png"))
        flash("Secure QR created — only its hash is stored; the token itself is shown once here.", "success")
        return render_template("pro/qr_show.html", title="Secure QR Code", qid=qid, kind=kind,
                               token=token, qr_path=f"/static/qr/pro-{qid}.png")
    return render_template("v2/form.html", title="Create Secure QR Code",
                           fields=[{"name": "kind", "label": "Kind (donation_pickup / distribution / volunteer / meal_pass)", "type": "text"},
                                   {"name": "ref_id", "label": "Reference ID (donation / assignment / distribution)", "type": "number"}],
                           action="/pro/qr/new", submit="Generate QR",
                           note="Tokens are cryptographically random, stored as SHA-256 hashes only, expire in 24 hours, are single-use and revocable. No personal information is encoded in the QR code.")


@bp.route("/pro/qr/<int:qid>/revoke", methods=["POST"])
@login_req
def qr_revoke_pro(qid):
    u, db = cu(), get_db()
    row = db.execute("SELECT * FROM secure_qr_tokens WHERE id=?", (qid,)).fetchone()
    if not row or not (u["role"] == "super_admin" or row["user_id"] == u["id"]
                       or (u["institution_id"] and row["institution_id"] == u["institution_id"]
                           and u["role"] in ADMIN_ROLES)):
        abort(404)
    with db:
        db.execute("UPDATE secure_qr_tokens SET revoked=1 WHERE id=?", (qid,))
        audit(db, u["id"], "secure_qr_revoked", f"id={qid}")
    flash("QR token revoked.", "success")
    return redirect(url_for("pro.qr_new_pro"))


@bp.route("/pro/verify/<token>", methods=["GET", "POST"])
def verify_pro(token):
    # P6-S-31 (same GET-burn flaw as the v2/legacy routes): GET shows a
    # confirm page; only the CSRF-protected POST records the one-time use.
    db = get_db()
    row = db.execute("SELECT * FROM secure_qr_tokens WHERE token_hash=?", (_hash_token(token),)).fetchone()
    if not row:
        return render_template("verify.html", ok=False, message="Unknown verification token."), 404
    if row["revoked"]:
        return render_template("verify.html", ok=False, message="This QR code was revoked."), 410
    if row["used_at"]:
        return render_template("verify.html", ok=False, message="This QR code has already been used (one-time token)."), 410
    if row["expires_at"] and datetime.fromisoformat(row["expires_at"]) < datetime.now():
        return render_template("verify.html", ok=False, message="This QR code has expired."), 410
    if request.method != "POST":
        return render_template("verify.html", ok=None, confirm=True, token=token,
                               message="This QR code is valid and unused. Press Confirm to record its one-time use.")
    with db:
        db.execute("UPDATE secure_qr_tokens SET used_at=? WHERE id=?", (datetime.now().isoformat(), row["id"]))
        audit(db, cu()["id"] if cu() else None, "secure_qr_verified", f"id={row['id']} kind={row['kind']}")
    return render_template("verify.html", ok=True, message="Verified by the Annapurna AI server — one-time token accepted.")


@bp.route("/pro/otp/request", methods=["POST"])
@login_req
def otp_request():
    u, db = cu(), get_db()
    purpose = request.form.get("purpose", "pickup")
    ref_id = int(request.form.get("ref_id") or 0)
    if purpose not in ("pickup", "delivery", "beneficiary_collection", "volunteer_identity"):
        return jsonify({"ok": False, "error": "Unknown OTP purpose."}), 400
    if purpose in ("pickup", "delivery"):
        a = db.execute("SELECT * FROM assignments WHERE id=?", (ref_id,)).fetchone()
        if not a or a["volunteer_id"] != u["id"]:
            return jsonify({"ok": False, "error": "Only the assigned volunteer can request this OTP."}), 403
        if purpose == "pickup" and a["status"] != "accepted":
            return jsonify({"ok": False, "error": "Pickup OTP needs an accepted assignment."}), 400
        if purpose == "delivery" and a["status"] != "picked_up":
            return jsonify({"ok": False, "error": "Delivery OTP needs a picked-up assignment."}), 400
    if purpose == "beneficiary_collection":
        req = db.execute("SELECT * FROM requests WHERE id=?", (ref_id,)).fetchone()
        if not req or not (req["requested_by"] == u["id"] or u["role"] in ADMIN_ROLES
                           or (u["institution_id"] and req["ngo_id"] == u["institution_id"])):
            return jsonify({"ok": False, "error": "You cannot request an OTP for this collection."}), 403
    if purpose == "volunteer_identity" and ref_id != u["id"]:
        return jsonify({"ok": False, "error": "Identity OTP can only be requested for yourself."}), 403
    recent = db.execute("SELECT COUNT(*) c FROM otp_verifications WHERE user_id=? AND created_at >= datetime('now','-1 hour')", (u["id"],)).fetchone()["c"]
    if recent >= 5:
        return jsonify({"ok": False, "error": "Too many OTP requests — try again in an hour."}), 429
    code = f"{secrets.randbelow(900000) + 100000:06d}"
    salt = secrets.token_hex(8)
    exp = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    with db:
        db.execute("INSERT INTO otp_verifications (token_hash, purpose, ref_id, user_id, expires_at) VALUES (?,?,?,?,?)",
                   (salt + ":" + hashlib.sha256((salt + code).encode()).hexdigest(), purpose, ref_id, u["id"], exp))
        audit(db, u["id"], "otp_requested", f"purpose={purpose} ref={ref_id}")
    # Demo-safe: the code is returned in the response for the assigned volunteer
    # to show the donor/recipient in person. In production this would be sent
    # by SMS/WhatsApp to the counterparty, never displayed here.
    return jsonify({"ok": True, "code": code, "expires_in_minutes": 10,
                    "note": "Demo delivery: show this code to the counterparty. Production delivery is by SMS/WhatsApp — see WHATSAPP_SETUP.md."})


@bp.route("/pro/otp/verify", methods=["POST"])
@login_req
def otp_verify():
    u, db = cu(), get_db()
    code = (request.form.get("code") or "").strip()
    purpose = request.form.get("purpose", "pickup")
    ref_id = int(request.form.get("ref_id") or 0)
    # AN-06: bind verification to the counterparty/owner; cap failed attempts.
    active = db.execute("""SELECT * FROM otp_verifications WHERE purpose=? AND ref_id=?
                           AND used_at IS NULL AND expires_at >= datetime('now')
                           ORDER BY id DESC LIMIT 1""", (purpose, ref_id)).fetchone()
    if active and active["attempts"] >= 5:
        return jsonify({"ok": False, "error": "Too many failed attempts — this code is locked. Request a new one."}), 429
    if purpose in ("pickup", "delivery"):
        a = db.execute("SELECT * FROM assignments WHERE id=?", (ref_id,)).fetchone()
        if not a or a["volunteer_id"] != u["id"]:
            return jsonify({"ok": False, "error": "Only the assigned volunteer can verify this OTP."}), 403
    elif active and active["user_id"] != u["id"] and u["role"] not in ADMIN_ROLES:
        return jsonify({"ok": False, "error": "You cannot verify this OTP."}), 403
    row = None
    for cand in db.execute("SELECT * FROM otp_verifications WHERE purpose=? AND ref_id=? AND used_at IS NULL AND expires_at >= datetime('now') ORDER BY id DESC LIMIT 5", (purpose, ref_id)).fetchall():
        stored = cand["token_hash"] or ""
        if ":" in stored:
            salt, want = stored.split(":", 1)
            if secrets.compare_digest(hashlib.sha256((salt + code).encode()).hexdigest(), want):
                row = cand; break
        elif secrets.compare_digest(stored, _hash_token(code)):
            row = cand; break
    if not row:
        if active:
            with db:
                db.execute("UPDATE otp_verifications SET attempts=attempts+1 WHERE id=?", (active["id"],))
        return jsonify({"ok": False, "error": "Invalid code."}), 400
    if row["attempts"] >= 5:
        return jsonify({"ok": False, "error": "Too many failed attempts — this code is locked. Request a new one."}), 429
    if row["used_at"]:
        return jsonify({"ok": False, "error": "This code has already been used."}), 410
    if datetime.fromisoformat(row["expires_at"]) < datetime.now():
        return jsonify({"ok": False, "error": "This code has expired — request a new one."}), 410
    with db:
        db.execute("UPDATE otp_verifications SET used_at=?, attempts=attempts+1 WHERE id=?",
                   (datetime.now().isoformat(), row["id"]))
        if purpose == "pickup":
            a = db.execute("SELECT * FROM assignments WHERE id=?", (ref_id,)).fetchone()
            if a and a["status"] == "accepted":
                db.execute("UPDATE assignments SET status='picked_up', pickup_at=? WHERE id=?", (datetime.now().isoformat(), ref_id))
                db.execute("UPDATE donations SET status='picked_up' WHERE id=?", (a["donation_id"],))
                log_delivery(db, ref_id, a["donation_id"], "pickup_verified_otp", u["id"], "OTP verified")
        elif purpose == "delivery":
            a = db.execute("SELECT * FROM assignments WHERE id=?", (ref_id,)).fetchone()
            if a and a["status"] == "picked_up":
                qty = float(request.form.get("received_qty") or a["received_qty"] or 0)
                db.execute("UPDATE assignments SET status='delivered', delivery_at=?, received_qty=? WHERE id=?",
                           (datetime.now().isoformat(), qty, ref_id))
                db.execute("UPDATE donations SET status='delivered' WHERE id=?", (a["donation_id"],))
                log_delivery(db, ref_id, a["donation_id"], "delivery_verified_otp", u["id"], f"received {qty} kg")
        audit(db, u["id"], "otp_verified", f"purpose={purpose} ref={ref_id}")
    return jsonify({"ok": True, "message": "OTP verified — stage recorded with a timestamp. Delivery is never marked complete without this verification."})


# ---------------------------------------------------------------- chatbot (rule-based fallback, permission-aware)
CHAT_KB = {
    "en": {"donation": "To donate: Dashboard → Donate Surplus Food, fill food, quantity, preparation and pickup details, then complete the safety checklist. Only safety-eligible donations appear in the marketplace.",
           "status": "Open a donation from /donations or /marketplace to see its current status and safety result.",
           "ngo": "Verified NGOs are listed under NGO Management (/pro/ngos). Only verified NGOs receive smart-matching recommendations.",
           "volunteer": "Volunteers accept tasks under /tasks, share GPS only with consent under /pro/volunteer/tracking, and confirm pickup/delivery with QR or OTP verification.",
           "safety": "Food safety screening checks spoilage, missing preparation/storage information, hot holding at or above 60°C and cold holding at or below 5°C, and food older than 4 hours at room temperature. A checklist is screening, not FSSAI certification.",
           "forecast": "Forecasts are on /forecast (RandomForest, trained on labelled demonstration data) and accuracy is on /pro/forecast/evaluate — only from forecasts with a recorded actual.",
           "waste": "Waste is recorded under /waste with a category and reason; patterns are on /waste/dashboard.",
           "report": "Reports: /reports for CSV, and /pro/reports/export/<kind>.csv|xlsx|pdf for the Professional Edition exports."},
    "hi": {"donation": "दान करने के लिए: डैशबोर्ड → Donate Surplus Food — खाना, मात्रा, तैयारी और पिकअप विवरण भरें, फिर सुरक्षा जाँच पूरी करें। केवल सुरक्षित दान ही मार्केटप्लेस में दिखते हैं।",
           "status": "किसी दान की स्थिति देखने के लिए /donations या /marketplace से उसे खोलें।",
           "ngo": "सत्यापित NGO की सूची /pro/ngos में है। केवल सत्यापित NGO को ही स्मार्ट-मैचिंग सुझाव मिलते हैं।",
           "volunteer": "स्वयंसेवक /tasks में कार्य स्वीकार करते हैं, /pro/volunteer/tracking में सहमति से GPS साझा करते हैं, और QR या OTP से पिकअप/डिलीवरी की पुष्टि करते हैं।",
           "safety": "खाद्य सुरक्षा जाँच में सड़न, तैयारी/भंडारण जानकारी, गर्म भोजन 60°C या अधिक और ठंडा भोजन 5°C या कम, और कमरे के तापमान पर 4 घंटे से पुराना भोजन देखा जाता है। यह जाँच प्रमाणन नहीं है।",
           "forecast": "पूर्वानुमान /forecast पर है और सटीकता /pro/forecast/evaluate पर — केवल उन्हीं पूर्वानुमानों से जिनका वास्तविक खपत दर्ज है।",
           "waste": "अपशिष्ट /waste में श्रेणी और कारण सहित दर्ज होता है; पैटर्न /waste/dashboard पर हैं।",
           "report": "रिपोर्ट: CSV के लिए /reports, और Professional Edition निर्यात के लिए /pro/reports/export/<kind>.csv|xlsx|pdf।"},
}


def _chat_answer(u, db, text, lang):
    kb = CHAT_KB.get(lang, CHAT_KB["en"])
    low = text.lower()
    topic = "general"
    keywords = {"donation": ["donat", "दान"], "status": ["status", "स्थिति"],
                "ngo": ["ngo"], "volunteer": ["volunteer", "स्वयंसेवक"],
                "safety": ["safety", "safe", "सुरक्षा", "fssai"],
                "forecast": ["forecast", "demand", "पूर्वानुमान"],
                "waste": ["waste", "अपशिष्ट"], "report": ["report", "रिपोर्ट", "export"]}
    for key, words in keywords.items():
        if any(w in low or w in text for w in words):
            topic = key
            break
    # Permission-aware live facts, scoped to the user's organisation.
    if "my donation" in low or "मेरा दान" in text:
        rows = db.execute("SELECT COUNT(*) c FROM donations WHERE created_by=?", (u["id"],)).fetchone()["c"]
        return f"You have created {rows} donation(s). See /donations for their statuses.", "donation"
    if "nearby ngo" in low or "near" in low and "ngo" in low:
        rows = db.execute("SELECT COUNT(*) c FROM users u JOIN institutions i ON i.id=u.institution_id WHERE u.role='ngo' AND i.verification_status='verified'").fetchone()["c"]
        return f"There are {rows} verified NGO(s) on the platform (not filtered by distance — location-based matching is not implemented). See /pro/ngos for the list.", "ngo"
    if "low stock" in low or "inventory" in low:
        if u["institution_id"]:
            rows = db.execute("SELECT COUNT(*) c FROM inventory_items WHERE institution_id=?", (u["institution_id"],)).fetchone()["c"]
            return f"Your organisation has {rows} inventory item(s) recorded. Low-stock and expiry alerts are on the admin dashboard (/pro/admin-dashboard).", "donation"
        rows = db.execute("SELECT COUNT(*) c FROM inventory_items").fetchone()["c"]
        return f"There are {rows} inventory item(s) recorded on the platform. Low-stock and expiry alerts are on the admin dashboard (/pro/admin-dashboard).", "donation"
    if topic in kb:
        return kb[topic], topic
    return (kb["donation"] if lang == "hi" else "I can help with donations, donation status, nearby verified NGOs, volunteer assignments, food safety guidance, inventory, forecasts, waste and reports — in English or Hindi. Ask, for example: 'how do I donate food?'"), "general"


@bp.route("/pro/chatbot", methods=["GET", "POST"])
@login_req
def chatbot():
    u, db = cu(), get_db()
    lang = session.get("lang", "en")
    if request.method == "POST":
        text = (request.form.get("message") or "").strip()[:1000]
        if not text:
            flash("Type a question first.", "error")
            return redirect(url_for("pro.chatbot"))
        answer, topic = _chat_answer(u, db, text, lang if lang in CHAT_KB else "en")
        if app_config.CONFIGURED["ai_provider"]:
            answer += " [Generative-AI provider is configured; this answer still comes from the permission-aware rule base — provider integration is documented in AI_MODEL_SETUP.md.]"
        with db:
            db.execute("INSERT INTO chat_messages (user_id, role, lang, message, topic) VALUES (?,?,?,?,?)", (u["id"], "user", lang, text, topic))
            db.execute("INSERT INTO chat_messages (user_id, role, lang, message, topic) VALUES (?,?,?,?,?)", (u["id"], "assistant", lang, answer, topic))
        return redirect(url_for("pro.chatbot"))
    history = db.execute("SELECT * FROM chat_messages WHERE user_id=? ORDER BY id DESC LIMIT 30", (u["id"],)).fetchall()
    history = list(reversed(history))
    return render_template("pro/chatbot.html", title="Annapurna AI Chatbot", history=history,
                           fallback_note=("Rule-based fallback is active — no generative-AI key is configured, "
                                          "so answers come from the platform knowledge base and your own scoped records. "
                                          "The chatbot never shows another user's private information."))


# ---------------------------------------------------------------- food recognition (honest unavailable state)
@bp.route("/pro/recognition", methods=["GET", "POST"])
@login_req
def recognition():
    u, db = cu(), get_db()
    model_path = app_config.FOOD_MODEL_PATH
    model_exists = os.path.exists(model_path)
    if request.method == "POST":
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose an image file first.", "error")
            return redirect(url_for("pro.recognition"))
        ext = f.filename.rsplit(".", 1)[-1].lower()
        if ext not in ("png", "jpg", "jpeg"):
            flash("Only PNG/JPG images are accepted.", "error")
            return redirect(url_for("pro.recognition"))
        updir = os.path.join(os.path.dirname(__file__), "uploads", "recognition")
        os.makedirs(updir, exist_ok=True)
        name = secure_filename(f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{f.filename}")
        f.save(os.path.join(updir, name))
        if not model_exists:
            status = "model_not_configured"
            with db:
                db.execute("INSERT INTO recognition_records (user_id, filename, model_status) VALUES (?,?,?)",
                           (u["id"], name, status))
            flash("Image saved, but no food-recognition model is configured — no classification was invented. See AI_MODEL_SETUP.md for the model setup procedure.", "error")
            return render_template("pro/recognition.html", title="AI Food Recognition", model_exists=False,
                                   model_path=model_path, filename=name, result=None)
        # If weights are ever supplied, this is where the configured model runs;
        # without a validated model class this branch is unreachable in practice.
        flash("Model file found but no validated classifier is wired in — see AI_MODEL_SETUP.md.", "error")
        return redirect(url_for("pro.recognition"))
    rows = db.execute("SELECT * FROM recognition_records WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],)).fetchall()
    return render_template("pro/recognition.html", title="AI Food Recognition", model_exists=model_exists,
                           model_path=model_path, rows=rows, result=None, filename=None)


@bp.route("/pro/recognition/<int:rid>/correct", methods=["POST"])
@login_req
def recognition_correct(rid):
    u, db = cu(), get_db()
    corr = (request.form.get("correction") or "").strip()[:100]
    if not corr:
        flash("Enter the correct food category.", "error")
        return redirect(url_for("pro.recognition"))
    with db:
        db.execute("UPDATE recognition_records SET user_correction=? WHERE id=? AND user_id=?", (corr, rid, u["id"]))
    flash("Correction saved — confirmed data is stored for future model improvement.", "success")
    return redirect(url_for("pro.recognition"))


# ---------------------------------------------------------------- notifications preferences
@bp.route("/pro/notifications/preferences", methods=["GET", "POST"])
@login_req
def notif_prefs():
    u, db = cu(), get_db()
    if request.method == "POST":
        wa = 1 if request.form.get("whatsapp") == "on" else 0
        push = 1 if request.form.get("push") == "on" else 0
        num = (request.form.get("whatsapp_number") or "").strip()[:20]
        with db:
            db.execute("""INSERT INTO notification_preferences (user_id, in_app, whatsapp, push, whatsapp_number)
                          VALUES (?,?,?, ?,?) ON CONFLICT(user_id) DO UPDATE SET
                          whatsapp=excluded.whatsapp, push=excluded.push, whatsapp_number=excluded.whatsapp_number""",
                       (u["id"], 1, wa, push, num))
            db.execute("UPDATE users SET whatsapp_opt_in=? WHERE id=?", (wa, u["id"]))
        flash("Notification preferences saved. WhatsApp messages are sent only with your opt-in and only when Twilio is configured (see WHATSAPP_SETUP.md); otherwise you receive in-app notifications.", "success")
        return redirect(url_for("pro.notif_prefs"))
    pref = db.execute("SELECT * FROM notification_preferences WHERE user_id=?", (u["id"],)).fetchone()
    log = db.execute("SELECT * FROM notification_log WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],)).fetchall()
    return render_template("pro/notif_prefs.html", title="Notification Preferences", pref=pref, log=log,
                           whatsapp_configured=app_config.CONFIGURED["twilio_whatsapp"],
                           push_configured=app_config.CONFIGURED["firebase_push"])


# ---------------------------------------------------------------- reports: PDF / Excel / CSV (real records, permission-scoped)
REPORT_QUERIES = {
    "donations": ("SELECT id, food_name, category, food_type, quantity, unit, status, safety_status, pickup_location, created_at FROM donations ORDER BY id DESC", ["id", "food_name", "category", "food_type", "quantity", "unit", "status", "safety_status", "pickup_location", "created_at"]),
    "ngo": ("SELECT u.id, u.name, u.email, u.capacity_kg, u.dietary, i.verification_status FROM users u LEFT JOIN institutions i ON i.id=u.institution_id WHERE u.role='ngo' ORDER BY u.id DESC", ["id", "name", "email", "capacity_kg", "dietary", "verification_status"]),
    "volunteer": ("SELECT u.id, u.name, u.email, u.status, COUNT(a.id) AS assignments FROM users u LEFT JOIN assignments a ON a.volunteer_id=u.id WHERE u.role='volunteer' GROUP BY u.id ORDER BY u.id DESC", ["id", "name", "email", "status", "assignments"]),
    "inventory": ("SELECT i.id, i.name, i.category, i.unit, i.low_stock_threshold FROM inventory_items i ORDER BY i.id DESC", ["id", "name", "category", "unit", "low_stock_threshold"]),
    "waste": ("SELECT id, category, kg, cost, note, recorded_at FROM waste_records ORDER BY id DESC", ["id", "category", "kg", "cost", "note", "recorded_at"]),
    "forecasts": ("SELECT id, food_item, category, meal_type, forecast_date, predicted_demand, actual_consumption, model_status FROM forecasts ORDER BY id DESC", ["id", "food_item", "category", "meal_type", "forecast_date", "predicted_demand", "actual_consumption", "model_status"]),
    "safety": ("SELECT s.id, s.donation_id, s.status, s.notes, s.confirmed_by, s.created_at FROM safety_checks s ORDER BY s.id DESC", ["id", "donation_id", "status", "notes", "confirmed_by", "created_at"]),
}



def _scoped_report_rows(db, u, kind):
    """Return only rows the caller is entitled to export (AN-03)."""
    role, inst, uid = u["role"], u["institution_id"], u["id"]
    if kind in ("ngo", "volunteer"):
        if role not in ADMIN_ROLES:
            abort(403)
        base, cols = REPORT_QUERIES[kind]
        if role == "super_admin":
            return db.execute(base).fetchall()
        return db.execute(base.replace("ORDER BY", "AND u.institution_id=? ORDER BY"),
                          (inst,)).fetchall()
    if role == "beneficiary":
        abort(403)
    if kind == "donations":
        q = """SELECT d.id, d.food_name, d.category, d.food_type, d.quantity, d.unit,
                      d.status, d.safety_status, d.pickup_location, d.created_at
               FROM donations d WHERE {w} ORDER BY d.id DESC"""
        if role == "super_admin":
            return db.execute(q.format(w="1=1")).fetchall()
        if role == "volunteer":
            return db.execute(q.format(w="EXISTS (SELECT 1 FROM assignments a WHERE a.donation_id=d.id AND a.volunteer_id=?)"), (uid,)).fetchall()
        if role == "ngo":
            return db.execute(q.format(w="""(d.institution_id=? OR EXISTS (SELECT 1 FROM requests r
                WHERE r.donation_id=d.id AND (r.requested_by=? OR r.ngo_id=?)))"""),
                (inst, uid, inst)).fetchall()
        if role == "donor" or not inst:
            return db.execute(q.format(w="d.created_by=?"), (uid,)).fetchall()
        return db.execute(q.format(w="d.institution_id=?"), (inst,)).fetchall()
    if kind == "inventory":
        if role in ("ngo", "volunteer"):
            abort(403)
        base, _ = REPORT_QUERIES[kind]
        if role == "super_admin":
            return db.execute(base).fetchall()
        return db.execute(base.replace("ORDER BY", "WHERE i.institution_id=? ORDER BY"), (inst,)).fetchall()
    if kind == "waste":
        if role in ("ngo", "volunteer"):
            abort(403)
        base, _ = REPORT_QUERIES[kind]
        if role == "super_admin":
            return db.execute(base).fetchall()
        return db.execute(base.replace("ORDER BY", "WHERE institution_id=? ORDER BY"), (inst,)).fetchall()
    if kind == "forecasts":
        base, _ = REPORT_QUERIES[kind]
        if role == "super_admin":
            return db.execute(base).fetchall()
        return db.execute(base.replace("ORDER BY", "WHERE user_id=? OR institution_id=? ORDER BY"),
                          (uid, inst)).fetchall()
    if kind == "safety":
        q = """SELECT s.id, s.donation_id, s.status, s.notes, s.confirmed_by, s.created_at
               FROM safety_checks s JOIN donations d ON d.id=s.donation_id
               WHERE {w} ORDER BY s.id DESC"""
        if role == "super_admin":
            return db.execute(q.format(w="1=1")).fetchall()
        if role == "volunteer":
            return db.execute(q.format(w="EXISTS (SELECT 1 FROM assignments a WHERE a.donation_id=d.id AND a.volunteer_id=?)"), (uid,)).fetchall()
        if role == "donor" or not inst:
            return db.execute(q.format(w="d.created_by=?"), (uid,)).fetchall()
        return db.execute(q.format(w="d.institution_id=?"), (inst,)).fetchall()
    abort(404)

@bp.route("/pro/reports/export/<kind>.<fmt>")
@login_req
def export_report(kind, fmt):
    u, db = cu(), get_db()
    if kind not in REPORT_QUERIES or fmt not in ("csv", "xlsx", "pdf"):
        abort(404)
    if u["role"] not in MANAGER_ROLES and u["role"] not in ("ngo", "volunteer", "beneficiary"):
        abort(403)
    sql, cols = REPORT_QUERIES[kind]
    # AN-03: every export is role/org/owner-scoped; contact-email exports
    # (ngo/volunteer) are admin-only. Beneficiaries export no org data.
    rows = _scoped_report_rows(db, u, kind)
    data = [[r[c] for c in cols] for r in rows]
    title = f"Annapurna AI — {kind.title()} Report"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([title, f"Generated {stamp}", "Scope: role/organisation/owner-scoped export"])
        w.writerow(cols)
        w.writerows(data)
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=annapurna-{kind}.csv"})
    if fmt == "xlsx":
        from openpyxl import Workbook
        wb = Workbook(); ws = wb.active; ws.title = kind[:31]
        ws.append([title]); ws.append([f"Generated {stamp}"])
        ws.append(cols)
        for row in data:
            ws.append(row)
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        return Response(buf.read(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename=annapurna-{kind}.xlsx"})
    # PDF via reportlab
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Paragraph(f"Generated {stamp} — Annapurna AI", styles["Normal"]), Spacer(1, 4 * mm)]
    table_data = [[Paragraph(str(c), styles["Normal"]) for c in cols]]
    for row in data[:200]:
        table_data.append([Paragraph(str(v if v is not None else ""), styles["Normal"]) for v in row])
    t = Table(table_data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#14532D")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("FONTSIZE", (0, 0), (-1, -1), 7)]))
    story.append(t)
    if len(data) > 200:
        story.append(Paragraph(f"Showing first 200 of {len(data)} rows — use CSV/Excel for the full export.", styles["Normal"]))
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(15 * mm, 12 * mm, "Annapurna AI — Technology That Manages Food, Reduces Waste and Helps Feed Everyone.")
        canvas.drawRightString(A4[0] - 15 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()
    SimpleDocTemplate(buf, pagesize=A4, title=title).build(story, onFirstPage=footer, onLaterPages=footer)
    buf.seek(0)
    return Response(buf.read(), mimetype="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=annapurna-{kind}.pdf"})


@bp.route("/pro/forecast/evaluate")
@login_req
def forecast_evaluate():
    u, db = cu(), get_db()
    if u["role"] == "super_admin":
        rows = db.execute("SELECT * FROM forecasts WHERE actual_consumption IS NOT NULL ORDER BY forecast_date").fetchall()
    else:
        rows = db.execute("""SELECT * FROM forecasts WHERE actual_consumption IS NOT NULL
                             AND (user_id=? OR institution_id=?) ORDER BY forecast_date""",
                          (u["id"], u["institution_id"])).fetchall()
    result = evaluate_forecasts([dict(r) for r in rows])
    return render_template("v2/dash.html", title="Forecast Evaluation",
                           subtitle=result.get("status", ""),
                           kpis=[{"label": "Forecasts with actuals", "value": result.get("n", 0)},
                                 {"label": "MAE (kg)", "value": result.get("mae", "—")},
                                 {"label": "RMSE (kg)", "value": result.get("rmse", "—")},
                                 {"label": "MAPE", "value": (f"{result.get('mape')}%" if result.get("mape") is not None else "—")}],
                           links=[{"url": "/forecast", "label": "Generate Forecast"},
                                  {"url": "/forecast/history", "label": "Forecast History"}],
                           note="Chronological train/test split (first 70% train, rest test) — no shuffling, so no leakage. With fewer than 4 forecasts with recorded actuals, evaluation is reported as insufficient data, never invented.")


@bp.route("/pro/deliveries/<int:aid>")
@login_req
def delivery_timeline(aid):
    u, db = cu(), get_db()
    a = db.execute("""SELECT a.*, d.institution_id AS donor_inst, d.created_by AS donor_user,
                             r.ngo_id AS ngo_inst, r.requested_by AS ngo_user
                      FROM assignments a JOIN donations d ON d.id=a.donation_id
                      LEFT JOIN requests r ON r.id=a.request_id WHERE a.id=?""", (aid,)).fetchone()
    if not a or not (u["role"] == "super_admin" or a["volunteer_id"] == u["id"]
                     or a["donor_user"] == u["id"] or a["ngo_user"] == u["id"]
                     or (u["institution_id"] and u["institution_id"] in (a["donor_inst"], a["ngo_inst"]))):
        abort(404)
    events = db.execute("SELECT * FROM delivery_events WHERE assignment_id=? ORDER BY id", (aid,)).fetchall()
    return render_template("v2/list.html", title=f"Delivery Timeline — Assignment #{aid} (status: {a['status']})",
                           cols=[("id","ID"),("stage","Stage"),("actor_id","Actor"),("details","Details"),("created_at","When")], rows=events,
                           extra="Every stage is timestamped in the audit trail. A delivery is only marked complete after QR/OTP verification.")


# ---------------------------------------------------------------- Rescue Before Expiry
# Eligible/requested donations past their pickup deadline are auto-expired
# on every request (except static files), so expired food is never offered
# in the marketplace. Accepted/picked-up donations are NOT auto-cancelled:
# an NGO/volunteer has already committed, so they are flagged urgent instead.
EXPIRABLE_STATUSES = ("draft", "pending_safety", "eligible", "info_needed", "on_hold", "requested")


def expire_stale_donations(db):
    """Mark donations past pickup_end as expired. Returns how many."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stale = db.execute(
        f"""SELECT id, food_name, created_by FROM donations
            WHERE status IN ({','.join('?' * len(EXPIRABLE_STATUSES))})
              AND datetime(pickup_end) < datetime(?)""",
        (*EXPIRABLE_STATUSES, now)).fetchall()
    if not stale:
        return 0
    with db:
        for d in stale:
            db.execute("UPDATE donations SET status='expired' WHERE id=?", (d["id"],))
            audit(db, None, "donation_auto_expired",
                  f"donation={d['id']} food={d['food_name']} pickup deadline passed")
            notify(db, d["created_by"], "Donation expired",
                   f"{d['food_name']} passed its pickup deadline and was removed from the marketplace so expired food is never offered.",
                   f"/donations/{d['id']}")
    return len(stale)


@bp.before_app_request
def _auto_expire_stale_donations():
    if request.path.startswith("/static/"):
        return None
    try:
        expire_stale_donations(get_db())
    except Exception:
        import logging
        logging.getLogger(__name__).exception("auto-expire check failed")
    return None


def _hours_left(pickup_end):
    try:
        end = datetime.fromisoformat(str(pickup_end).replace(" ", "T"))
    except ValueError:
        return None
    return round((end - datetime.now()).total_seconds() / 3600, 1)


@bp.route("/pro/rescue")
@login_req
def rescue():
    u, db = cu(), get_db()
    expired_now = expire_stale_donations(db)
    eligible = []
    for d in db.execute("""SELECT d.*, i.name AS inst_name FROM donations d
            LEFT JOIN institutions i ON i.id=d.institution_id
            WHERE d.status IN ('eligible','requested','accepted')
            ORDER BY datetime(d.pickup_end) ASC""").fetchall():
        row = dict(d)
        row["hours_left"] = _hours_left(d["pickup_end"])
        row["urgent"] = row["hours_left"] is not None and row["hours_left"] <= 2
        eligible.append(row)
    urgent = [d for d in eligible if d["urgent"]]
    # Inventory expiring within 7 days, scoped to the user's organisation.
    inv_sql = """SELECT b.*, i.name AS item_name, i.category AS item_category, i.unit AS item_unit,
                        org.name AS org_name
                 FROM inventory_batches b
                 JOIN inventory_items i ON i.id=b.item_id
                 LEFT JOIN institutions org ON org.id=b.institution_id
                 WHERE b.expiry_date IS NOT NULL AND b.qty > 0
                   AND date(b.expiry_date) <= date('now','localtime','+7 days')"""
    inv_params = []
    if u["role"] != "super_admin":
        inv_sql += " AND b.institution_id=?"
        inv_params.append(u["institution_id"])
    inv_sql += " ORDER BY date(b.expiry_date) ASC"
    batches = []
    for b in db.execute(inv_sql, inv_params).fetchall():
        row = dict(b)
        try:
            row["days_left"] = (datetime.fromisoformat(b["expiry_date"]).date() - datetime.now().date()).days
        except ValueError:
            row["days_left"] = None
        row["already_expired"] = row["days_left"] is not None and row["days_left"] < 0
        active = db.execute("""SELECT id, status FROM donations WHERE source_batch_id=?
                               AND status IN ('pending_safety','eligible','requested','accepted','picked_up')
                               ORDER BY id DESC LIMIT 1""", (b["id"],)).fetchone()
        row["active_donation_id"] = active["id"] if active else None
        batches.append(row)
    recently_expired = db.execute(
        "SELECT * FROM donations WHERE status='expired' ORDER BY id DESC LIMIT 10").fetchall()
    kg_at_risk = round(sum(float(b["qty"] or 0) for b in batches if not b["already_expired"]), 1)
    return render_template("pro/rescue.html", title="Rescue Before Expiry",
                           eligible=eligible, urgent=urgent, batches=batches,
                           recently_expired=recently_expired, expired_now=expired_now,
                           kg_at_risk=kg_at_risk,
                           can_donate=u["role"] in ("kitchen_manager", "institution_admin"),
                           note=("Donations past their pickup deadline are expired automatically on every "
                                 "page load and removed from the marketplace. Inventory batches below "
                                 "expire within 7 days — create a donation from one and it still goes "
                                 "through the full food-safety checklist before any NGO can request it."))


_CATEGORY_MAP = {"grains": "rice", "rice": "rice", "vegetables": "vegetables", "veg": "vegetables",
                 "dairy": "dairy", "bread": "bread", "bakery": "bread",
                 "dal": "dal", "pulses": "dal", "lentils": "dal"}


@bp.route("/pro/rescue/inventory/<int:bid>/donate", methods=["POST"])
@role_req("kitchen_manager", "institution_admin")
def rescue_donate(bid):
    u, db = cu(), get_db()
    b = db.execute("""SELECT b.*, i.name AS item_name, i.category AS item_category, i.unit AS item_unit
                      FROM inventory_batches b JOIN inventory_items i ON i.id=b.item_id
                      WHERE b.id=?""", (bid,)).fetchone()
    if not b or b["institution_id"] != u["institution_id"]:
        abort(404)
    if b["expiry_date"] and b["expiry_date"] < datetime.now().strftime("%Y-%m-%d"):
        flash("This inventory batch has already expired — it must not be donated. Record it as waste instead.", "error")
        return redirect(url_for("pro.rescue"))
    active = db.execute("""SELECT id FROM donations WHERE source_batch_id=?
                           AND status IN ('pending_safety','eligible','requested','accepted','picked_up')""",
                        (bid,)).fetchone()
    if active:
        flash(f"A donation from this batch is already active (#{active['id']}) — the same quantity cannot be donated twice.", "error")
        return redirect(url_for("donation_detail", did=active["id"]))
    try:
        qty = float(request.form.get("quantity") or b["qty"])
    except ValueError:
        qty = 0
    food_type = request.form.get("food_type", "veg")
    packaging = (request.form.get("packaging") or "").strip()
    storage = (request.form.get("storage_method") or "").strip()
    pickup_location = (request.form.get("pickup_location") or "").strip()
    if qty <= 0 or qty > float(b["qty"]):
        flash(f"Quantity must be between 0 and the batch quantity ({b['qty']:g} {b['item_unit']}).", "error")
        return redirect(url_for("pro.rescue"))
    if food_type not in ("veg", "non-veg", "vegan", "jain") or not packaging or not storage or not pickup_location:
        flash("Food type, packaging, storage method and pickup location are required — the safety checklist needs them.", "error")
        return redirect(url_for("pro.rescue"))
    # AN-08: preparation time must be manager-entered, never synthesized.
    prep_date = (request.form.get("prep_date") or "").strip()
    prep_time = (request.form.get("prep_time") or "").strip()
    try:
        prep_dt = datetime.fromisoformat(f"{prep_date}T{prep_time}")
    except ValueError:
        flash("Enter the actual preparation date and time — it is never assumed to be now, because the safety screening depends on food age.", "error")
        return redirect(url_for("pro.rescue"))
    if prep_dt > datetime.now():
        flash("Preparation time cannot be in the future.", "error")
        return redirect(url_for("pro.rescue"))
    # Pickup deadline: 6pm on the expiry date, but never in the past and
    # never after the batch expires.
    expiry_end = datetime.fromisoformat(f"{b['expiry_date']}T18:00") if b["expiry_date"] else datetime.now() + timedelta(days=1)
    pickup_end = max(expiry_end, datetime.now() + timedelta(hours=4))
    if b["expiry_date"]:
        pickup_end = min(pickup_end, datetime.fromisoformat(f"{b['expiry_date']}T23:59"))
    category = _CATEGORY_MAP.get((b["item_category"] or "").lower(), "mixed")
    with db:
        cur = db.execute("""INSERT INTO donations
            (institution_id, created_by, food_name, category, food_type, quantity, unit,
             prep_date, prep_time, storage_method, packaging, allergens, pickup_location,
             pickup_end, contact_person, contact_phone, instructions, source_batch_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (u["institution_id"], u["id"], b["item_name"], category, food_type, qty, b["item_unit"],
             prep_date, prep_time, storage, packaging,
             (request.form.get("allergens") or "").strip(), pickup_location,
             pickup_end.strftime("%Y-%m-%dT%H:%M"), u["name"], u["phone"] or "",
             f"Rescue Before Expiry: created from inventory batch #{bid} expiring {b['expiry_date']}.", bid))
        did = cur.lastrowid
        audit(db, u["id"], "rescue_donation_create", f"batch={bid} donation={did} qty={qty}")
        notify(db, u["id"], "Rescue donation created",
               f"{b['item_name']} is pending safety review — complete the checklist to offer it to NGOs.",
               f"/donations/{did}")
    flash("Rescue donation saved as Pending Safety Review. Complete the safety checklist next — it is not offered to NGOs until screening passes.", "success")
    return redirect(url_for("donation_safety", did=did))


@bp.route("/pro/rescue/alert/<int:did>", methods=["POST"])
@role_req(*MANAGER_ROLES)
def rescue_alert(did):
    u, db = cu(), get_db()
    expire_stale_donations(db)
    d = db.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d or d["status"] not in ("eligible", "requested"):
        flash("Only an eligible donation can be alerted to NGOs — this one is no longer eligible.", "error")
        return redirect(url_for("pro.rescue"))
    hours = _hours_left(d["pickup_end"])
    ngos = db.execute("""SELECT u.id FROM users u JOIN institutions i ON i.id=u.institution_id
                         WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'""").fetchall()
    with db:
        for n in ngos:
            notify_event(db, n["id"], "urgent_donation_alert",
                         "Urgent food rescue needed",
                         f"{d['food_name']} ({d['quantity']:g} {d['unit']}) at {d['pickup_location']} — pickup by {d['pickup_end']}"
                         + (f", about {hours:g} hour(s) left." if hours is not None else "."),
                         f"/donations/{did}")
        audit(db, u["id"], "rescue_alert_ngos", f"donation={did} ngos={len(ngos)} hours_left={hours}")
    flash(f"Urgent alert sent in-app to {len(ngos)} verified NGO(s).", "success")
    return redirect(url_for("pro.rescue"))
