"""AI demand forecasting — RandomForestRegressor.

Training data: a deterministic synthetic history generated from a documented
formula (base demand per meal/category + weekday + weather effects + noise),
seeded so results are reproducible. This is DEMONSTRATION training data,
labelled as such in the UI — it is not real canteen history.

Feature order (must match training exactly):
    [expected_consumers, day_of_week, meal_code, category_code,
     historical_consumption, weather_temp]
No fabricated confidence percentage is ever shown.
"""
import pickle
from pathlib import Path

import numpy as np

MODEL_PATH = Path(__file__).parent / "models" / "forecast_model.pkl"
META_PATH = Path(__file__).parent / "models" / "forecast_meta.pkl"

MEALS = {"breakfast": 0, "lunch": 1, "dinner": 2, "snacks": 3}
CATEGORIES = {"rice": 0, "dal": 1, "vegetables": 2, "bread": 3, "dairy": 4, "mixed": 5}


def _synthetic_history(n=1200, seed=42):
    rng = np.random.default_rng(seed)
    consumers = rng.integers(50, 800, n)
    dow = rng.integers(0, 7, n)
    meal = rng.integers(0, 4, n)
    cat = rng.integers(0, 6, n)
    hist = consumers * rng.uniform(0.35, 0.55, n)
    temp = rng.uniform(18, 38, n)
    # Documented assumption: ~0.45 kg per consumer, weekend -12%,
    # lunch +10%, hot weather -5%.
    base = consumers * 0.45
    base = base * np.where(dow >= 5, 0.88, 1.0)
    base = base * np.where(meal == 1, 1.10, 1.0)
    base = base * np.where(temp > 32, 0.95, 1.0)
    y = base + rng.normal(0, 8, n)
    X = np.column_stack([consumers, dow, meal, cat, hist, temp])
    return X, np.maximum(y, 5)


def train_and_save():
    """Train on the synthetic history and save model + metadata."""
    from sklearn.ensemble import RandomForestRegressor

    X, y = _synthetic_history()
    model = RandomForestRegressor(n_estimators=120, random_state=42, n_jobs=-1)
    model.fit(X, y)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(model, f)
    meta = {
        "model_type": "RandomForestRegressor (n_estimators=120)",
        "training_dataset": "Synthetic demonstration history, 1200 rows, seed 42 — NOT real canteen data",
        "features": ["expected_consumers", "day_of_week", "meal_type", "category", "historical_consumption", "weather_temp"],
        "target": "demand in kg",
        "assumption_kg_per_person": 0.45,
    }
    with open(META_PATH, "wb") as f:
        pickle.dump(meta, f)
    return model, meta


def load_model():
    if not MODEL_PATH.exists():
        return train_and_save()
    with open(MODEL_PATH, "rb") as f:
        model = pickle.load(f)
    with open(META_PATH, "rb") as f:
        meta = pickle.load(f)
    return model, meta


def encode_features(expected_consumers, day_of_week, meal_type, category,
                    historical_consumption, weather_temp):
    return [[
        float(expected_consumers),
        int(day_of_week),
        MEALS.get(meal_type, 1),
        CATEGORIES.get(category, 5),
        float(historical_consumption or expected_consumers * 0.45),
        float(weather_temp or 28.0),
    ]]


def predict(expected_consumers, day_of_week, meal_type, category,
            historical_consumption, weather_temp):
    """Return (predicted_kg, recommended_kg, surplus, shortage, status, meta).

    Recommended = predicted * 1.05 (5% buffer, documented assumption).
    Surplus/shortage are vs the amount the kitchen planned to prepare:
    here, vs expected_consumers * 0.45 kg. If history is missing the
    status says so and the prediction is labelled demonstration.
    """
    model, meta = load_model()
    X = encode_features(expected_consumers, day_of_week, meal_type, category,
                        historical_consumption, weather_temp)
    predicted = float(model.predict(X)[0])
    predicted = max(5.0, min(predicted, 5000.0))  # sane bounds, validated
    recommended = round(predicted * 1.05, 1)
    planned = float(expected_consumers) * 0.45
    surplus = round(max(0.0, recommended - planned), 1)
    shortage = round(max(0.0, planned - recommended), 1)
    if historical_consumption in (None, 0, ""):
        status = "Demonstration prediction — no historical consumption supplied"
    else:
        status = "Model prediction (synthetic demo training data)"
    return round(predicted, 1), recommended, surplus, shortage, status, meta


def evaluate_forecasts(rows):
    """Chronological train/test evaluation on forecasts with actuals.
    rows: iterable of dicts/rows with predicted_demand, actual_consumption,
    created_at/forecast_date. Uses the first 70% (by date) as train context
    and the rest as test — no shuffling, so no leakage. Returns dict with
    n, MAE, RMSE, MAPE or an insufficient-data message. Never invents."""
    import math
    data = []
    for r in rows:
        try:
            p, a = float(r["predicted_demand"]), float(r["actual_consumption"])
        except Exception:
            continue
        if a:
            data.append((str(r.get("forecast_date") or r.get("created_at") or ""), p, a))
    data.sort(key=lambda x: x[0])
    if len(data) < 4:
        return {"n": len(data), "status": "insufficient data — at least 4 forecasts with recorded actuals are needed for evaluation."}
    split = max(1, int(len(data) * 0.7))
    test = data[split:] or data[-1:]
    errs = [p - a for _, p, a in test]
    mae = sum(abs(e) for e in errs) / len(errs)
    rmse = math.sqrt(sum(e * e for e in errs) / len(errs))
    mape = sum(abs(e) / a for (_, p, a), e in zip(test, errs)) / len(errs) * 100
    return {"n": len(data), "train_n": split, "test_n": len(test),
            "mae": round(mae, 2), "rmse": round(rmse, 2), "mape": round(mape, 1),
            "status": f"Evaluated on {len(test)} most recent forecast(s) (chronological split)."}
