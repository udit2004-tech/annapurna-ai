"""Annapurna AI — Professional Edition configuration (v3).

All secrets come from the environment (see .env.example). No real secret
is stored in this file or in the repository. The app starts with every
optional service unconfigured; each such service has a labelled fallback.
"""
import os
import secrets as _secrets

_KNOWN_DEFAULTS = {"dev-only-change-me-annapurna", "change-me", "secret", "change-me-to-a-long-random-value"}

def _is_production():
    return bool(os.environ.get("VERCEL") or os.environ.get("RENDER") or os.environ.get("PYTHONANYWHERE_DOMAIN")
                or os.environ.get("ANNAPURNA_ENV", "").lower() == "production"
                or os.environ.get("FLASK_ENV", "").lower() == "production")

def resolve_secret_key():
    """Fail closed in production; ephemeral random key for local dev only."""
    key = os.environ.get("SECRET_KEY", "")
    if key and key not in _KNOWN_DEFAULTS and len(key) >= 32:
        return key
    if _is_production():
        raise RuntimeError("SECRET_KEY must be set to a strong random value (>=32 chars) in production")
    return _secrets.token_hex(32)

IS_PRODUCTION = _is_production()
PUBLIC_DEMO = bool(os.environ.get("VERCEL") or os.environ.get("ANNAPURNA_PUBLIC_DEMO") == "1")

SECRET_KEY = resolve_secret_key()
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
