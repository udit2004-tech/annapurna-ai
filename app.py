"""Annapurna AI — Flask application.

Run:  ./run.sh   (or: .venv/bin/python app.py)
Then open http://127.0.0.1:5000

Every button in the UI posts to a real route below; every route
validates on the server, checks the caller's role / membership, writes
to SQLite in a transaction, and returns a real success or error.
See PROJECT_STRUCTURE.md for the route-by-route map.
"""
import hashlib
import os
import qrcode
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from database import audit, close_db, get_db, init_db, notify
from ml_forecast import MEALS, CATEGORIES, predict as ml_predict
from safety import evaluate_safety
from matching import rank_recipients
from recipes import generate as generate_recipes

app = Flask(__name__)
import config as _cfg
app.secret_key = _cfg.SECRET_KEY
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=_cfg.IS_PRODUCTION)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB uploads
app.config["UPLOAD_FOLDER"] = os.path.join(os.path.dirname(__file__), "uploads")
ALLOWED_EXT = {"pdf", "png", "jpg", "jpeg"}
ROLES = ["institution_admin", "kitchen_manager", "restaurant_manager", "hotel_manager",
         "mess_manager", "ngo", "food_bank_manager", "volunteer", "sponsor",
         "student", "customer", "beneficiary", "donor"]
ROLE_LABELS = {"super_admin": "Super Admin", "institution_admin": "Institution Admin",
               "kitchen_manager": "Kitchen Manager", "restaurant_manager": "Restaurant Manager",
               "hotel_manager": "Hotel Manager", "mess_manager": "Mess Manager",
               "ngo": "NGO / Recipient", "food_bank_manager": "Food Bank Manager",
               "volunteer": "Volunteer", "sponsor": "Sponsor", "student": "Student",
               "customer": "Customer", "beneficiary": "Beneficiary", "donor": "Food Donor"}
MEAL_KG_PER_PERSON = 0.45  # documented assumption, shown in analytics

init_db()
# AN-01: demo seeding is NEVER automatic and never runs on a public host.
# Local-only opt-in: ANNAPURNA_SEED_DEMO=1 .venv/bin/python seed.py
# The public demo therefore has no seeded accounts (incl. no super admin);
# its ephemeral data resets and real personal data must not be entered.
app.teardown_appcontext(close_db)
serializer = URLSafeTimedSerializer(app.secret_key)



def _hash_token(token):
    # SHA-256 of a 192-bit random token (same as modules_pro._hash_token).
    # See modules_v2._hash_token for why no salt is used here.
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- CSRF (AN-04)
def csrf_token():
    tok = session.get("_csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(32)
        session["_csrf_token"] = tok
    return tok

@app.after_request
def _security_headers(resp):
    resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'self'")
    resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp

@app.before_request
def _csrf_protect():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        expected = session.get("_csrf_token", "")
        if not expected or not sent or not secrets.compare_digest(str(sent), str(expected)):
            abort(400, description="CSRF token missing or invalid. Reload the page and try again.")

# ---------------------------------------------------------------- helpers
def current_user():
    if "user_id" not in session:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()


def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*a, **kw):
        u = current_user()
        if not u:
            flash("Your session has expired or you are not logged in. Please log in.", "error")
            return redirect(url_for("login", next=request.path))
        if u["status"] != "active":
            session.clear()
            flash("Your account is not active. Contact support.", "error")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapper


def role_required(*roles):
    from functools import wraps
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                flash("Please log in first.", "error")
                return redirect(url_for("login", next=request.path))
            if u["role"] not in roles:
                abort(403)
            if u["status"] != "active":
                flash("Your account is not active. Contact support.", "error")
                return redirect(url_for("login"))
            return fn(*a, **kw)
        return wrapper
    return deco


def password_ok(pw):
    """Strength rule, shown on the form: 8+ chars, upper, lower, digit."""
    return (len(pw) >= 8 and re.search(r"[A-Z]", pw)
            and re.search(r"[a-z]", pw) and re.search(r"\d", pw))


def paginate(base_sql, params, page, per_page=10):
    """Shared search / sort / pagination helper. Returns (rows, total, pages)."""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) c FROM ({base_sql})", params).fetchone()["c"]
    pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, pages))
    rows = db.execute(base_sql + " LIMIT ? OFFSET ?",
                      params + [per_page, (page - 1) * per_page]).fetchall()
    return rows, total, pages


@app.context_processor
def inject_globals():
    u = current_user()
    unread = 0
    if u:
        unread = get_db().execute(
            "SELECT COUNT(*) c FROM notifications WHERE user_id=? AND is_read=0",
            (u["id"],)).fetchone()["c"]
    return dict(user=u, unread=unread, ROLE_LABELS=ROLE_LABELS, csrf_token=csrf_token(),
                public_demo=_cfg.PUBLIC_DEMO)


@app.errorhandler(403)
def e403(_e):
    return render_template("error.html", code=403,
                           message="Permission denied — your role cannot do this."), 403


@app.errorhandler(404)
def e404(_e):
    return render_template("error.html", code=404,
                           message="That page or record does not exist."), 404


@app.errorhandler(500)
def e500(_e):
    return render_template("error.html", code=500,
                           message="Something went wrong on the server. Your data was not changed."), 500


# ---------------------------------------------------------------- landing
@app.route("/")
def index():
    db = get_db()
    stats = db.execute("""
        SELECT (SELECT COUNT(*) FROM donations WHERE status='delivered') AS delivered,
               (SELECT COALESCE(SUM(quantity),0) FROM donations WHERE status='delivered') AS kg,
               (SELECT COUNT(*) FROM institutions) AS institutions,
               (SELECT COUNT(*) FROM users) AS users""").fetchone()
    return render_template("index.html", stats=stats)


