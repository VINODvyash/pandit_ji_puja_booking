"""Settings for the Pandit Ji puja booking API. Everything is configured from environment variables
(optionally loaded from backend/.env) so the same code runs locally, in Docker and in CI."""
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


def env_int(name, default):
    return int(env(name, default))


DEBUG = env_bool("DEBUG", False)
_DEV_KEY = "dev-only-insecure-key-change-me-dev-only-insecure-key"
SECRET_KEY = env("SECRET_KEY", _DEV_KEY if (DEBUG or "pytest" in sys.modules) else None)
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY must be set when DEBUG is off")
ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    "core",
    "accounts",
    "catalog",
    "pandits",
    "bookings",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves the admin's CSS/JS when DEBUG is off
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

# ---- PostgreSQL: users, bookings, payments, slot locks, outbox (everything transactional) ----
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": env("POSTGRES_DB", "pooja"),
    "USER": env("POSTGRES_USER", "pooja"),
    "PASSWORD": env("POSTGRES_PASSWORD", "pooja"),
    "HOST": env("POSTGRES_HOST", "127.0.0.1"),
    "PORT": env("POSTGRES_PORT", "5432"),
    "CONN_MAX_AGE": 60,
    "CONN_HEALTH_CHECKS": True,
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
# locks an account after repeated wrong passwords, for both the API and /admin/
AUTHENTICATION_BACKENDS = ["accounts.backends.LockoutBackend"]

# ---- MongoDB: puja catalog (flexible documents) and booking history ----
MONGODB_URI = env("MONGODB_URI", "mongodb://127.0.0.1:27017")
MONGODB_DB = env("MONGODB_DB", "pooja")

# ---- Elasticsearch: search. Leave ELASTICSEARCH_URL empty to disable; search falls back to DB queries ----
ELASTICSEARCH_URL = env("ELASTICSEARCH_URL", "")
ELASTICSEARCH_INDEX_PREFIX = env("ELASTICSEARCH_INDEX_PREFIX", "pooja")

