"""Zero-waste recipe generator — RULE-BASED engine.

This is explicitly rule-based, not an external AI service. Recipes are
matched by ingredient overlap, filtered by dietary preference, and each
result explains which supplied ingredients it uses.
"""
RECIPES = [
    {"name": "Vegetable Pulao", "ingredients": ["rice", "vegetables", "onion", "tomato", "spices"],
     "steps": ["Wash and soak rice 20 min.", "Saute onion, tomato and vegetables in a little oil.",
               "Add rice, water (1:2) and spices; cook covered 15 min.", "Rest 5 min and serve hot."],
     "time_min": 35, "diet": ["veg", "vegan"], "allergens": "None commonly; check spice blends."},
    {"name": "Dal Tadka with Rice", "ingredients": ["dal", "rice", "onion", "tomato", "spices"],
     "steps": ["Pressure-cook dal until soft.", "Temper with onion, tomato and spices.",
               "Serve over steamed rice."], "time_min": 30, "diet": ["veg", "vegan"], "allergens": "None."},
    {"name": "Mixed Vegetable Curry & Roti", "ingredients": ["vegetables", "bread", "onion", "tomato", "spices"],
     "steps": ["Chop vegetables; saute onion and tomato.", "Add vegetables and spices; simmer 15 min.",
               "Serve with roti / bread."], "time_min": 30, "diet": ["veg", "vegan"], "allergens": "Wheat (bread/roti)."},
    {"name": "Curd Rice", "ingredients": ["rice", "dairy", "spices"],
     "steps": ["Cool cooked rice.", "Mix with curd and a pinch of salt.",
               "Temper with mustard and curry leaves if available."], "time_min": 10, "diet": ["veg"], "allergens": "Dairy."},
    {"name": "Vegetable Upma", "ingredients": ["bread", "vegetables", "onion", "spices"],
     "steps": ["Crumble leftover bread / use rava if available.", "Saute onion and vegetables.",
               "Add crumbs, sprinkle water, steam 5 min."], "time_min": 20, "diet": ["veg", "vegan"], "allergens": "Wheat."},
    {"name": "Egg Fried Rice", "ingredients": ["rice", "vegetables", "egg", "spices"],
     "steps": ["Scramble egg and set aside.", "Stir-fry vegetables, add rice and egg.",
               "Season and serve hot."], "time_min": 20, "diet": ["non-veg"], "allergens": "Egg."},
]


def generate(ingredients, dietary="any"):
    """ingredients: list of lower-cased ingredient words.
    Returns recipes sorted by overlap, each with used/missing lists."""
    supplied = {i.strip().lower() for i in ingredients if i.strip()}
    out = []
    for r in RECIPES:
        if dietary != "any" and dietary not in r["diet"]:
            continue
        need = set(r["ingredients"])
        used = sorted(need & supplied)
        if not used:
            continue
        out.append({**r, "used": used, "missing": sorted(need - supplied),
                    "match_pct": round(100 * len(used) / len(need))})
    return sorted(out, key=lambda x: (-x["match_pct"], x["time_min"]))