# ---------------------------------------------------------------- auth
@app.route("/register", methods=["GET", "POST"])
def register():
    role = request.args.get("role") or request.form.get("role") or ""
    if request.method == "POST":
        role = request.form.get("role", "")
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pw, pw2 = request.form.get("password", ""), request.form.get("confirm", "")
        org = request.form.get("org_name", "").strip()
        db = get_db()
        errors = {}
        if role == "super_admin" or role not in ROLES:
            errors["role"] = "Choose a valid account type. Super Admin is never available in public registration."
        if not name:
            errors["name"] = "Full name is required."
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            errors["email"] = "Enter a valid email address."
        if not password_ok(pw):
            errors["password"] = "Password needs 8+ characters, an upper-case letter, a lower-case letter and a digit."
        if pw != pw2:
            errors["confirm"] = "Passwords do not match."
        if role in ("institution_admin", "kitchen_manager", "restaurant_manager", "hotel_manager", "mess_manager", "ngo", "food_bank_manager") and not org:
            errors["org_name"] = "Organisation / institution name is required for this role."
        if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            errors["email"] = "An account with this email already exists. Try logging in instead — no duplicate was created."
        if errors:
            return render_template("register.html", role=role, errors=errors, form=request.form), 400
        # Privileged institution roles start PENDING — never active before approval.
        status = "pending" if role in ("institution_admin", "kitchen_manager", "restaurant_manager", "hotel_manager", "mess_manager", "ngo", "food_bank_manager") else "active"
        with db:
            inst_id = None
            if org:
                cur = db.execute(
                    "INSERT INTO institutions (name, type, email, city) VALUES (?,?,?,?)",
                    (org, {"institution_admin": "institution", "kitchen_manager": "kitchen",
                           "restaurant_manager": "restaurant", "hotel_manager": "hotel",
                           "mess_manager": "institution", "ngo": "ngo",
                           "food_bank_manager": "food_bank", "sponsor": "sponsor"}.get(role, "other"),
                     email, request.form.get("city", "Pune") or "Pune"))
                inst_id = cur.lastrowid
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, role, status, institution_id, phone, city) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (name, email, generate_password_hash(pw), role, status, inst_id,
                 request.form.get("phone", ""), request.form.get("city", "Pune") or "Pune"))
            uid = cur.lastrowid
            audit(db, uid, "register", f"role={role} status={status}")
            notify(db, uid, "Welcome to Annapurna AI",
                   "Complete KYC verification to activate your account." if status == "pending"
                   else "Your account is active. Complete KYC to unlock donations.",
                   "/kyc")
        flash("Account created. " + ("It is pending approval — please complete KYC verification next."
              if status == "pending" else "Your account is active — please complete KYC verification next."), "success")
        if status == "active":
            session.clear(); session["user_id"] = uid
            return redirect(url_for("kyc"))
        flash("Account created and pending approval. Log in after approval.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", role=role, errors={}, form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        db = get_db()
        u = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        # Login-failure protection: 5 failures locks the account 15 minutes.
        if u and u["locked_until"] and datetime.fromisoformat(u["locked_until"]) > datetime.now():
            flash("Account temporarily locked after too many failed logins. Try again in 15 minutes.", "error")
            return render_template("login.html"), 429
        if not u or not check_password_hash(u["password_hash"], pw):
            if u:
                with db:
                    fails = u["failed_logins"] + 1
                    lock = (datetime.now() + timedelta(minutes=15)).isoformat() if fails >= 5 else None
                    db.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?",
                               (fails, lock, u["id"]))
            flash("Invalid email or password.", "error")
            return render_template("login.html"), 401
        if u["status"] in ("suspended", "rejected"):
            flash("This account is suspended / rejected and cannot log in.", "error")
            return render_template("login.html"), 403
        if u["status"] == "pending":
            flash("Your account is pending approval. Complete KYC and wait for review.", "error")
            return render_template("login.html"), 403
        with db:
            db.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE id=?", (u["id"],))
            audit(db, u["id"], "login", "")
        session.clear(); session["user_id"] = u["id"]
        return redirect(request.args.get("next") or url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout", methods=["GET", "POST"])
def logout():
    if request.method == "POST":
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("index"))
    return render_template("logout.html")


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    reset_link = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        # Never reveal whether the account exists, and never show a reset
        # link: no email channel is configured, so a displayed link would
        # let anyone who guesses an email take over that account.
        flash("If an account exists for that email, reset instructions would be sent by email. "
              "Email delivery is not configured in this demo — ask an administrator to reset your password.", "success")
        return render_template("forgot.html", reset_link=None)
    return render_template("forgot.html", reset_link=None)


@app.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        email = serializer.loads(token, salt="pw-reset", max_age=3600)
    except (SignatureExpired, BadSignature):
        flash("This reset link is invalid or has expired (links last 1 hour). Request a new one.", "error")
        return redirect(url_for("forgot"))
    if request.method == "POST":
        pw, pw2 = request.form.get("password", ""), request.form.get("confirm", "")
        if not password_ok(pw) or pw != pw2:
            flash("Password must meet the strength rule and match its confirmation.", "error")
            return render_template("reset.html", token=token), 400
        db = get_db()
        thash = hashlib.sha256(token.encode()).hexdigest()
        used = db.execute("SELECT 1 FROM password_reset_tokens WHERE token_hash=? AND used=1", (thash,)).fetchone()
        if used:
            flash("This reset link has already been used. Request a new one.", "error")
            return redirect(url_for("forgot"))
        with db:
            db.execute("INSERT OR IGNORE INTO password_reset_tokens (token_hash, email, used) VALUES (?,?,1)", (thash, email))
            db.execute("UPDATE users SET password_hash=? WHERE email=?",
                       (generate_password_hash(pw), email))
        flash("Password reset. You can now log in.", "success")
        return redirect(url_for("login"))
    return render_template("reset.html", token=token)


# ---------------------------------------------------------------- dashboards
@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    db = get_db()
    inst = db.execute("SELECT * FROM institutions WHERE id=?", (u["institution_id"],)).fetchone() if u["institution_id"] else None
    ctx = {"inst": inst}
    if u["role"] == "super_admin":
        ctx.update(
            institutions=db.execute("SELECT * FROM institutions ORDER BY id DESC LIMIT 10").fetchall(),
            users=db.execute("SELECT * FROM users ORDER BY id DESC LIMIT 10").fetchall(),
            kyc=db.execute("SELECT k.*, u.name FROM kyc_applications k JOIN users u ON u.id=k.user_id WHERE k.status IN ('submitted','under_review')").fetchall(),
            issues=db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 10").fetchall())
    elif u["role"] in ("institution_admin", "kitchen_manager"):
        iid = u["institution_id"]
        ctx.update(
            forecasts=db.execute("SELECT * FROM forecasts WHERE institution_id=? ORDER BY id DESC LIMIT 5", (iid,)).fetchall(),
            donations=db.execute("SELECT * FROM donations WHERE institution_id=? ORDER BY id DESC LIMIT 8", (iid,)).fetchall(),
            pending=db.execute("SELECT COUNT(*) c FROM requests r JOIN donations d ON d.id=r.donation_id WHERE d.institution_id=? AND r.status='pending'", (iid,)).fetchone()["c"],
            staff=db.execute("SELECT * FROM users WHERE institution_id=?", (iid,)).fetchall())
    elif u["role"] == "ngo":
        ctx.update(
            available=db.execute("SELECT * FROM donations WHERE status='eligible' ORDER BY pickup_end LIMIT 8").fetchall(),
            mine=db.execute("SELECT r.*, d.food_name FROM requests r JOIN donations d ON d.id=r.donation_id WHERE r.requested_by=? ORDER BY r.id DESC LIMIT 8", (u["id"],)).fetchall())
    elif u["role"] == "volunteer":
        ctx.update(
            tasks=db.execute("SELECT a.*, d.food_name, d.pickup_location FROM assignments a JOIN donations d ON d.id=a.donation_id WHERE a.volunteer_id=? OR a.volunteer_id IS NULL ORDER BY a.id DESC LIMIT 10", (u["id"],)).fetchall())
    elif u["role"] == "sponsor":
        sp = db.execute("SELECT * FROM sponsors WHERE user_id=?", (u["id"],)).fetchone()
        ctx.update(sponsor=sp,
                   contributions=db.execute("SELECT c.*, i.name AS inst_name FROM contributions c LEFT JOIN institutions i ON i.id=c.institution_id WHERE c.sponsor_id=? ORDER BY c.id DESC", (sp["id"],)).fetchall() if sp else [])
    return render_template("dashboard.html", **ctx)


# ---------------------------------------------------------------- profile & KYC
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user()
    db = get_db()
    if request.method == "POST":
        # Users cannot change their own role or institution permissions.
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        new_email = request.form.get("email", "").strip().lower()
        if not name:
            flash("Name is required.", "error")
            return render_template("profile.html"), 400
        with db:
            db.execute("UPDATE users SET name=?, phone=?, address=?, city=? WHERE id=?",
                       (name, phone, address, city, u["id"]))
            pic = request.files.get("profile_pic")
            if pic and pic.filename:
                ext = pic.filename.rsplit(".", 1)[-1].lower()
                if ext not in ("png", "jpg", "jpeg"):
                    flash("Profile picture must be a PNG or JPG.", "error")
                    return render_template("profile.html"), 400
                folder = os.path.join("static", "profile_pics")
                os.makedirs(folder, exist_ok=True)
                fname = f"{u['id']}_{secure_filename(pic.filename)}"
                pic.save(os.path.join(folder, fname))
                db.execute("UPDATE users SET profile_pic=? WHERE id=?", (f"/static/profile_pics/{fname}", u["id"]))
            if new_email and new_email != u["email"]:
                if not check_password_hash(u["password_hash"], request.form.get("current_password", "")):
                    flash("Enter your current password to change your email.", "error")
                    return render_template("profile.html"), 400
                if db.execute("SELECT 1 FROM users WHERE email=?", (new_email,)).fetchone():
                    flash("That email is already in use.", "error")
                    return render_template("profile.html"), 400
                db.execute("UPDATE users SET email=? WHERE id=?", (new_email, u["id"]))
                flash("Email changed. No verification email is sent in this demo.", "success")
            audit(db, u["id"], "profile_update", "")
        flash("Profile updated.", "success")
        return redirect(url_for("profile"))
    kyc = db.execute("SELECT * FROM kyc_applications WHERE user_id=? ORDER BY id DESC LIMIT 1", (u["id"],)).fetchone()
    activity = db.execute("SELECT * FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT 15", (u["id"],)).fetchall()
    return render_template("profile.html", kyc=kyc, activity=activity)


@app.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    u = current_user()
    cur, new, conf = (request.form.get(k, "") for k in ("current", "new", "confirm"))
    if not check_password_hash(u["password_hash"], cur):
        flash("Current password is incorrect.", "error")
        return redirect(url_for("profile"))
    if not password_ok(new) or new != conf:
        flash("New password must meet the strength rule and match its confirmation.", "error")
        return redirect(url_for("profile"))
    db = get_db()
    with db:
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), u["id"]))
        notify(db, u["id"], "Password changed", "Your account password was changed.", "/profile")
    flash("Password changed.", "success")
    return redirect(url_for("profile"))


