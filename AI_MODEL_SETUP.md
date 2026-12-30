# AI Model Setup

## 1. Demand forecasting (already working)
- Model: `RandomForestRegressor` (n_estimators=120), `models/forecast_model.pkl`, trained on **labelled synthetic demonstration history** (1,200 rows, seed 42) — not real canteen data. The UI labels it as such.
- Evaluate honestly: `/pro/forecast/evaluate` — chronological 70/30 split, MAE/RMSE/MAPE, only from forecasts with a recorded actual consumption. With <4 such rows it reports "insufficient data".
- To retrain on real history: replace `_synthetic_history()` in `ml_forecast.py` with a loader over your `forecasts` table (actuals), keep the chronological split, and re-run `train_and_save()`.

## 2. Food image recognition (not configured — by design)
- The upload/validation/storage/correction flow works (`/pro/recognition`): PNG/JPG only, ≤5 MB, stored under `uploads/recognition/`, correction saved to `recognition_records`.
- **No model weights are supplied, so the page never invents a classification.** It reports "model not configured".
- To enable it:
  1. Train or download a food-classification model (e.g. a fine-tuned MobileNet/EfficientNet on Food-101, or a PyTorch/TensorFlow model you trained on your own labelled images with consent).
  2. Save weights to `models/food_model.keras` (or set `FOOD_MODEL_PATH` in `.env`).
  3. Wire a validated classifier in `modules_pro.py` `recognition()` where the `model_exists` branch is marked — load the model once, preprocess with OpenCV/PIL to the model's input size, return the top category + confidence + top-3 alternatives, and store the result in `recognition_records`.
  4. Never use recognition to certify food safety, freshness or edibility.

## 3. Chatbot (rule-based fallback active)
- Without an AI-provider key, `/pro/chatbot` answers from the permission-aware rule base + the user's own scoped records (EN/HI). It never exposes another user's private information.
- To use a generative provider: set `AI_PROVIDER` + `AI_PROVIDER_API_KEY` in `.env`, then wire the provider call in `_chat_answer()` — keeping the same permission scoping (only the caller's own records) and the same fallback when the provider is unavailable.
