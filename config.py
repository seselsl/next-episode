import os
from dotenv import load_dotenv

load_dotenv()


def normalize_database_url(url):
    """Normalize Render's legacy PostgreSQL URL scheme for SQLAlchemy."""
    if url and url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://") :]
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    ADMIN_API_KEY = os.getenv("ADMIN_API_KEY")
    ENVIRONMENT = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or os.getenv("ENVIRONMENT")
        or os.getenv("ENV")
        or "development"
    )
    SQLALCHEMY_DATABASE_URI = normalize_database_url(
        os.getenv("DATABASE_URL") or "sqlite:///next_episode.db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    REMINDERS_ENABLED = os.getenv("REMINDERS_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_API_KEY = os.getenv("TWILIO_API_KEY")
    TWILIO_API_SECRET = os.getenv("TWILIO_API_SECRET")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER")
    TWILIO_MESSAGING_SERVICE_SID = os.getenv("TWILIO_MESSAGING_SERVICE_SID")
    TWILIO_TEST_TO_NUMBER = os.getenv("TWILIO_TEST_TO_NUMBER")
    TWILIO_STATUS_CALLBACK_URL = os.getenv("TWILIO_STATUS_CALLBACK_URL")
    STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY")
    STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL")
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_ENABLED = os.getenv("RATELIMIT_ENABLED", "true").lower() not in {
        "0",
        "false",
        "no",
        "off",
    }