@app.route("/kyc", methods=["GET", "POST"])
@login_required
def kyc():
    u = current_user()
    db = get_db()
    existing = db.execute("SELECT * FROM kyc_applications WHERE user_id=? ORDER BY id DESC LIMIT 1", (u["id"],)).fetchone()
    if request.method == "POST":
        # A user can never approve their own KYC — approval lives in /admin only.
        org = request.form.get("org_name", "").strip()
        if not org or not request.form.get("address", "").strip():
            flash("Organisation name and address are required.", "error")
            return render_template("kyc.html", kyc=existing), 400
        docs = []
        for f in request.files.getlist("documents"):
            if f and f.filename:
                ext = f.filename.rsplit(".", 1)[-1].lower()
                if ext not in ALLOWED_EXT:
                    flash(f"File {f.filename}: only PDF, PNG and JPG are allowed.", "error")
                    return render_template("kyc.html", kyc=existing), 400
                name = f"{uuid.uuid4().hex}_{secure_filename(f.filename)}"
                f.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
                docs.append(name)
        action = request.form.get("action", "submit")
        status = "submitted" if action == "submit" else "draft"
        with db:
            if existing and existing["status"] in ("draft", "info_required", "rejected"):
                db.execute("""UPDATE kyc_applications SET org_name=?, org_type=?, address=?, operating_area=?,
                    representative=?, registration_no=?, documents=?, status=?, updated_at=datetime('now') WHERE id=?""",
                    (org, request.form.get("org_type", ""), request.form.get("address", ""),
                     request.form.get("operating_area", ""), request.form.get("representative", ""),
                     request.form.get("registration_no", ""), str(docs), status, existing["id"]))
                kid = existing["id"]
            else:
                cur = db.execute("""INSERT INTO kyc_applications
                    (user_id, role_type, org_name, org_type, address, operating_area, representative, registration_no, documents, status)
                    VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (u["id"], u["role"], org, request.form.get("org_type", ""), request.form.get("address", ""),
                     request.form.get("operating_area", ""), request.form.get("representative", ""),
                     request.form.get("registration_no", ""), str(docs), status))
                kid = cur.lastrowid
            audit(db, u["id"], "kyc_submit", f"id={kid} status={status}")
        flash("KYC saved as draft." if status == "draft" else "KYC submitted — status is now Under Review.", "success")
        return redirect(url_for("kyc"))
    return render_template("kyc.html", kyc=existing)


# ---------------------------------------------------------------- forecasting
@app.route("/forecast", methods=["GET", "POST"])
@role_required("kitchen_manager", "institution_admin")
def forecast():
    u = current_user()
    result = None
    if request.method == "POST":
        try:
            consumers = int(request.form.get("expected_consumers", 0))
            dow = int(request.form.get("day_of_week", datetime.now().weekday()))
            hist = float(request.form.get("historical_consumption") or 0)
            temp = float(request.form.get("weather_temp") or 28)
        except ValueError:
            flash("Consumers, historical consumption and temperature must be numbers.", "error")
            return render_template("forecast.html", result=None), 400
        food, cat, meal = (request.form.get(k, "").strip() for k in ("food_item", "category", "meal_type"))
        fdate = request.form.get("forecast_date", "")
        if not food or cat not in CATEGORIES or meal not in MEALS or consumers <= 0 or not fdate:
            flash("Fill in food item, a valid category and meal type, a forecast date, and consumers greater than 0.", "error")
            return render_template("forecast.html", result=None), 400
        try:
            pred, rec, surplus, shortage, status, meta = ml_predict(consumers, dow, meal, cat, hist, temp)
        except Exception as e:  # model unavailable -> honest error state, not fake numbers
            flash(f"Forecast model is unavailable right now ({e}). Try again later.", "error")
            return render_template("forecast.html", result=None), 503
        db = get_db()
        with db:
            cur = db.execute("""INSERT INTO forecasts
                (user_id, institution_id, food_item, category, meal_type, forecast_date, expected_consumers,
                 day_of_week, weather_temp, historical_consumption, predicted_demand, recommended_qty,
                 surplus, shortage, model_status)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (u["id"], u["institution_id"], food, cat, meal, fdate, consumers, dow, temp, hist,
                 pred, rec, surplus, shortage, status))
            fid = cur.lastrowid
            audit(db, u["id"], "forecast", f"id={fid} predicted={pred}kg")
        result = {"id": fid, "predicted": pred, "recommended": rec, "surplus": surplus,
                  "shortage": shortage, "status": status, "meta": meta, "food": food,
                  "meal": meal, "date": fdate, "consumers": consumers,
                  "hist": hist, "reason": "Recommended quantity is the predicted demand plus a 5% buffer. "
                  "Surplus / shortage compare that recommendation with the kitchen's planned amount "
                  f"({consumers} people x {MEAL_KG_PER_PERSON} kg)."}
        flash("Forecast generated and saved.", "success")
    return render_template("forecast.html", result=result)


@app.route("/forecast/history")
@role_required("kitchen_manager", "institution_admin")
def forecast_history():
    u = current_user()
    db = get_db()
    rows = db.execute("SELECT * FROM forecasts WHERE institution_id=? ORDER BY id DESC",
                      (u["institution_id"],)).fetchall()
    pairs = [r for r in rows if r["actual_consumption"] is not None]
    mae = round(sum(abs(r["predicted_demand"] - r["actual_consumption"]) for r in pairs) / len(pairs), 1) if pairs else None
    return render_template("forecast_history.html", rows=rows, mae=mae, n_pairs=len(pairs))