# ---- Throttling uses a DB cache table so limits hold across several worker processes (no Redis needed) ----
CACHES = {"default": {
    "BACKEND": "django.core.cache.backends.db.DatabaseCache",
    "LOCATION": "throttle_cache",
}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("RATE_ANON", "120/min"),
        "user": env("RATE_USER", "240/min"),
        "auth": env("RATE_AUTH", "10/min"),
        "captcha": env("RATE_CAPTCHA", "30/min"),
        "search": env("RATE_SEARCH", "60/min"),
        "booking": env("RATE_BOOKING", "10/hour"),
        "payment": env("RATE_PAYMENT", "20/hour"),
        "enquiry": env("RATE_ENQUIRY", "5/hour"),
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.errors.exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "UNAUTHENTICATED_USER": None,
    # how many reverse proxies sit in front; needed to rate-limit by the real client address
    "NUM_PROXIES": env_int("NUM_PROXIES", 0),
}
if DEBUG:
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"].append("rest_framework.renderers.BrowsableAPIRenderer")

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("ACCESS_TOKEN_MINUTES", 15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("REFRESH_TOKEN_DAYS", 30)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "CHECK_REVOKE_TOKEN": True,  # changing a password ends existing sessions
    "AUTH_HEADER_TYPES": ("Bearer",),
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Pandit Ji Puja Booking API",
    "DESCRIPTION": "Puja and ritual booking: catalog, slots, advance payment, WhatsApp notifications.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

CORS_ALLOWED_ORIGINS = [o.strip() for o in env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
CORS_ALLOW_HEADERS = ["authorization", "content-type", "x-booking-token"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SESSION_COOKIE_SECURE = env_bool("HTTPS", False)
    CSRF_COOKIE_SECURE = env_bool("HTTPS", False)
    if env_bool("HTTPS", False):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # set by the reverse proxy
        SECURE_HSTS_SECONDS = env_int("HSTS_SECONDS", 3600)

# ---- Online payments (Razorpay). Without keys the site falls back to manual UPI ----
PAYMENTS = {
    "KEY_ID": env("RAZORPAY_KEY_ID", ""),
    "KEY_SECRET": env("RAZORPAY_KEY_SECRET", ""),
    "WEBHOOK_SECRET": env("RAZORPAY_WEBHOOK_SECRET", ""),
    "BUSINESS_NAME": env("BUSINESS_NAME", "Pandit Ji Pooja"),
}
PAYMENTS["MANUAL_UPI"] = env_bool("ALLOW_MANUAL_UPI", not (PAYMENTS["KEY_ID"] and PAYMENTS["KEY_SECRET"]))

# ---- Business rules ----
BOOKING = {
    "ADVANCE_PERCENT": env_int("ADVANCE_PERCENT", 30),
    "FESTIVAL_ADVANCE_PERCENT": env_int("FESTIVAL_ADVANCE_PERCENT", 50),
    "HOLD_MINUTES": env_int("HOLD_MINUTES", 30),
    "MIN_LEAD_HOURS": env_int("MIN_LEAD_HOURS", 12),
    "MAX_ADVANCE_DAYS": env_int("MAX_ADVANCE_DAYS", 180),
    "CANCEL_CUTOFF_HOURS": env_int("CANCEL_CUTOFF_HOURS", 24),
    "MAX_RESCHEDULES": env_int("MAX_RESCHEDULES", 2),
    "WORK_START": env("WORK_START", "06:00"),
    "WORK_END": env("WORK_END", "20:00"),
    "BUFFER_MINUTES": env_int("BUFFER_MINUTES", 30),
}
DEFAULT_COUNTRY_CODE = env("DEFAULT_COUNTRY_CODE", "91")
PANDIT = {
    "NAME": env("PANDIT_NAME", "Pandit Vinod Sharma"),
    "PHONE": env("PANDIT_PHONE", "+91 98765 43210"),
    "WHATSAPP": "".join(c for c in env("PANDIT_WHATSAPP", "919876543210") if c.isdigit()),
    "ADDRESS": env("PANDIT_ADDRESS", "Shree Mandir Marg, Jaipur, Rajasthan"),
    "EMAIL": env("PANDIT_EMAIL", "bookings@panditji.example"),
    "UPI_ID": env("UPI_ID", "panditji@upi"),
    "UPI_NAME": env("UPI_NAME", "Pandit Ji"),
}
WHATSAPP = {
    "PROVIDER": env("WHATSAPP_PROVIDER", "console"),  # console | meta | twilio
    "META_PHONE_NUMBER_ID": env("META_PHONE_NUMBER_ID", ""),
    "META_ACCESS_TOKEN": env("META_ACCESS_TOKEN", ""),
    "META_API_VERSION": env("META_API_VERSION", "v21.0"),
    "TWILIO_ACCOUNT_SID": env("TWILIO_ACCOUNT_SID", ""),
    "TWILIO_AUTH_TOKEN": env("TWILIO_AUTH_TOKEN", ""),
    "TWILIO_WHATSAPP_FROM": env("TWILIO_WHATSAPP_FROM", ""),
    "MAX_ATTEMPTS": env_int("WA_MAX_ATTEMPTS", 6),
    # approved Meta templates per event, e.g. {"booking_confirmed": {"name": "booking_confirmed", "lang": "en"}}
    "TEMPLATES": json.loads(env("WA_TEMPLATES", "{}")),
}
# Backups of ALL data (PostgreSQL + MongoDB) are stored inside MongoDB and kept for BACKUP_RETENTION_DAYS.
BACKUP = {
    "RETENTION_DAYS": env_int("BACKUP_RETENTION_DAYS", 30),
    "INTERVAL_HOURS": env_int("BACKUP_INTERVAL_HOURS", 24),
}
# Run due outbox jobs right after each request commits, so everything works with just `runserver`.
# The separate `run_worker` process adds retries and reminders on top.
OUTBOX_INLINE = env_bool("OUTBOX_INLINE", True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

# ---- Refuse to start a public server with placeholder or missing values ----
if env("APP_ENV") == "production":
    from .production_check import check
    check(dict(os.environ), DEBUG)
