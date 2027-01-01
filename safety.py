"""Food hygiene & safety screening — backend-enforced rules.

A completed checklist does NOT certify food as safe, and a countdown is
never proof of safety. These rules only decide whether a donation may
enter human-consumption redistribution, and every decision is recorded.

FSSAI guidance referenced (documented, not invented as universal law):
- Hot food should be held at >= 60 C; cold food at <= 5 C.
- Cooked food should not sit in the danger zone (5-60 C) for long;
  the commonly cited FSSAI / food-safety guidance is to discard cooked
  food left at room temperature for more than 4 hours (use within 2 hours
  is the safer practice). This app does NOT invent a holding period for
  a specific dish — it flags food older than 4h since preparation as
  needing review / unsafe, and food with no prep time as missing info.
"""
from datetime import datetime

# Critical fields without which a donation must NOT silently pass.
CRITICAL_FIELDS = ["prep_date", "prep_time", "storage_method", "packaging"]


def evaluate_safety(donation, checklist):
    """Return (safety_status, donation_status, notes list).

    donation: dict/Row with category, food_type, prep_date, prep_time,
              storage_method, temperature, packaging.
    checklist: dict with the 10 checklist answers.
    """
    notes = []
    # 1. Contamination / spoilage reported -> unsafe, always.
    if checklist.get("spoilage_observed"):
        return ("Rejected as Unsafe", "rejected_unsafe",
                ["Spoilage or contamination reported — food must NOT be offered for human consumption."])

    # 2. Missing critical information -> must not silently pass.
    missing = [f for f in CRITICAL_FIELDS if not donation.get(f)]
    if not checklist.get("clean_area"):
        missing.append("clean preparation area confirmation")
    if not checklist.get("suitable_containers"):
        missing.append("suitable containers confirmation")
    if not checklist.get("confirmed_by"):
        missing.append("responsible person confirmation")
    if missing:
        notes.append("Missing critical information: " + ", ".join(missing) + ".")
        return ("Needs Additional Information", "info_needed", notes)

    # 3. Temperature checks (FSSAI guidance, documented above).
    temp = donation.get("temperature")
    storage = (donation.get("storage_method") or "").lower()
    if temp is None:
        notes.append("No holding temperature recorded — needs review.")
        return ("Needs Additional Information", "info_needed", notes)
    if temp is not None:
        try:
            temp = float(temp)
            if "hot" in storage and temp < 60:
                notes.append("Hot-held food below 60 C (FSSAI hot-holding guidance).")
                return ("On Hold", "on_hold", notes)
            if "cold" in storage or "refriger" in storage:
                if temp > 5:
                    notes.append("Cold-held food above 5 C (FSSAI cold-holding guidance).")
                    return ("On Hold", "on_hold", notes)
        except (TypeError, ValueError):
            notes.append("Temperature value could not be read — needs review.")
            return ("Needs Additional Information", "info_needed", notes)

    # 4. Age since preparation: > 4h at room temp -> needs review.
    try:
        prep = datetime.fromisoformat(f"{donation['prep_date']}T{donation.get('prep_time') or '00:00'}")
        age_h = (datetime.now() - prep).total_seconds() / 3600
        if age_h > 4:
            notes.append(f"Prepared {age_h:.1f}h ago — exceeds the 4-hour guidance; needs review.")
            return ("On Hold", "on_hold", notes)
    except Exception:
        pass  # prep time already validated as present; unparsable -> info needed
        notes.append("Preparation time could not be parsed.")
        return ("Needs Additional Information", "info_needed", notes)

    # 5. Allergen disclosure missing is a warning, not a silent pass:
    #    it is recorded, and the donation is eligible only with the
    #    disclosure shown to recipients.
    if not donation.get("allergens"):
        notes.append("Allergen information not provided — shown as 'Not specified' to recipients; recipients must confirm suitability.")
    notes.append("Screening passed on the information provided. This is a screening decision, not a safety certification.")
    return ("Eligible for Redistribution", "eligible", notes)