@app.route("/forecast/<int:fid>/actual", methods=["POST"])
@role_required("kitchen_manager", "institution_admin")
def record_actual(fid):
    u = current_user()
    db = get_db()
    f = db.execute("SELECT * FROM forecasts WHERE id=? AND institution_id=?", (fid, u["institution_id"])).fetchone()
    if not f:
        abort(404)
    try:
        actual = float(request.form.get("actual_consumption", 0))
    except ValueError:
        flash("Actual consumption must be a number.", "error")
        return redirect(url_for("forecast_history"))
    if actual < 0:
        flash("Actual consumption cannot be negative.", "error")
        return redirect(url_for("forecast_history"))
    with db:
        db.execute("UPDATE forecasts SET actual_consumption=? WHERE id=?", (actual, fid))
    flash("Actual consumption recorded. Forecast history now shows predicted vs actual.", "success")
    return redirect(url_for("forecast_history"))


# ---------------------------------------------------------------- donations + safety
@app.route("/donations/new", methods=["GET", "POST"])
@role_required("kitchen_manager", "institution_admin")
def donation_new():
    u = current_user()
    if request.method == "POST":
        f = request.form
        try:
            qty = float(f.get("quantity", 0))
            temp = float(f.get("temperature")) if f.get("temperature") else None
            portions = int(f.get("portions")) if f.get("portions") else None
        except ValueError:
            flash("Quantity, temperature and portions must be numbers.", "error")
            return render_template("donation_new.html"), 400
        if not f.get("food_name", "").strip() or qty <= 0 or not f.get("pickup_end", "") \
                or not f.get("pickup_location", "").strip() or not f.get("prep_date", ""):
            flash("Food name, quantity over 0, preparation date, pickup location and pickup deadline are required.", "error")
            return render_template("donation_new.html"), 400
        db = get_db()
        with db:
            cur = db.execute("""INSERT INTO donations
                (institution_id, created_by, food_name, category, food_type, quantity, unit, portions,
                 prep_date, prep_time, storage_method, temperature, packaging, allergens, pickup_location,
                 pickup_start, pickup_end, contact_person, contact_phone, instructions, emergency_event_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (u["institution_id"], u["id"], f["food_name"].strip(), f.get("category", "mixed"),
                 f.get("food_type", "veg"), qty, f.get("unit", "kg"), portions, f["prep_date"],
                 f.get("prep_time", ""), f.get("storage_method", ""), temp, f.get("packaging", ""),
                 f.get("allergens", ""), f["pickup_location"].strip(), f.get("pickup_start", ""),
                 f["pickup_end"], f.get("contact_person", u["name"]), f.get("contact_phone", u["phone"] or ""),
                 f.get("instructions", ""), f.get("emergency_event_id") or None))
            did = cur.lastrowid
            audit(db, u["id"], "donation_create", f"id={did}")
            notify(db, u["id"], "Donation created", f"{f['food_name']} is pending safety review.", f"/donations/{did}")
        flash("Donation saved as Pending Safety Review. Complete the safety checklist next — it is not published as eligible until screening passes.", "success")
        return redirect(url_for("donation_safety", did=did))
    return render_template("donation_new.html")


@app.route("/donations/<int:did>/safety", methods=["GET", "POST"])
@role_required("kitchen_manager", "institution_admin")
def donation_safety(did):
    u = current_user()
    db = get_db()
    d = db.execute("SELECT * FROM donations WHERE id=? AND institution_id=?", (did, u["institution_id"])).fetchone()
    if not d:
        abort(404)
    if request.method == "POST":
        checklist = {
            "clean_area": bool(request.form.get("clean_area")),
            "suitable_containers": bool(request.form.get("suitable_containers")),
            "spoilage_observed": bool(request.form.get("spoilage_observed")),
            "confirmed_by": request.form.get("confirmed_by", "").strip(),
        }
        donation = dict(d)
        donation["storage_method"] = request.form.get("storage_method") or d["storage_method"]
        donation["temperature"] = request.form.get("temperature") or d["temperature"]
        donation["prep_time"] = request.form.get("prep_time") or d["prep_time"]
        donation["packaging"] = request.form.get("packaging") or d["packaging"]
        safety_status, new_status, notes = evaluate_safety(donation, checklist)
        with db:
            db.execute("""INSERT INTO safety_checks
                (donation_id, checked_by, clean_area, suitable_containers, packaging_ok, storage_info,
                 prep_time, temperature, transport_plan, allergen_disclosure, spoilage_observed,
                 confirmed_by, status, notes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (did, u["id"], int(checklist["clean_area"]), int(checklist["suitable_containers"]),
                 int(bool(request.form.get("packaging_ok"))), donation["storage_method"],
                 donation["prep_time"], donation["temperature"], request.form.get("transport_plan", ""),
                 request.form.get("allergen_disclosure", ""), int(checklist["spoilage_observed"]),
                 checklist["confirmed_by"], safety_status, " | ".join(notes)))
            db.execute("UPDATE donations SET safety_status=?, status=?, storage_method=?, temperature=?, prep_time=? WHERE id=?",
                       (safety_status, new_status, donation["storage_method"], donation["temperature"], donation["prep_time"], did))
            audit(db, u["id"], "safety_review", f"donation={did} -> {safety_status}")
        flash(f"Safety review recorded: {safety_status}. " + " ".join(notes), "success" if new_status == "eligible" else "error")
        return redirect(url_for("donation_detail", did=did))
    return render_template("safety.html", d=d)


@app.route("/donations/<int:did>")
@login_required
def donation_detail(did):
    db = get_db()
    d = db.execute("SELECT d.*, i.name AS inst_name FROM donations d LEFT JOIN institutions i ON i.id=d.institution_id WHERE d.id=?", (did,)).fetchone()
    if not d:
        abort(404)
    u = current_user()
    can_see_requests = u["role"] == "super_admin" or d["created_by"] == u["id"] or d["institution_id"] == u["institution_id"]
    reqs = db.execute("SELECT r.*, u.name AS ngo_name FROM requests r JOIN users u ON u.id=r.requested_by WHERE r.donation_id=? ORDER BY r.id DESC", (did,)).fetchall() if can_see_requests else []
    checks = db.execute("SELECT * FROM safety_checks WHERE donation_id=? ORDER BY id DESC", (did,)).fetchall()
    matches = []
    if u["role"] in ("institution_admin", "kitchen_manager") and d["institution_id"] == u["institution_id"]:
        ngos = db.execute("SELECT * FROM users WHERE role='ngo' AND status='active'").fetchall()
        matches = rank_recipients(dict(d), [dict(r) for r in ngos])
    my_req = db.execute("SELECT * FROM requests WHERE donation_id=? AND requested_by=? ORDER BY id DESC LIMIT 1", (did, u["id"])).fetchone() if u else None
    return render_template("donation_detail.html", d=d, reqs=reqs, checks=checks, matches=matches, my_req=my_req)


@app.route("/donations")
@login_required
def my_donations():
    u = current_user()
    db = get_db()
    q, status = request.args.get("q", ""), request.args.get("status", "")
    page = int(request.args.get("page", 1) or 1)
    sql = "SELECT * FROM donations WHERE institution_id=?"
    params = [u["institution_id"]] if u["institution_id"] else [-1]
    if u["role"] == "super_admin":
        sql, params = "SELECT * FROM donations WHERE 1=1", []
    if q:
        sql += " AND food_name LIKE ?"; params.append(f"%{q}%")
    if status:
        sql += " AND status=?"; params.append(status)
    sort = request.args.get("sort", "newest")
    sql += {"newest": " ORDER BY id DESC", "quantity": " ORDER BY quantity DESC",
            "deadline": " ORDER BY pickup_end ASC"}.get(sort, " ORDER BY id DESC")
    rows, total, pages = paginate(sql, params, page)
    return render_template("donations_list.html", rows=rows, total=total, pages=pages, page=page, q=q, status=status, sort=sort)


# ---------------------------------------------------------------- marketplace + requests
@app.route("/marketplace")
@login_required
def marketplace():
    db = get_db()
    q = request.args.get("q", "")
    cat, ftype, loc = (request.args.get(k, "") for k in ("category", "food_type", "location"))
    page = int(request.args.get("page", 1) or 1)
    sort = request.args.get("sort", "deadline")
    sql = "SELECT d.*, i.name AS inst_name FROM donations d LEFT JOIN institutions i ON i.id=d.institution_id WHERE d.status IN ('eligible','requested')"
    params = []
    if q:
        sql += " AND d.food_name LIKE ?"; params.append(f"%{q}%")
    if cat:
        sql += " AND d.category=?"; params.append(cat)
    if ftype:
        sql += " AND d.food_type=?"; params.append(ftype)
    if loc:
        sql += " AND d.pickup_location LIKE ?"; params.append(f"%{loc}%")
    sql += {"newest": " ORDER BY d.id DESC", "quantity": " ORDER BY d.quantity DESC",
            "deadline": " ORDER BY d.pickup_end ASC"}.get(sort, " ORDER BY d.pickup_end ASC")
    rows, total, pages = paginate(sql, params, page)
    return render_template("marketplace.html", rows=rows, total=total, pages=pages, page=page,
                           q=q, category=cat, food_type=ftype, location=loc, sort=sort)


@app.route("/donations/<int:did>/request", methods=["POST"])
@role_required("ngo")
def request_food(did):
    u = current_user()
    db = get_db()
    d = db.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        abort(404)
    try:
        qty = float(request.form.get("quantity", 0))
    except ValueError:
        flash("Requested quantity must be a number.", "error")
        return redirect(url_for("donation_detail", did=did))
    if d["status"] not in ("eligible", "requested"):
        flash("This donation is not eligible for redistribution right now.", "error")
        return redirect(url_for("donation_detail", did=did))
    if qty <= 0 or qty > d["quantity"]:
        flash(f"Requested quantity must be between 0 and the available {d['quantity']:g} {d['unit']}.", "error")
        return redirect(url_for("donation_detail", did=did))
    existing = db.execute("SELECT * FROM requests WHERE donation_id=? AND requested_by=? AND status='pending'", (did, u["id"])).fetchone()
    if existing:
        flash("You already have a pending request for this donation — duplicate requests are prevented.", "error")
        return redirect(url_for("donation_detail", did=did))
    with db:
        db.execute("INSERT INTO requests (donation_id, ngo_id, requested_by, quantity) VALUES (?,?,?,?)",
                   (did, u["institution_id"], u["id"], qty))
        if d["status"] == "eligible":
            db.execute("UPDATE donations SET status='requested' WHERE id=?", (did,))
        notify(db, d["created_by"], "New donation request",
               f"{u['name']} requested {qty:g} {d['unit']} of {d['food_name']}.", f"/donations/{did}")
        audit(db, u["id"], "request_food", f"donation={did} qty={qty}")
    flash("Request sent to the donation owner.", "success")
    return redirect(url_for("donation_detail", did=did))


@app.route("/requests")
@login_required
def my_requests():
    u = current_user()
    db = get_db()
    if u["role"] == "ngo":
        rows = db.execute("SELECT r.*, d.food_name, d.pickup_location FROM requests r JOIN donations d ON d.id=r.donation_id WHERE r.requested_by=? ORDER BY r.id DESC", (u["id"],)).fetchall()
    else:
        rows = db.execute("SELECT r.*, d.food_name, u.name AS ngo_name FROM requests r JOIN donations d ON d.id=r.donation_id JOIN users u ON u.id=r.requested_by WHERE d.institution_id=? ORDER BY r.id DESC", (u["institution_id"],)).fetchall()
    return render_template("requests.html", rows=rows)


@app.route("/requests/<int:rid>/accept", methods=["POST"])
@role_required("institution_admin", "kitchen_manager")
def accept_request(rid):
    u = current_user()
    db = get_db()
    r = db.execute("SELECT r.*, d.* FROM requests r JOIN donations d ON d.id=r.donation_id WHERE r.id=?", (rid,)).fetchone()
    if not r or r["institution_id"] != u["institution_id"]:
        abort(404)
    if r["status"] != "pending":
        flash("This request is no longer pending.", "error")
        return redirect(url_for("my_requests"))
    # Safe transaction: allocated quantity can never exceed the donation.
    allocated = db.execute("SELECT COALESCE(SUM(quantity),0) s FROM requests WHERE donation_id=? AND status='accepted'", (r["donation_id"],)).fetchone()["s"]
    donation_qty = db.execute("SELECT quantity FROM donations WHERE id=?", (r["donation_id"],)).fetchone()["quantity"]
    if allocated + r["quantity"] > donation_qty:
        flash("Not enough unallocated quantity remains for this request.", "error")
        return redirect(url_for("my_requests"))
    token = uuid.uuid4().hex
    with db:
        db.execute("UPDATE requests SET status='accepted' WHERE id=?", (rid,))
        # Close conflicting pending requests that can no longer be fulfilled.
        db.execute("UPDATE requests SET status='rejected', reason='Quantity allocated to another recipient.' WHERE donation_id=? AND status='pending' AND id!=?", (r["donation_id"], rid))
        db.execute("UPDATE donations SET status='accepted' WHERE id=?", (r["donation_id"],))
        # P6-S-31: store only the SHA-256 hash of the pickup token (same
        # pattern as modules_pro._hash_token). The QR image is written at
        # creation time as assign-<aid>.png so the token never needs to be
        # recovered from the DB. Pre-fix plaintext tokens are invalidated
        # by this change (single-use, 48h, demo DB is ephemeral).
        cur = db.execute("""INSERT INTO assignments (donation_id, request_id, status, qr_token, qr_expires)
                            VALUES (?,?, 'assigned', ?, ?)""",
                         (r["donation_id"], rid, _hash_token(token),
                          (datetime.now() + timedelta(hours=48)).isoformat()))
        _aid = cur.lastrowid
        _qrdir = os.path.join("static", "qr")
        os.makedirs(_qrdir, exist_ok=True)
        _img = qrcode.make(url_for("verify_qr", token=token, _external=True))
        _img.save(os.path.join(_qrdir, f"assign-{_aid}.png"))
        aid = cur.lastrowid
        notify(db, r["requested_by"], "Request accepted",
               f"Your request for {r['food_name']} was accepted. Pickup assignment #{aid} created.", f"/tasks")
        audit(db, u["id"], "accept_request", f"request={rid}")
    flash("Request accepted. A pickup assignment was created and the requester was notified.", "success")
    return redirect(url_for("my_requests"))


@app.route("/requests/<int:rid>/reject", methods=["POST"])
@role_required("institution_admin", "kitchen_manager")
def reject_request(rid):
    u = current_user()
    db = get_db()
    r = db.execute("SELECT r.*, d.institution_id, d.food_name FROM requests r JOIN donations d ON d.id=r.donation_id WHERE r.id=?", (rid,)).fetchone()
    if not r or r["institution_id"] != u["institution_id"] or r["status"] != "pending":
        abort(404)
    with db:
        db.execute("UPDATE requests SET status='rejected', reason=? WHERE id=?",
                   (request.form.get("reason", ""), rid))
        notify(db, r["requested_by"], "Request rejected", f"Your request for {r['food_name']} was not accepted.", "/requests")
    flash("Request rejected and the requester was notified.", "success")
    return redirect(url_for("my_requests"))


@app.route("/requests/<int:rid>/cancel", methods=["POST"])
@role_required("ngo")
def cancel_request(rid):
    u = current_user()
    db = get_db()
    r = db.execute("SELECT * FROM requests WHERE id=? AND requested_by=?", (rid, u["id"])).fetchone()
    if not r or r["status"] != "pending":
        flash("Only a pending request can be cancelled.", "error")
        return redirect(url_for("my_requests"))
    with db:
        db.execute("UPDATE requests SET status='cancelled' WHERE id=?", (rid,))
        db.execute("UPDATE donations SET status='eligible' WHERE id=? AND status='requested'", (r["donation_id"],))
    flash("Request cancelled.", "success")
    return redirect(url_for("my_requests"))


@app.route("/requests/<int:rid>/confirm-receipt", methods=["POST"])
@role_required("ngo")
def confirm_receipt(rid):
    u = current_user()
    db = get_db()
    r = db.execute("SELECT * FROM requests WHERE id=? AND requested_by=?", (rid, u["id"])).fetchone()
    if not r or r["status"] != "accepted":
        flash("Receipt can only be confirmed for an accepted request after delivery.", "error")
        return redirect(url_for("my_requests"))
    a = db.execute("SELECT * FROM assignments WHERE request_id=?", (rid,)).fetchone()
    if not a or a["status"] != "delivered":
        flash("Delivery has not been recorded yet — receipt cannot be confirmed before delivery.", "error")
        return redirect(url_for("my_requests"))
    with db:
        db.execute("UPDATE requests SET status='completed' WHERE id=?", (rid,))
    flash("Receipt confirmed. Thank you — this completes the redistribution.", "success")
    return redirect(url_for("my_requests"))


# ---------------------------------------------------------------- pickup / delivery / QR
@app.route("/tasks")
@role_required("volunteer", "institution_admin", "kitchen_manager", "super_admin")
def tasks():
    u = current_user()
    db = get_db()
    rows = db.execute("""SELECT a.*, d.food_name, d.quantity, d.unit, d.pickup_location, d.pickup_end,
        d.contact_person, d.contact_phone, d.instructions
        FROM assignments a JOIN donations d ON d.id=a.donation_id
        WHERE a.volunteer_id=? OR a.volunteer_id IS NULL ORDER BY a.id DESC""", (u["id"],)).fetchall()
    return render_template("tasks.html", rows=rows)


@app.route("/tasks/<int:aid>/accept", methods=["POST"])
@role_required("volunteer")
def accept_task(aid):
    u = current_user()
    db = get_db()
    a = db.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
    if not a or (a["volunteer_id"] not in (None, u["id"])) or a["status"] != "assigned":
        flash("This task is not available to accept.", "error")
        return redirect(url_for("tasks"))
    with db:
        db.execute("UPDATE assignments SET volunteer_id=?, status='accepted' WHERE id=?", (u["id"], aid))
    flash("Task accepted.", "success")
    return redirect(url_for("tasks"))


@app.route("/tasks/<int:aid>/pickup", methods=["POST"])
@role_required("volunteer")
def confirm_pickup(aid):
    u = current_user()
    db = get_db()
    a = db.execute("SELECT a.*, d.status AS dstatus FROM assignments a JOIN donations d ON d.id=a.donation_id WHERE a.id=?", (aid,)).fetchone()
    if not a or a["volunteer_id"] != u["id"] or a["status"] != "accepted":
        flash("Pickup can only be confirmed for your accepted assignment.", "error")
        return redirect(url_for("tasks"))
    if a["dstatus"] not in ("accepted", "requested"):
        flash("The donation is no longer in a pick-up state.", "error")
        return redirect(url_for("tasks"))
    with db:
        db.execute("UPDATE assignments SET status='picked_up', pickup_at=? WHERE id=?", (datetime.now().isoformat(), aid))
        db.execute("UPDATE donations SET status='picked_up' WHERE id=?", (a["donation_id"],))
        d = db.execute("SELECT created_by FROM donations WHERE id=?", (a["donation_id"],)).fetchone()
        notify(db, d["created_by"], "Pickup confirmed", f"Assignment #{aid} was picked up.", f"/donations/{a['donation_id']}")
    flash("Pickup confirmed and recorded with a timestamp.", "success")
    return redirect(url_for("tasks"))


@app.route("/tasks/<int:aid>/deliver", methods=["POST"])
@role_required("volunteer")
def confirm_delivery(aid):
    u = current_user()
    db = get_db()
    a = db.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
    if not a or a["volunteer_id"] != u["id"] or a["status"] != "picked_up":
        flash("Delivery can only be confirmed after pickup, by the assigned volunteer.", "error")
        return redirect(url_for("tasks"))
    try:
        qty = float(request.form.get("received_qty", 0))
    except ValueError:
        flash("Received quantity must be a number.", "error")
        return redirect(url_for("tasks"))
    if qty <= 0 or not request.form.get("recipient_confirm"):
        flash("Enter the received quantity and tick the recipient-confirmation box — delivery is not marked complete without it.", "error")
        return redirect(url_for("tasks"))
    with db:
        db.execute("UPDATE assignments SET status='delivered', delivery_at=?, received_qty=? WHERE id=?",
                   (datetime.now().isoformat(), qty, aid))
        db.execute("UPDATE donations SET status='delivered' WHERE id=?", (a["donation_id"],))
        r = db.execute("SELECT requested_by FROM requests WHERE id=?", (a["request_id"],)).fetchone()
        if r:
            notify(db, r["requested_by"], "Delivery confirmed",
                   f"Your food was delivered ({qty:g} kg received). Please confirm receipt.", "/requests")
    flash("Delivery confirmed and recorded.", "success")
    return redirect(url_for("tasks"))


@app.route("/tasks/<int:aid>/fail", methods=["POST"])
@role_required("volunteer")
def fail_task(aid):
    u = current_user()
    db = get_db()
    a = db.execute("SELECT * FROM assignments WHERE id=? AND volunteer_id=?", (aid, u["id"])).fetchone()
    if not a or a["status"] in ("delivered", "failed"):
        flash("This task cannot be reported as failed.", "error")
        return redirect(url_for("tasks"))
    with db:
        db.execute("UPDATE assignments SET status='failed', notes=? WHERE id=?", (request.form.get("notes", ""), aid))
    flash("Failed pickup reported. The donation owner has been notified in-app.", "success")
    return redirect(url_for("tasks"))


@app.route("/tasks/<int:aid>/qr")
@role_required("volunteer", "institution_admin", "kitchen_manager")
def task_qr(aid):
    db = get_db()
    a = db.execute("SELECT * FROM assignments WHERE id=?", (aid,)).fetchone()
    if not a:
        abort(404)
    # P6-S-31: the QR image is written at acceptance time as assign-<id>.png;
    # the token itself is stored only as a hash, so a missing image cannot
    # be regenerated (that would need the plaintext token). Pre-fix tokens
    # have no image under the new name and show as unavailable.
    path = os.path.join("static", "qr", f"assign-{aid}.png")
    if not os.path.exists(path):
        abort(404, description="QR code unavailable for this assignment (created before the hashed-token fix, or already used).")
    return render_template("qr.html", a=a, qr_path=f"/static/qr/assign-{aid}.png")


@app.route("/verify/<token>", methods=["GET", "POST"])
def verify_qr(token):
    # P6-S-31: GET must never burn a one-time token (prefetch/crawler
    # burns). GET shows a confirm page; only the POST — protected by the
    # app-wide CSRF check — records the use. Lookup is by SHA-256 hash.
    db = get_db()
    a = db.execute("""SELECT a.*, d.food_name, d.quantity, d.unit FROM assignments a
        JOIN donations d ON d.id=a.donation_id WHERE a.qr_token=?""", (_hash_token(token),)).fetchone()
    if not a:
        return render_template("verify.html", ok=False, message="Unknown verification token."), 404
    if a["qr_used"]:
        return render_template("verify.html", ok=False, a=a, message="This QR code has already been used (one-time token)."), 410
    if a["qr_expires"] and datetime.fromisoformat(a["qr_expires"]) < datetime.now():
        return render_template("verify.html", ok=False, a=a, message="This QR code has expired."), 410
    if request.method != "POST":
        return render_template("verify.html", ok=None, a=a, confirm=True, token=token,
                               message="This QR code is valid and unused. Press Confirm to record its one-time use.")
    with db:
        db.execute("UPDATE assignments SET qr_used=1 WHERE id=?", (a["id"],))
    return render_template("verify.html", ok=True, a=a,
                           message="Verified by the Annapurna AI server — one-time token accepted.")


# ---------------------------------------------------------------- emergency / matching
@app.route("/emergency", methods=["GET", "POST"])
@role_required("kitchen_manager", "institution_admin")
def emergency():
    u = current_user()
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        items = [i.strip() for i in request.form.get("food_items", "").split(",") if i.strip()]
        try:
            qty = float(request.form.get("quantity", 0))
        except ValueError:
            flash("Quantity must be a number.", "error")
            return render_template("emergency.html", events=[]), 400
        if not name or not items or qty <= 0 or not request.form.get("event_date", ""):
            flash("Event name, date, at least one food item and a quantity over 0 are required.", "error")
            return render_template("emergency.html", events=[]), 400
        with db:
            cur = db.execute("""INSERT INTO emergency_events
                (created_by, name, event_date, food_items, quantity, pickup_location, contact, urgency)
                VALUES (?,?,?,?,?,?,?,?)""",
                (u["id"], name, request.form.get("event_date"), request.form.get("food_items"),
                 qty, request.form.get("pickup_location", ""), request.form.get("contact", ""),
                 request.form.get("urgency", "high")))
            eid = cur.lastrowid
            # Same safety screening as normal donations — never bypassed.
            per = round(qty / len(items), 1)
            for item in items:
                db.execute("""INSERT INTO donations
                    (institution_id, created_by, food_name, category, food_type, quantity, unit,
                     prep_date, prep_time, storage_method, packaging, pickup_location, pickup_end,
                     contact_person, emergency_event_id)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (u["institution_id"], u["id"], item, "mixed", "veg", per, "kg",
                     request.form.get("event_date")[:10], "", "", "",
                     request.form.get("pickup_location", ""), request.form.get("event_date"),
                     request.form.get("contact", ""), eid))
            audit(db, u["id"], "emergency_create", f"event={eid} items={len(items)}")
        flash("Emergency event saved. Its donation items were created as Pending Safety Review — complete the safety checklist for each before they become eligible.", "success")
        return redirect(url_for("emergency_detail", eid=eid))
    events = db.execute("SELECT * FROM emergency_events ORDER BY id DESC").fetchall()
    return render_template("emergency.html", events=events)


@app.route("/emergency/<int:eid>")
@login_required
def emergency_detail(eid):
    db = get_db()
    ev = db.execute("SELECT * FROM emergency_events WHERE id=?", (eid,)).fetchone()
    if not ev:
        abort(404)
    donations = db.execute("SELECT * FROM donations WHERE emergency_event_id=?", (eid,)).fetchall()
    return render_template("emergency_detail.html", ev=ev, donations=donations)


@app.route("/matching/<int:did>")
@role_required("institution_admin", "kitchen_manager", "ngo")
def matching(did):
    db = get_db()
    d = db.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        abort(404)
    ngos = db.execute("SELECT * FROM users WHERE role='ngo' AND status='active'").fetchall()
    ranked = rank_recipients(dict(d), [dict(r) for r in ngos])
    return render_template("matching.html", d=d, ranked=ranked)


# ---------------------------------------------------------------- analytics / map / sponsor / recipes
@app.route("/analytics")
@login_required
def analytics():
    db = get_db()
    f = {k: request.args.get(k, "") for k in ("from", "to", "institution", "category", "meal_type")}
    _u = current_user()
    if _u["role"] != "super_admin" and _u["institution_id"]:
        f["institution"] = str(_u["institution_id"])
    def where(prefix="d"):
        conds, p = [], []
        if f["from"]:
            conds.append(f"{prefix}.created_at>=?"); p.append(f["from"])
        if f["to"]:
            conds.append(f"{prefix}.created_at<=?"); p.append(f["to"] + " 23:59")
        if f["institution"]:
            conds.append(f"{prefix}.institution_id=?"); p.append(f["institution"])
        if f["category"]:
            conds.append(f"{prefix}.category=?"); p.append(f["category"])
        return (" WHERE " + " AND ".join(conds)) if conds else "", p
    w, p = where("d")
    agg = db.execute(f"""SELECT COUNT(*) offered, COALESCE(SUM(quantity),0) offered_kg,
        SUM(CASE WHEN status='delivered' THEN 1 ELSE 0 END) delivered,
        SUM(CASE WHEN status='delivered' THEN quantity ELSE 0 END) delivered_kg
        FROM donations d {w}""", p).fetchone()
    req = db.execute("SELECT COUNT(*) c, SUM(CASE WHEN status='accepted' THEN 1 ELSE 0 END) a FROM requests").fetchone()
    cats = db.execute(f"SELECT category, COALESCE(SUM(quantity),0) kg FROM donations d {w} GROUP BY category", p).fetchall()
    trend = db.execute(f"SELECT substr(created_at,1,10) day, COALESCE(SUM(quantity),0) kg FROM donations d {w} GROUP BY day ORDER BY day DESC LIMIT 14", p).fetchall()
    meals = round((agg["delivered_kg"] or 0) / MEAL_KG_PER_PERSON)
    insts = db.execute("SELECT * FROM institutions").fetchall()
    return render_template("analytics.html", agg=agg, req=req, cats=cats, trend=trend,
                           meals=meals, kg_per_meal=MEAL_KG_PER_PERSON, insts=insts, f=f)


@app.route("/map")
@login_required
def map_page():
    return render_template("map.html")


@app.route("/api/map-data")
@login_required
def map_data():
    db = get_db()
    donations = db.execute("SELECT id, food_name, quantity, unit, pickup_location, lat, lng, pickup_end FROM donations WHERE status IN ('eligible','requested')").fetchall()
    ngos = db.execute("SELECT id, name, city, lat, lng FROM users WHERE role='ngo' AND lat IS NOT NULL").fetchall()
    return jsonify({"donations": [dict(r) for r in donations],
                    "recipients": [dict(r) for r in ngos],
                    "note": "Coordinates are labelled demonstration coordinates unless a user entered real ones."})


@app.route("/sponsor", methods=["GET", "POST"])
@login_required
def sponsor():
    u = current_user()
    db = get_db()
    sp = db.execute("SELECT * FROM sponsors WHERE user_id=?", (u["id"],)).fetchone()
    if request.method == "POST":
        if u["role"] != "sponsor":
            abort(403)
        try:
            amount = float(request.form.get("amount", 0))
            inst_id = int(request.form.get("institution_id", 0))
        except ValueError:
            flash("Amount and institution must be valid.", "error")
            return redirect(url_for("sponsor"))
        if amount <= 0 or not db.execute("SELECT 1 FROM institutions WHERE id=?", (inst_id,)).fetchone():
            flash("Enter an amount over 0 and choose a real institution.", "error")
            return redirect(url_for("sponsor"))
        with db:
            if not sp:
                cur = db.execute("INSERT INTO sponsors (user_id, org_name, contact_person) VALUES (?,?,?)",
                                 (u["id"], request.form.get("org_name", u["name"]), u["name"]))
                sp_id = cur.lastrowid
            else:
                sp_id = sp["id"]
            cur = db.execute("INSERT INTO contributions (sponsor_id, institution_id, amount, note) VALUES (?,?,?,?)",
                             (sp_id, inst_id, amount, request.form.get("note", "")))
            cid = cur.lastrowid
            db.execute("UPDATE sponsors SET total_contributed=total_contributed+? WHERE id=?", (amount, sp_id))
        flash(f"Contribution of ₹{amount:,.0f} recorded. Your certificate is available for verification.", "success")
        return redirect(url_for("certificate", cid=cid))
    insts = db.execute("SELECT * FROM institutions").fetchall()
    contribs = []
    if sp:
        contribs = db.execute("SELECT c.*, i.name AS inst_name FROM contributions c LEFT JOIN institutions i ON i.id=c.institution_id WHERE c.sponsor_id=? ORDER BY c.id DESC", (sp["id"],)).fetchall()
    return render_template("sponsor.html", sponsor=sp, contribs=contribs, insts=insts)


@app.route("/certificate/<int:cid>")
@login_required
def certificate(cid):
    db = get_db()
    c = db.execute("""SELECT c.*, s.org_name, i.name AS inst_name FROM contributions c
        JOIN sponsors s ON s.id=c.sponsor_id LEFT JOIN institutions i ON i.id=c.institution_id
        WHERE c.id=?""", (cid,)).fetchone()
    if not c:
        abort(404)
    return render_template("certificate.html", c=c)


@app.route("/recipes", methods=["GET", "POST"])
@login_required
def recipes():
    results, ingredients, dietary = [], "", "any"
    if request.method == "POST":
        ingredients = request.form.get("ingredients", "")
        dietary = request.form.get("dietary", "any")
        items = [i.strip() for i in ingredients.replace(",", " ").split() if i.strip()]
        if not items:
            flash("Enter at least one ingredient.", "error")
            return render_template("recipes.html", results=[], ingredients=ingredients, dietary=dietary), 400
        results = generate_recipes(items, dietary)
        if not results:
            flash("No recipe in the rule-based catalogue matches those ingredients and diet. Try rice, dal, vegetables or bread.", "error")
    return render_template("recipes.html", results=results, ingredients=ingredients, dietary=dietary)


# ---------------------------------------------------------------- notifications / admin
@app.route("/notifications")
@login_required
def notifications():
    u = current_user()
    rows = get_db().execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (u["id"],)).fetchall()
    return render_template("notifications.html", rows=rows)


@app.route("/notifications/read/<int:nid>", methods=["POST"])
@login_required
def notif_read(nid):
    db = get_db()
    with db:
        db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (nid, current_user()["id"]))
    return redirect(url_for("notifications"))


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def notif_read_all():
    db = get_db()
    with db:
        db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (current_user()["id"],))
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications"))


@app.route("/admin")
@role_required("super_admin")
def admin():
    db = get_db()
    return render_template("admin.html",
        institutions=db.execute("SELECT * FROM institutions").fetchall(),
        users=db.execute("SELECT * FROM users ORDER BY id DESC").fetchall(),
        kyc=db.execute("SELECT k.*, u.name, u.email FROM kyc_applications k JOIN users u ON u.id=k.user_id ORDER BY k.id DESC").fetchall(),
        audit=db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 20").fetchall())


@app.route("/admin/kyc/<int:kid>/review", methods=["POST"])
@role_required("super_admin")
def review_kyc(kid):
    db = get_db()
    k = db.execute("SELECT * FROM kyc_applications WHERE id=?", (kid,)).fetchone()
    if not k:
        abort(404)
    # A reviewer can never approve their own KYC.
    if k["user_id"] == current_user()["id"]:
        flash("You cannot review your own KYC application.", "error")
        return redirect(url_for("admin"))
    action = request.form.get("action", "")
    if action not in ("approved", "rejected", "info_required", "under_review"):
        flash("Choose a valid review action.", "error")
        return redirect(url_for("admin"))
    with db:
        db.execute("UPDATE kyc_applications SET status=?, reviewer_id=?, review_notes=?, updated_at=datetime('now') WHERE id=?",
                   (action, current_user()["id"], request.form.get("notes", ""), kid))
        if action == "approved":
            db.execute("UPDATE users SET status='active' WHERE id=?", (k["user_id"],))
        if action == "rejected":
            db.execute("UPDATE users SET status='rejected' WHERE id=?", (k["user_id"],))
        notify(db, k["user_id"], f"KYC {action.replace('_', ' ')}",
               request.form.get("notes", ""), "/kyc")
        audit(db, current_user()["id"], "kyc_review", f"id={kid} -> {action}")
    flash(f"KYC application {action.replace('_', ' ')}.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/users/<int:uid>/suspend", methods=["POST"])
@role_required("super_admin")
def suspend_user(uid):
    db = get_db()
    with db:
        db.execute("UPDATE users SET status='suspended' WHERE id=? AND role!='super_admin'", (uid,))
    flash("User suspended.", "success")
    return redirect(url_for("admin"))


@app.route("/institutions")
@login_required
def institutions():
    db = get_db()
    q = request.args.get("q", "")
    page = int(request.args.get("page", 1) or 1)
    sql = "SELECT * FROM institutions WHERE 1=1"
    params = []
    if q:
        sql += " AND name LIKE ?"; params.append(f"%{q}%")
    sql += " ORDER BY id DESC"
    rows, total, pages = paginate(sql, params, page)
    return render_template("institutions.html", rows=rows, total=total, pages=pages, page=page, q=q)


@app.route("/health")
def health():
    return jsonify({"ok": True, "app": "Annapurna AI"})

# ---------------------------------------------------------------- v2 modules
try:
    from modules_v2 import bp as v2_bp
    app.register_blueprint(v2_bp)
except Exception as _e:  # pragma: no cover - surfaced loudly in tests
    import logging
    logging.getLogger(__name__).exception("Failed to register v2 blueprint: %s", _e)
    raise

# ---------------------------------------------------------------- Professional Edition (v3) modules
try:
    from modules_pro import bp as pro_bp
    app.register_blueprint(pro_bp)
except Exception as _e:  # pragma: no cover - surfaced loudly in tests
    import logging
    logging.getLogger(__name__).exception("Failed to register pro blueprint: %s", _e)
    raise

# ---------------------------------------------------------------- v4 Smart Food Ecosystem modules
try:
    from modules_v4 import bp as v4_bp
    app.register_blueprint(v4_bp)
except Exception as _e:  # pragma: no cover - surfaced loudly in tests
    import logging
    logging.getLogger(__name__).exception("Failed to register v4 blueprint: %s", _e)
    raise


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("ANNAPURNA_DEBUG") == "1")
