"""Annapurna AI Pro v4 — Smart Food Ecosystem modules, Blueprint `v4`.

Additive only: preserves every v1/v2/v3 route, table and record.
Save Food. Share Hope. Build a Hunger-Free Future.
External services (Razorpay, Twilio, Firebase, Google Maps, recognition
weights) follow the honest pattern: real interface + configuration state,
never claimed working until credentials are supplied and tested.
"""
import json
import math
import os
from datetime import datetime, timedelta
from functools import wraps

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.utils import secure_filename

from database import audit, get_db, notify
from modules_pro import cu, login_req, role_req, notify_event, MANAGER_ROLES, ADMIN_ROLES
import config as app_config

bp = Blueprint("v4", __name__)
MEAL_KG = 0.45          # documented assumption, shown wherever used
CO2_PER_KG_FOOD = 2.5   # kg CO2e per kg food waste avoided — labelled estimate


@bp.after_app_request
def _security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(self), microphone=(self), camera=(self)")
    return resp


def _f(name, default=""):
    return (request.form.get(name) or default).strip()


def _num(name, default=0.0):
    try:
        return float(request.form.get(name) or default)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ hub
@bp.route("/v4")
@login_req
def hub():
    u, db = cu(), get_db()
    counts = {
        "fridges": db.execute("SELECT COUNT(*) c FROM community_fridges WHERE status='active'").fetchone()["c"],
        "events": db.execute("SELECT COUNT(*) c FROM food_rescue_events WHERE status IN ('planned','assigned')").fetchone()["c"],
        "emergency_open": db.execute("SELECT COUNT(*) c FROM emergency_food_requests WHERE status='open'").fetchone()["c"],
        "tickets_open": db.execute("SELECT COUNT(*) c FROM support_tickets WHERE status IN ('open','in_progress')").fetchone()["c"],
        "eligible": db.execute("SELECT COUNT(*) c FROM donations WHERE status IN ('eligible','requested')").fetchone()["c"],
    }
    return render_template("v4/hub.html", title="Annapurna AI Pro v4", counts=counts,
                           configured=app_config.CONFIGURED)


@bp.route("/v4/offline")
def offline():
    return render_template("v4/offline.html", title="Offline")


# ------------------------------------------------------------------ spoilage risk
def spoilage_risk(d, now=None):
    """Conservative rule-based spoilage risk. NEVER declares food safe:
    the lowest band is 'lower risk — still requires safety screening'."""
    now = now or datetime.now()
    score, reasons = 0, []
    d = dict(d)  # sqlite3.Row has no .get(); Phase 3 fix
    if not d.get("prep_date") or not d.get("prep_time"):
        age_h = None
        score += 20; reasons.append("preparation time unknown — age cannot be verified")
    else:
        try:
            prep = datetime.fromisoformat(f"{d['prep_date']}T{d['prep_time']}")
            age_h = (now - prep).total_seconds() / 3600
        except (ValueError, TypeError):
            age_h = None
            score += 20; reasons.append("preparation time unknown — age cannot be verified")
    if age_h is not None:
        if age_h > 24:
            score += 40; reasons.append(f"prepared {age_h:.0f}h ago")
        elif age_h > 8:
            score += 25; reasons.append(f"prepared {age_h:.0f}h ago")
        elif age_h > 4:
            score += 12; reasons.append(f"prepared {age_h:.0f}h ago")
    storage = (d["storage_method"] or "").lower()
    temp = d["temperature"]
    if "room" in storage or "ambient" in storage:
        score += 25; reasons.append("room-temperature storage")
    if temp is not None:
        if "hot" in storage and temp < 60:
            score += 25; reasons.append(f"hot holding at {temp}°C, below 60°C guidance")
        if ("cold" in storage or "fridge" in storage or "refriger" in storage) and temp > 5:
            score += 25; reasons.append(f"cold storage at {temp}°C, above 5°C guidance")
    if (d["category"] or "").lower() in ("dairy", "non-veg", "meat", "seafood"):
        score += 15; reasons.append("high-risk food category")
    try:
        end = datetime.fromisoformat(str(d["pickup_end"]).replace(" ", "T"))
        if end < now:
            score += 50; reasons.append("pickup deadline has passed")
        elif (end - now).total_seconds() < 2 * 3600:
            score += 15; reasons.append("pickup deadline within 2 hours")
    except (ValueError, TypeError):
        pass
    score = min(score, 100)
    band = "high" if score >= 50 else "medium" if score >= 25 else "lower"
    return {"score": score, "band": band, "reasons": reasons or ["no risk factors recorded"],
            "note": "Risk estimate only — it never certifies food as safe. The safety checklist and human inspection decide."}


@bp.route("/v4/spoilage")
@login_req
def spoilage():
    db = get_db()
    rows = []
    for d in db.execute("""SELECT * FROM donations WHERE status IN
            ('pending_safety','eligible','requested','accepted','info_needed','on_hold')
            ORDER BY datetime(pickup_end) ASC LIMIT 50""").fetchall():
        r = dict(d); r["risk"] = spoilage_risk(d); rows.append(r)
    rows.sort(key=lambda r: -r["risk"]["score"])
    return render_template("v4/spoilage.html", title="Spoilage Risk", rows=rows)


