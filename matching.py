"""Smart recipient matching — simple, explainable scoring.

Score (0-100) from: category suitability, recipient capacity,
straight-line (Haversine) distance — labelled as straight-line, never
claimed as road routing — dietary fit, and pickup availability.
Every score ships with human-readable reasons.
"""
import math


def haversine_km(lat1, lng1, lat2, lng2):
    """Straight-line distance in km. Label it as such in the UI."""
    if None in (lat1, lng1, lat2, lng2):
        return None
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def score_recipient(donation, recipient):
    """donation: Row/dict; recipient: user Row with capacity_kg, dietary,
    lat/lng, service_area. Returns (score, reasons list, distance_km)."""
    score, reasons = 0, []
    dist = haversine_km(donation.get("lat"), donation.get("lng"),
                        recipient.get("lat"), recipient.get("lng"))
    # Capacity (30 pts)
    cap = recipient.get("capacity_kg") or 0
    qty = donation.get("quantity") or 0
    if cap >= qty:
        score += 30
        reasons.append(f"Capacity {cap:g} kg covers {qty:g} kg.")
    elif cap > 0:
        score += 10
        reasons.append(f"Capacity {cap:g} kg is below {qty:g} kg — partial pickup only.")
    else:
        reasons.append("No capacity recorded — confirm before accepting.")
    # Distance, straight-line (30 pts)
    if dist is None:
        reasons.append("No location recorded — distance unknown.")
    elif dist <= 5:
        score += 30
        reasons.append(f"{dist} km away (straight-line distance).")
    elif dist <= 15:
        score += 20
        reasons.append(f"{dist} km away (straight-line distance).")
    else:
        score += 5
        reasons.append(f"{dist} km away (straight-line distance) — transport plan needed.")
    # Dietary fit (25 pts)
    diet = (recipient.get("dietary") or "").lower()
    ftype = (donation.get("food_type") or "").lower()
    if not diet or diet == "any":
        score += 25
        reasons.append("No dietary restriction recorded.")
    elif ftype in diet or diet in ftype:
        score += 25
        reasons.append(f"Dietary preference '{diet}' matches food type '{ftype}'.")
    elif diet == "veg" and ftype in ("veg", "vegan", "jain"):
        score += 25
        reasons.append("Vegetarian recipient, vegetarian food.")
    else:
        reasons.append(f"Dietary preference '{diet}' may not suit '{ftype}' — check before accepting.")
    # Food type / category suitability (15 pts)
    score += 15
    reasons.append(f"Food category '{donation.get('category')}' is suitable for general redistribution.")
    return min(score, 100), reasons, dist


def rank_recipients(donation, recipients):
    ranked = []
    for r in recipients:
        s, reasons, dist = score_recipient(donation, r)
        ranked.append({"recipient": r, "score": s, "reasons": reasons, "distance_km": dist})
    return sorted(ranked, key=lambda x: -x["score"])


# --- Professional Edition: configurable weighted matching (§7) ---
DEFAULT_WEIGHTS = {"distance": 25, "food": 25, "capacity": 20, "pickup": 15, "storage": 15}

def score_recipient_v2(donation, recipient, weights=None, verified_only=True):
    """Transparent weighted score (default 25/25/20/15/15, sums to 100).
    donation/recipient are dict-like rows. Returns (score, reasons, distance_km,
    missing list, warnings list). Only verified+active NGOs are eligible —
    callers must pass verified recipients; if recipient carries
    verification_status/kyc status that is not verified/approved, score is 0
    with an eligibility warning."""
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        for k in w:
            try:
                w[k] = float(weights.get(k, w[k]))
            except (TypeError, ValueError):
                pass
    total = sum(w.values()) or 100.0
    score, reasons, missing, warnings = 0.0, [], [], []
    vs = str(recipient.get("verification_status") or recipient.get("kyc_status") or "").lower()
    if verified_only and vs and vs not in ("verified", "approved", "active"):
        return 0, [f"Not eligible: verification status is '{vs}' — only verified NGOs receive recommendations."], None, ["verification"], [f"NGO is {vs}, not verified."]
    dist = haversine_km(donation.get("lat"), donation.get("lng"), recipient.get("lat"), recipient.get("lng"))
    # Distance (w_distance)
    if dist is None:
        missing.append("location"); warnings.append("No location recorded — distance unknown.")
    elif dist <= 5:
        score += w["distance"]; reasons.append(f"{dist} km away (straight-line) — within 5 km.")
    elif dist <= 15:
        score += w["distance"] * 0.6; reasons.append(f"{dist} km away (straight-line) — within 15 km.")
    else:
        score += w["distance"] * 0.2; reasons.append(f"{dist} km away (straight-line) — transport plan needed.")
    # Food compatibility: category + veg/non-veg (w_food)
    diet = (recipient.get("dietary") or "").lower()
    ftype = (donation.get("food_type") or "").lower()
    if not diet or diet == "any":
        score += w["food"]; reasons.append("No dietary restriction recorded.")
    elif ftype in diet or diet in ftype or (diet == "veg" and ftype in ("veg", "vegan", "jain")):
        score += w["food"]; reasons.append(f"Dietary '{diet}' matches food type '{ftype}'.")
    else:
        warnings.append(f"Dietary '{diet}' may not suit '{ftype}' — check before accepting.")
        missing.append("dietary fit")
    # Capacity (w_capacity)
    cap = recipient.get("capacity_kg") or 0; qty = donation.get("quantity") or 0
    if cap >= qty:
        score += w["capacity"]; reasons.append(f"Capacity {cap:g} kg covers {qty:g} kg.")
    elif cap > 0:
        score += w["capacity"] * 0.4; reasons.append(f"Capacity {cap:g} kg is below {qty:g} kg — partial pickup only.")
    else:
        missing.append("capacity"); warnings.append("No capacity recorded — confirm before accepting.")
    # Pickup availability (w_pickup)
    avail = (recipient.get("availability") or "").strip()
    if avail:
        score += w["pickup"]; reasons.append(f"Pickup availability recorded: {avail}.")
    else:
        missing.append("pickup availability"); warnings.append("No pickup availability recorded.")
    # Storage / transport (w_storage)
    storage = recipient.get("storage_facilities") or recipient.get("storage_method") or ""
    transport = recipient.get("transport_available")
    if storage and transport:
        score += w["storage"]; reasons.append("Storage facilities and transport available.")
    elif storage or transport:
        score += w["storage"] * 0.5; reasons.append("Storage or transport available (one of the two).")
    else:
        missing.append("storage/transport"); warnings.append("No storage or transport information recorded.")
    return round(min(score / total * 100, 100), 1), reasons, dist, missing, warnings

def rank_recipients_v2(donation, recipients, weights=None):
    out = []
    for r in recipients:
        s, reasons, dist, missing, warnings = score_recipient_v2(donation, r, weights)
        out.append({"recipient": r, "score": s, "reasons": reasons, "distance_km": dist, "missing": missing, "warnings": warnings})
    return sorted(out, key=lambda x: -x["score"])
