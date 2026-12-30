"""Annapurna AI — Professional Edition configuration (v3).

All secrets come from the environment (see .env.example). No real secret
is stored in this file or in the repository. The app starts with every
optional service unconfigured; each such service has a labelled fallback.
"""
import os

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me-annapurna")
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///annapurna.db")
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
GOOGLE_MAPS_SERVER_KEY = os.environ.get("GOOGLE_MAPS_SERVER_KEY", "")
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.environ.get("TWILIO_WHATSAPP_FROM", "")
FIREBASE_CREDENTIALS = os.environ.get("FIREBASE_CREDENTIALS", "")
AI_PROVIDER_API_KEY = os.environ.get("AI_PROVIDER_API_KEY", "")
AI_PROVIDER = os.environ.get("AI_PROVIDER", "")
FOOD_MODEL_PATH = os.environ.get("FOOD_MODEL_PATH", "models/food_model.keras")
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")

CONFIGURED = {
    "google_maps": bool(GOOGLE_MAPS_API_KEY),
    "twilio_whatsapp": bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_WHATSAPP_FROM),
    "firebase_push": bool(FIREBASE_CREDENTIALS),
    "ai_provider": bool(AI_PROVIDER_API_KEY),
    "food_model": os.path.exists(FOOD_MODEL_PATH),
    "razorpay": bool(RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET),
}