@bp.route("/v4/donations/<int:did>/temperature", methods=["POST"])
@role_req(*MANAGER_ROLES)
def donation_temperature(did):
    u, db = cu(), get_db()
    temp = _num("temperature", None)
    if temp is None or temp < -30 or temp > 100:
        flash("Enter a valid temperature between -30 and 100 °C.", "error")
        return redirect(url_for("v4.spoilage"))
    _d = db.execute("SELECT institution_id FROM donations WHERE id=?", (did,)).fetchone()
    if not _d:
        abort(404)
    if u["role"] != "super_admin" and _d["institution_id"] != u["institution_id"]:
        abort(404)
    with db:
        db.execute("INSERT INTO donation_temp_logs (donation_id, temperature, recorded_by) VALUES (?,?,?)",
                   (did, temp, u["id"]))
        db.execute("UPDATE donations SET temperature=? WHERE id=?", (temp, did))
        audit(db, u["id"], "donation_temp_log", f"donation={did} temp={temp}")
    flash(f"Temperature {temp:g}°C logged for donation #{did}.", "success")
    return redirect(url_for("v4.spoilage"))


# ------------------------------------------------------------------ route optimization
def _haversine(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def optimize_route(start_lat, start_lng, stops):
    """Nearest-neighbour ordering. Stops need lat/lng; returns ordered
    stops with leg distances and the total. Straight-line distance —
    labelled as such; the directions link gives road routing."""
    remaining = [s for s in stops if s.get("lat") is not None and s.get("lng") is not None]
    ordered, lat, lng, total = [], start_lat, start_lng, 0.0
    while remaining:
        nxt = min(remaining, key=lambda s: _haversine(lat, lng, s["lat"], s["lng"]))
        leg = _haversine(lat, lng, nxt["lat"], nxt["lng"])
        nxt = dict(nxt); nxt["leg_km"] = round(leg, 2)
        total += leg; ordered.append(nxt); remaining.remove(
            next(s for s in remaining if s["id"] == nxt["id"]))
        lat, lng = nxt["lat"], nxt["lng"]
    return ordered, round(total, 2)


@bp.route("/v4/route")
@login_req
def route():
    u, db = cu(), get_db()
    try:
        start_lat = float(request.args.get("lat") or u["lat"] or 18.5204)
        start_lng = float(request.args.get("lng") or u["lng"] or 73.8567)
    except ValueError:
        start_lat, start_lng = 18.5204, 73.8567
    stops = [dict(d) for d in db.execute("""SELECT id, food_name AS label, pickup_location,
            lat, lng, pickup_end, quantity, unit FROM donations
            WHERE status IN ('eligible','requested','accepted')
            ORDER BY datetime(pickup_end) ASC LIMIT 12""").fetchall()]
    ordered, total = optimize_route(start_lat, start_lng, stops)
    waypoints = "/".join(f"{s['lat']},{s['lng']}" for s in ordered)
    directions = (f"https://www.google.com/maps/dir/{start_lat},{start_lng}/{waypoints}"
                  if ordered else "")
    return render_template("v4/route.html", title="Route Optimization", stops=ordered,
                           total_km=total, directions=directions,
                           start_lat=start_lat, start_lng=start_lng)


# ------------------------------------------------------------------ heatmap + waste analytics
@bp.route("/v4/heatmap")
@login_req
def heatmap():
    db = get_db()
    points = []
    for d in db.execute("""SELECT food_name, quantity, lat, lng, pickup_location FROM donations
            WHERE status IN ('eligible','requested') AND lat IS NOT NULL""").fetchall():
        points.append({"label": f"{d['food_name']} ({d['quantity']:g} kg)", "lat": d["lat"],
                       "lng": d["lng"], "kind": "food", "weight": min(float(d["quantity"]), 100)})
    for n in db.execute("""SELECT u.name, u.lat, u.lng FROM users u JOIN institutions i ON i.id=u.institution_id
            WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'
            AND u.lat IS NOT NULL""").fetchall():
        points.append({"label": n["name"], "lat": n["lat"], "lng": n["lng"], "kind": "ngo", "weight": 30})
    for f in db.execute("SELECT name, lat, lng FROM community_fridges WHERE status='active' AND lat IS NOT NULL").fetchall():
        points.append({"label": f["name"], "lat": f["lat"], "lng": f["lng"], "kind": "fridge", "weight": 30})
    return render_template("v4/heatmap.html", title="Food Availability Heatmap",
                           points_json=json.dumps(points), count=len(points))


@bp.route("/v4/waste-analytics")
@login_req
def waste_analytics():
    db = get_db()
    by_cat = db.execute("""SELECT category, ROUND(SUM(kg),1) kg FROM waste_records
                           GROUP BY category ORDER BY kg DESC""").fetchall()
    expired = db.execute("""SELECT COUNT(*) c, COALESCE(ROUND(SUM(quantity),1),0) kg
                            FROM donations WHERE status='expired'""").fetchone()
    delivered = db.execute("""SELECT COUNT(*) c, COALESCE(ROUND(SUM(quantity),1),0) kg
                              FROM donations WHERE status='delivered'""").fetchone()
    eligible_kg = db.execute("""SELECT COALESCE(ROUND(SUM(quantity),1),0) kg FROM donations
                                WHERE status IN ('eligible','requested')""").fetchone()["kg"]
    open_requests = db.execute("SELECT COUNT(*) c FROM requests WHERE status='pending'").fetchone()["c"]
    recs = []
    if by_cat:
        recs.append(f"Biggest recorded waste category is '{by_cat[0]['category']}' ({by_cat[0]['kg']} kg) — review preparation quantities there first.")
    if expired["c"]:
        recs.append(f"{expired['c']} donation(s) ({expired['kg']} kg) expired uncollected — use Rescue Before Expiry alerts earlier.")
    if eligible_kg and not open_requests:
        recs.append(f"{eligible_kg} kg is eligible with no pending NGO requests — alert verified NGOs from the Rescue page.")
    if not recs:
        recs.append("No waste pattern stands out in the recorded data yet — keep recording waste and donations so recommendations stay evidence-based.")
    return render_template("v4/waste_analytics.html", title="Food Waste Analytics",
                           by_cat=by_cat, expired=expired, delivered=delivered,
                           eligible_kg=eligible_kg, open_requests=open_requests, recs=recs)


# ------------------------------------------------------------------ impact + rewards
def impact_totals(db):
    delivered = db.execute("""SELECT COUNT(*) c, COALESCE(SUM(quantity),0) kg FROM donations
                              WHERE status='delivered'""").fetchone()
    kg = round(float(delivered["kg"]), 1)
    return {
        "delivered_donations": delivered["c"], "kg_rescued": kg,
        "meals_estimate": int(kg / MEAL_KG) if kg else 0,
        "co2e_estimate_kg": round(kg * CO2_PER_KG_FOOD, 1),
        "active_donors": db.execute("SELECT COUNT(DISTINCT created_by) c FROM donations").fetchone()["c"],
        "verified_ngos": db.execute("""SELECT COUNT(*) c FROM users u JOIN institutions i ON i.id=u.institution_id
            WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'""").fetchone()["c"],
        "volunteers": db.execute("SELECT COUNT(*) c FROM users WHERE role='volunteer' AND status='active'").fetchone()["c"],
        "expired_kg": round(float(db.execute(
            "SELECT COALESCE(SUM(quantity),0) kg FROM donations WHERE status='expired'").fetchone()["kg"]), 1),
    }


@bp.route("/v4/impact")
@login_req
def impact():
    return render_template("v4/impact.html", title="Environmental Impact",
                           t=impact_totals(get_db()), meal_kg=MEAL_KG, co2_factor=CO2_PER_KG_FOOD)


def reward_points(db):
    """Points only from verified outcomes: delivered donations (donor)
    and completed assignments (volunteer). No self-reported points."""
    rows = {}
    for r in db.execute("""SELECT created_by uid, COUNT(*) c, COALESCE(SUM(quantity),0) kg
                           FROM donations WHERE status='delivered' GROUP BY created_by""").fetchall():
        rows[r["uid"]] = {"points": int(r["c"] * 50 + r["kg"]), "delivered": r["c"], "kg": round(r["kg"], 1)}
    for r in db.execute("""SELECT volunteer_id uid, COUNT(*) c FROM assignments
                           WHERE status='delivered' GROUP BY volunteer_id""").fetchall():
        e = rows.setdefault(r["uid"], {"points": 0, "delivered": 0, "kg": 0})
        e["points"] += r["c"] * 40; e["deliveries"] = r["c"]
    out = []
    for uid, e in rows.items():
        u = db.execute("SELECT name, role FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            continue
        e.update({"user_id": uid, "name": u["name"], "role": u["role"]})
        e["badge"] = ("Food Rescue Champion" if e["points"] >= 500 else
                      "Hunger Hero" if e["points"] >= 200 else
                      "Community Helper" if e["points"] >= 50 else "Getting Started")
        out.append(e)
    return sorted(out, key=lambda x: -x["points"])


@bp.route("/v4/rewards")
@login_req
def rewards():
    u, db = cu(), get_db()
    board = reward_points(db)
    mine = next((r for r in board if r["user_id"] == u["id"]), None)
    return render_template("v4/rewards.html", title="Rewards & Leaderboard",
                           board=board[:20], mine=mine)


# ------------------------------------------------------------------ community fridges
@bp.route("/v4/fridges", methods=["GET", "POST"])
@login_req
def fridges():
    u, db = cu(), get_db()
    if request.method == "POST":
        if u["role"] not in MANAGER_ROLES:
            abort(403)
        name, location = _f("name"), _f("location")
        if not name or not location:
            flash("Fridge name and location are required.", "error")
        else:
            with db:
                cur = db.execute("""INSERT INTO community_fridges
                    (name, location, lat, lng, capacity_kg, managed_by, institution_id)
                    VALUES (?,?,?,?,?,?,?)""",
                    (name, location, _num("lat", None), _num("lng", None),
                     _num("capacity_kg", 50) or 50, u["id"], u["institution_id"]))
                audit(db, u["id"], "fridge_create", f"fridge={cur.lastrowid} {name}")
            flash(f"Community fridge '{name}' registered.", "success")
        return redirect(url_for("v4.fridges"))
    rows = []
    for f in db.execute("SELECT * FROM community_fridges ORDER BY id DESC").fetchall():
        r = dict(f)
        r["deposited_kg"] = round(float(db.execute(
            "SELECT COALESCE(SUM(quantity),0) kg FROM fridge_records WHERE fridge_id=? AND kind='deposit'",
            (f["id"],)).fetchone()["kg"]), 1)
        r["collected_kg"] = round(float(db.execute(
            "SELECT COALESCE(SUM(quantity),0) kg FROM fridge_records WHERE fridge_id=? AND kind='collect'",
            (f["id"],)).fetchone()["kg"]), 1)
        t = db.execute("""SELECT temperature, created_at FROM fridge_temp_logs
                          WHERE fridge_id=? ORDER BY id DESC LIMIT 1""", (f["id"],)).fetchone()
        r["last_temp"] = t["temperature"] if t else None
        r["temp_alert"] = t is not None and t["temperature"] > 5
        rows.append(r)
    expiring = db.execute("""SELECT r.*, f.name AS fridge_name FROM fridge_records r
        JOIN community_fridges f ON f.id=r.fridge_id
        WHERE r.kind='deposit' AND r.expiry_date IS NOT NULL
          AND date(r.expiry_date) <= date('now','localtime','+2 days')
        ORDER BY date(r.expiry_date) ASC LIMIT 20""").fetchall()
    return render_template("v4/fridges.html", title="Community Food Fridges", rows=rows,
                           expiring=expiring, can_manage=u["role"] in MANAGER_ROLES)


@bp.route("/v4/fridges/<int:fid>/record", methods=["POST"])
@login_req
def fridge_record(fid):
    u, db = cu(), get_db()
    f = db.execute("SELECT * FROM community_fridges WHERE id=?", (fid,)).fetchone()
    if not f:
        abort(404)
    kind, food = _f("kind"), _f("food_name")
    qty = _num("quantity", None)
    if kind not in ("deposit", "collect") or not food or qty is None or qty <= 0:
        flash("Choose deposit/collect, food name and a quantity above 0.", "error")
        return redirect(url_for("v4.fridges"))
    if kind == "deposit" and _f("expiry_date") and _f("expiry_date") < datetime.now().strftime("%Y-%m-%d"):
        flash("Expired food must not be deposited in a community fridge.", "error")
        return redirect(url_for("v4.fridges"))
    with db:
        db.execute("""INSERT INTO fridge_records (fridge_id, user_id, kind, food_name, quantity, unit, expiry_date)
                      VALUES (?,?,?,?,?,?,?)""",
                   (fid, u["id"], kind, food, qty, _f("unit", "kg") or "kg", _f("expiry_date") or None))
        audit(db, u["id"], f"fridge_{kind}", f"fridge={fid} food={food} qty={qty}")
    flash(f"{kind.title()} recorded at {f['name']}: {food} ({qty:g}).", "success")
    return redirect(url_for("v4.fridges"))


@bp.route("/v4/fridges/<int:fid>/temperature", methods=["POST"])
@role_req(*MANAGER_ROLES)
def fridge_temperature(fid):
    u, db = cu(), get_db()
    temp = _num("temperature", None)
    if temp is None or temp < -30 or temp > 60:
        flash("Enter a valid fridge temperature.", "error")
        return redirect(url_for("v4.fridges"))
    with db:
        db.execute("INSERT INTO fridge_temp_logs (fridge_id, temperature, recorded_by) VALUES (?,?,?)",
                   (fid, temp, u["id"]))
        audit(db, u["id"], "fridge_temp_log", f"fridge={fid} temp={temp}")
    flash(f"Fridge temperature {temp:g}°C logged" + (" — above 5°C, check the fridge!" if temp > 5 else "."), "success")
    return redirect(url_for("v4.fridges"))


# ------------------------------------------------------------------ rescue events
@bp.route("/v4/events", methods=["GET", "POST"])
@login_req
def events():
    u, db = cu(), get_db()
    if request.method == "POST":
        name, etype, edate, loc = _f("name"), _f("event_type", "other"), _f("event_date"), _f("location")
        if not name or not edate or not loc or etype not in (
                "wedding", "birthday", "corporate", "college", "conference", "community", "other"):
            flash("Event name, type, date and location are required.", "error")
        else:
            with db:
                cur = db.execute("""INSERT INTO food_rescue_events
                    (name, event_type, event_date, location, estimated_kg, contact_person, contact_phone, created_by)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (name, etype, edate, loc, _num("estimated_kg", 0) or 0,
                     _f("contact_person", u["name"]), _f("contact_phone", u["phone"] or ""), u["id"]))
                audit(db, u["id"], "rescue_event_create", f"event={cur.lastrowid} {name}")
            flash(f"Rescue event '{name}' planned. An NGO/volunteer can now be assigned.", "success")
        return redirect(url_for("v4.events"))
    rows = db.execute("""SELECT e.*, n.name AS ngo_name, v.name AS volunteer_name
        FROM food_rescue_events e LEFT JOIN users n ON n.id=e.ngo_id
        LEFT JOIN users v ON v.id=e.volunteer_id ORDER BY e.event_date ASC""").fetchall()
    ngos = db.execute("""SELECT u.id, u.name FROM users u JOIN institutions i ON i.id=u.institution_id
        WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'""").fetchall()
    vols = db.execute("SELECT id, name FROM users WHERE role='volunteer' AND status='active'").fetchall()
    return render_template("v4/events.html", title="Community Food Rescue Events",
                           rows=rows, ngos=ngos, vols=vols,
                           can_manage=u["role"] in MANAGER_ROLES)


@bp.route("/v4/events/<int:eid>/assign", methods=["POST"])
@role_req(*MANAGER_ROLES)
def event_assign(eid):
    u, db = cu(), get_db()
    ngo_id = request.form.get("ngo_id") or None
    vol_id = request.form.get("volunteer_id") or None
    with db:
        db.execute("UPDATE food_rescue_events SET ngo_id=?, volunteer_id=?, status='assigned' WHERE id=?",
                   (ngo_id, vol_id, eid))
        for uid in (ngo_id, vol_id):
            if uid:
                notify(db, int(uid), "Rescue event assigned",
                       "You were assigned to a food rescue event — see Rescue Events.", "/v4/events")
        audit(db, u["id"], "rescue_event_assign", f"event={eid} ngo={ngo_id} vol={vol_id}")
    flash("NGO/volunteer assigned to the rescue event.", "success")
    return redirect(url_for("v4.events"))


@bp.route("/v4/events/<int:eid>/complete", methods=["POST"])
@role_req(*MANAGER_ROLES)
def event_complete(eid):
    u, db = cu(), get_db()
    actual = _num("actual_kg", None)
    if actual is None or actual < 0:
        flash("Enter the actual rescued quantity in kg.", "error")
        return redirect(url_for("v4.events"))
    with db:
        db.execute("UPDATE food_rescue_events SET status='completed', actual_kg=? WHERE id=?",
                   (actual, eid))
        audit(db, u["id"], "rescue_event_complete", f"event={eid} actual_kg={actual}")
    flash(f"Event completed — {actual:g} kg rescued, about {int(actual / MEAL_KG)} meals (0.45 kg/meal assumption).", "success")
    return redirect(url_for("v4.events"))


# ------------------------------------------------------------------ emergency food requests
@bp.route("/v4/emergency-help", methods=["GET", "POST"])
@login_req
def emergency_help():
    u, db = cu(), get_db()
    if request.method == "POST":
        name, phone, loc = _f("name", u["name"]), _f("phone"), _f("location")
        try:
            people = int(request.form.get("people_count") or 0)
        except ValueError:
            people = 0
        urgency = _f("urgency", "high")
        if not phone or not loc or people <= 0 or urgency not in ("critical", "high", "medium"):
            flash("Phone, location, people count above 0 and urgency are required.", "error")
            return redirect(url_for("v4.emergency_help"))
        dup = db.execute("""SELECT id FROM emergency_food_requests WHERE phone=? AND location=?
            AND status IN ('open','assigned') AND created_at >= datetime('now','-1 day')""",
            (phone, loc)).fetchone()
        if dup:
            flash(f"An open emergency request already exists for this phone and location (#{dup['id']}) — duplicate requests are prevented. NGOs have been alerted.", "error")
            return redirect(url_for("v4.emergency_help"))
        with db:
            cur = db.execute("""INSERT INTO emergency_food_requests
                (user_id, name, phone, location, people_count, urgency, description)
                VALUES (?,?,?,?,?,?,?)""",
                (u["id"], name, phone, loc, people, urgency, _f("description")))
            rid = cur.lastrowid
            ngos = db.execute("""SELECT u.id FROM users u JOIN institutions i ON i.id=u.institution_id
                WHERE u.role='ngo' AND u.status='active' AND i.verification_status='verified'""").fetchall()
            for n in ngos:
                notify_event(db, n["id"], "emergency_food_request", "Emergency food request",
                             f"{people} people at {loc} need food ({urgency} urgency).", "/v4/emergency-help")
            audit(db, u["id"], "emergency_request_create", f"request={rid} ngos_alerted={len(ngos)}")
        flash(f"Emergency request #{rid} created and {len(ngos)} verified NGO(s) alerted in-app. Your phone number is not shown publicly.", "success")
        return redirect(url_for("v4.emergency_help"))
    if u["role"] in MANAGER_ROLES or u["role"] == "ngo":
        rows = db.execute("SELECT * FROM emergency_food_requests ORDER BY CASE urgency WHEN 'critical' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, id DESC").fetchall()
    else:
        rows = db.execute("SELECT * FROM emergency_food_requests WHERE user_id=? ORDER BY id DESC", (u["id"],)).fetchall()
    return render_template("v4/emergency.html", title="Emergency Food Help", rows=rows,
                           can_manage=u["role"] in MANAGER_ROLES or u["role"] == "ngo")


@bp.route("/v4/emergency-help/<int:rid>/status", methods=["POST"])
@role_req(*(MANAGER_ROLES + ("ngo",)))
def emergency_status(rid):
    u, db = cu(), get_db()
    status = _f("status")
    if status not in ("assigned", "fulfilled", "closed"):
        flash("Choose a valid status.", "error")
        return redirect(url_for("v4.emergency_help"))
    req = db.execute("SELECT * FROM emergency_food_requests WHERE id=?", (rid,)).fetchone()
    if not req:
        abort(404)
    with db:
        db.execute("UPDATE emergency_food_requests SET status=?, assigned_ngo_id=? WHERE id=?",
                   (status, u["id"] if u["role"] == "ngo" else req["assigned_ngo_id"], rid))
        if req["user_id"]:
            notify(db, req["user_id"], "Emergency request update",
                   f"Your emergency food request is now '{status}'.", "/v4/emergency-help")
        audit(db, u["id"], "emergency_request_status", f"request={rid} -> {status}")
    flash(f"Emergency request #{rid} marked {status}.", "success")
    return redirect(url_for("v4.emergency_help"))


# ------------------------------------------------------------------ support tickets
TICKET_CATEGORIES = ("food_quality", "delivery_delay", "incorrect_info", "volunteer_issue",
                     "account", "payment", "fraud", "technical", "other")


@bp.route("/v4/support", methods=["GET", "POST"])
@login_req
def support():
    u, db = cu(), get_db()
    if request.method == "POST":
        cat, subject, desc = _f("category", "other"), _f("subject"), _f("description")
        priority = _f("priority", "normal")
        if cat not in TICKET_CATEGORIES or not subject or not desc or priority not in ("low", "normal", "high", "urgent"):
            flash("Category, subject, description and priority are required.", "error")
        else:
            with db:
                cur = db.execute("""INSERT INTO support_tickets (user_id, category, subject, description, priority)
                                    VALUES (?,?,?,?,?)""", (u["id"], cat, subject, desc, priority))
                audit(db, u["id"], "support_ticket_create", f"ticket={cur.lastrowid} {cat}")
            flash(f"Support ticket #{cur.lastrowid} created — track it here.", "success")
        return redirect(url_for("v4.support"))
    if u["role"] in ADMIN_ROLES:
        rows = db.execute("""SELECT t.*, u.name AS user_name FROM support_tickets t
                             JOIN users u ON u.id=t.user_id ORDER BY t.id DESC""").fetchall()
    else:
        rows = db.execute("SELECT * FROM support_tickets WHERE user_id=? ORDER BY id DESC", (u["id"],)).fetchall()
    return render_template("v4/support.html", title="Support Centre", rows=rows,
                           categories=TICKET_CATEGORIES, is_admin=u["role"] in ADMIN_ROLES)


@bp.route("/v4/support/<int:tid>/respond", methods=["POST"])
@role_req(*ADMIN_ROLES)
def support_respond(tid):
    u, db = cu(), get_db()
    status, response = _f("status", "in_progress"), _f("admin_response")
    if status not in ("in_progress", "resolved", "closed") or not response:
        flash("Write a response and choose a status.", "error")
        return redirect(url_for("v4.support"))
    t = db.execute("SELECT * FROM support_tickets WHERE id=?", (tid,)).fetchone()
    if not t:
        abort(404)
    with db:
        db.execute("""UPDATE support_tickets SET status=?, admin_response=?, responded_by=?,
                      updated_at=datetime('now') WHERE id=?""", (status, response, u["id"], tid))
        notify(db, t["user_id"], "Support ticket update",
               f"Ticket #{tid} is now '{status}': {response[:120]}", "/v4/support")
        audit(db, u["id"], "support_ticket_respond", f"ticket={tid} -> {status}")
    flash(f"Ticket #{tid} updated to {status}.", "success")
    return redirect(url_for("v4.support"))


# ------------------------------------------------------------------ favourites + recurring + images
@bp.route("/v4/favourites", methods=["GET"])
@login_req
def favourites():
    u, db = cu(), get_db()
    rows = db.execute("""SELECT d.* FROM favourites f JOIN donations d ON d.id=f.donation_id
                         WHERE f.user_id=? ORDER BY f.id DESC""", (u["id"],)).fetchall()
    available = db.execute("""SELECT * FROM donations WHERE status IN ('eligible','requested')
                              ORDER BY datetime(pickup_end) ASC LIMIT 20""").fetchall()
    return render_template("v4/favourites.html", title="Saved Food", rows=rows, available=available)


@bp.route("/v4/favourites/<int:did>", methods=["POST"])
@login_req
def favourite_toggle(did):
    u, db = cu(), get_db()
    existing = db.execute("SELECT id FROM favourites WHERE user_id=? AND donation_id=?",
                          (u["id"], did)).fetchone()
    with db:
        if existing:
            db.execute("DELETE FROM favourites WHERE id=?", (existing["id"],))
            flash("Removed from saved food.", "success")
        else:
            if not db.execute("SELECT id FROM donations WHERE id=?", (did,)).fetchone():
                abort(404)
            db.execute("INSERT INTO favourites (user_id, donation_id) VALUES (?,?)", (u["id"], did))
            flash("Saved. We will keep it in your saved food list while it is available.", "success")
    return redirect(url_for("v4.favourites"))


@bp.route("/v4/recurring", methods=["GET", "POST"])
@role_req(*MANAGER_ROLES)
def recurring():
    u, db = cu(), get_db()
    if request.method == "POST":
        food, loc = _f("food_name"), _f("pickup_location")
        qty, freq = _num("quantity", None), _f("frequency", "weekly")
        if not food or not loc or qty is None or qty <= 0 or freq not in ("daily", "weekly", "monthly"):
            flash("Food name, quantity above 0, frequency and pickup location are required.", "error")
        else:
            with db:
                db.execute("""INSERT INTO recurring_donations
                    (user_id, institution_id, food_name, category, food_type, quantity, unit,
                     frequency, pickup_location, packaging, storage_method)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (u["id"], u["institution_id"], food, _f("category", "mixed") or "mixed",
                     _f("food_type", "veg") or "veg", qty, _f("unit", "kg") or "kg", freq, loc,
                     _f("packaging"), _f("storage_method")))
                audit(db, u["id"], "recurring_donation_create", food)
            flash(f"Recurring donation '{food}' ({freq}) saved.", "success")
        return redirect(url_for("v4.recurring"))
    rows = db.execute("SELECT * FROM recurring_donations WHERE user_id=? ORDER BY id DESC",
                      (u["id"],)).fetchall()
    return render_template("v4/recurring.html", title="Recurring Donations", rows=rows)


@bp.route("/v4/recurring/<int:rid>/generate", methods=["POST"])
@role_req("kitchen_manager", "institution_admin")
def recurring_generate(rid):
    u, db = cu(), get_db()
    r = db.execute("SELECT * FROM recurring_donations WHERE id=? AND user_id=? AND active=1",
                   (rid, u["id"])).fetchone()
    if not r:
        abort(404)
    pickup_end = (datetime.now() + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M")
    with db:
        cur = db.execute("""INSERT INTO donations
            (institution_id, created_by, food_name, category, food_type, quantity, unit,
             prep_date, prep_time, storage_method, packaging, pickup_location, pickup_end,
             contact_person, contact_phone, instructions)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (u["institution_id"], u["id"], r["food_name"], r["category"], r["food_type"],
             r["quantity"], r["unit"], None,
             None, r["storage_method"] or "", r["packaging"] or "",
             r["pickup_location"], pickup_end, u["name"], u["phone"] or "",
             f"Generated from recurring donation #{rid} ({r['frequency']})."))
        did = cur.lastrowid
        db.execute("UPDATE recurring_donations SET last_generated=datetime('now') WHERE id=?", (rid,))
        audit(db, u["id"], "recurring_donation_generate", f"recurring={rid} donation={did}")
    flash("Donation draft generated as Pending Safety Review — enter the real preparation date/time in the safety checklist; none was assumed.", "success")
    return redirect(url_for("donation_safety", did=did))


@bp.route("/v4/donations/<int:did>/images", methods=["GET", "POST"])
@login_req
def donation_images(did):
    u, db = cu(), get_db()
    d = db.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        abort(404)
    if request.method == "POST":
        if d["created_by"] != u["id"] and u["role"] not in ADMIN_ROLES:
            abort(403)
        files = [f for f in request.files.getlist("images") if f and f.filename]
        saved = 0
        folder = os.path.join(os.path.dirname(__file__), "uploads", "donations")
        os.makedirs(folder, exist_ok=True)
        for f in files[:5]:
            ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
            if ext not in ("png", "jpg", "jpeg"):
                flash(f"Skipped {f.filename}: only PNG/JPG images are accepted.", "error")
                continue
            name = secure_filename(f"donation-{did}-{datetime.now():%Y%m%d%H%M%S}-{saved}.{ext}")
            f.save(os.path.join(folder, name))
            with db:
                db.execute("INSERT INTO donation_images (donation_id, filename, uploaded_by) VALUES (?,?,?)",
                           (did, name, u["id"]))
            saved += 1
        if saved:
            with db:
                audit(db, u["id"], "donation_images_upload", f"donation={did} count={saved}")
            flash(f"{saved} food image(s) uploaded.", "success")
        elif not files:
            flash("Choose at least one PNG/JPG image.", "error")
        return redirect(url_for("v4.donation_images", did=did))
    images = db.execute("SELECT * FROM donation_images WHERE donation_id=? ORDER BY id DESC",
                        (did,)).fetchall()
    return render_template("v4/donation_images.html", title="Donation Images", d=d, images=images,
                           can_upload=d["created_by"] == u["id"] or u["role"] in ADMIN_ROLES)


# ------------------------------------------------------------------ contributions + privacy + voice
@bp.route("/v4/contribute", methods=["GET", "POST"])
@login_req
def contribute():
    u, db = cu(), get_db()
    if request.method == "POST":
        amount = _num("amount", None)
        if amount is None or amount <= 0:
            flash("Enter a contribution amount above 0.", "error")
            return redirect(url_for("v4.contribute"))
        with db:
            cur = db.execute("""INSERT INTO contribution_intents (user_id, amount, purpose)
                                VALUES (?,?,?)""", (u["id"], amount, _f("purpose")))
            audit(db, u["id"], "contribution_intent", f"id={cur.lastrowid} amount={amount}")
        if app_config.CONFIGURED["razorpay"]:
            flash("Contribution recorded. Complete payment with Razorpay to finish — food donation never requires payment.", "success")
        else:
            flash("Contribution intent recorded honestly as pending: Razorpay is not configured yet (see PAYMENTS_SETUP.md), so no payment was taken and no card details were stored.", "success")
        return redirect(url_for("v4.contribute"))
    rows = db.execute("SELECT * FROM contribution_intents WHERE user_id=? ORDER BY id DESC",
                      (u["id"],)).fetchall()
    return render_template("v4/contribute.html", title="Contribute",
                           rows=rows, razorpay=app_config.CONFIGURED["razorpay"])


CONSENT_KEYS = ("location_sharing", "whatsapp_notifications", "push_notifications",
                "public_profile", "analytics")


@bp.route("/v4/privacy", methods=["GET", "POST"])
@login_req
def privacy():
    u, db = cu(), get_db()
    if request.method == "POST":
        with db:
            for key in CONSENT_KEYS:
                granted = 1 if request.form.get(key) == "on" else 0
                db.execute("""INSERT INTO user_consents (user_id, consent_key, granted)
                    VALUES (?,?,?) ON CONFLICT(user_id, consent_key)
                    DO UPDATE SET granted=excluded.granted, updated_at=datetime('now')""",
                    (u["id"], key, granted))
            audit(db, u["id"], "privacy_consents_update", "")
        flash("Privacy preferences saved.", "success")
        return redirect(url_for("v4.privacy"))
    consents = {r["consent_key"]: r["granted"] for r in db.execute(
        "SELECT * FROM user_consents WHERE user_id=?", (u["id"],)).fetchall()}
    return render_template("v4/privacy.html", title="Privacy & Consent",
                           keys=CONSENT_KEYS, consents=consents)


@bp.route("/v4/privacy/export")
@login_req
def privacy_export():
    u, db = cu(), get_db()
    data = {
        "profile": {k: u[k] for k in ("id", "name", "email", "role", "city", "created_at")},
        "donations_created": [dict(r) for r in db.execute(
            "SELECT id, food_name, quantity, unit, status, created_at FROM donations WHERE created_by=?",
            (u["id"],)).fetchall()],
        "support_tickets": [dict(r) for r in db.execute(
            "SELECT id, category, subject, status, created_at FROM support_tickets WHERE user_id=?",
            (u["id"],)).fetchall()],
        "consents": {r["consent_key"]: bool(r["granted"]) for r in db.execute(
            "SELECT * FROM user_consents WHERE user_id=?", (u["id"],)).fetchall()},
        "exported_at": datetime.now().isoformat(),
        "note": "Your personal data export. Passwords and other users' private data are never included.",
    }
    return jsonify(data)


@bp.route("/v4/voice")
@login_req
def voice():
    return render_template("v4/voice.html", title="Voice Assistant")


# ------------------------------------------------------------------ REST API v1
def _api_ok(data, status=200, **meta):
    body = {"ok": True, "data": data}
    body.update(meta)
    return jsonify(body), status


def _api_err(message, status=400):
    return jsonify({"ok": False, "error": message}), status


@bp.route("/api/v1/health")
def api_health():
    return _api_ok({"status": "ok", "version": "v4", "time": datetime.now().isoformat()})


@bp.route("/api/v1/donations")
def api_donations():
    db = get_db()
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(50, max(1, int(request.args.get("per_page", 10))))
    except ValueError:
        return _api_err("page and per_page must be numbers")
    sql = """SELECT id, food_name, category, food_type, quantity, unit, portions,
             pickup_location, pickup_end, status FROM donations
             WHERE status IN ('eligible','requested')"""
    params = []
    if request.args.get("q"):
        sql += " AND food_name LIKE ?"; params.append(f"%{request.args['q']}%")
    if request.args.get("category"):
        sql += " AND category=?"; params.append(request.args["category"])
    if request.args.get("food_type"):
        sql += " AND food_type=?"; params.append(request.args["food_type"])
    rows = db.execute(sql + " ORDER BY datetime(pickup_end) ASC LIMIT ? OFFSET ?",
                      params + [per_page, (page - 1) * per_page]).fetchall()
    count_sql = "SELECT COUNT(*) c FROM donations WHERE status IN ('eligible','requested')"
    count_params = []
    if request.args.get("q"):
        count_sql += " AND food_name LIKE ?"; count_params.append(f"%{request.args['q']}%")
    if request.args.get("category"):
        count_sql += " AND category=?"; count_params.append(request.args["category"])
    if request.args.get("food_type"):
        count_sql += " AND food_type=?"; count_params.append(request.args["food_type"])
    total = db.execute(count_sql, count_params).fetchone()["c"]
    return _api_ok([dict(r) for r in rows], page=page, per_page=per_page, total=total)


@bp.route("/api/v1/donations/<int:did>/spoilage")
@login_req
def api_spoilage(did):
    d = get_db().execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        return _api_err("donation not found", 404)
    if d["status"] not in ("eligible", "delivered", "picked_up"):
        return _api_err("spoilage risk is only available for eligible or completed donations", 404)
    return _api_ok({"donation_id": did, **spoilage_risk(d)})


@bp.route("/api/v1/impact")
def api_impact():
    return _api_ok(impact_totals(get_db()))


@bp.route("/api/v1/fridges")
def api_fridges():
    rows = get_db().execute("""SELECT id, name, location, lat, lng, capacity_kg, status
                               FROM community_fridges WHERE status='active'""").fetchall()
    return _api_ok([dict(r) for r in rows])


@bp.route("/api/v1/me")
def api_me():
    u = cu()
    if not u:
        return _api_err("authentication required", 401)
    return _api_ok({"id": u["id"], "name": u["name"], "role": u["role"]})


@bp.route("/uploads/donations/<path:filename>")
@login_req
def donation_image_file(filename):
    from flask import send_from_directory
    folder = os.path.join(os.path.dirname(__file__), "uploads", "donations")
    return send_from_directory(folder, secure_filename(filename))


@bp.route("/sw.js")
def service_worker():
    from flask import send_from_directory, make_response
    folder = os.path.join(os.path.dirname(__file__), "static")
    resp = make_response(send_from_directory(folder, "sw.js"))
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Content-Type"] = "application/javascript"
    return resp
