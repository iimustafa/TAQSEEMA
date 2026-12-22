import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


DEBUG = env_bool("DEBUG", False)

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-local-dev-only-change-me"
    else:
        raise RuntimeError("SECRET_KEY environment variable is required when DEBUG is off.")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")


def _lan_ip():
    """This computer's address on the local network, so a phone on the same Wi-Fi can open the dev server.
    Connecting a UDP socket only picks the outgoing interface: no packet is sent."""
    import socket

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
    except OSError:
        return ""


# Development only: open the site from a phone on the same network (the navbar's phone button shows the code).
LAN_IP = _lan_ip() if DEBUG and env_bool("LAN_SHARE", True) else ""
if LAN_IP and LAN_IP not in ALLOWED_HOSTS and "*" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(LAN_IP)
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

RAILWAY_DOMAIN = os.getenv("RAILWAY_PUBLIC_DOMAIN", "")
if RAILWAY_DOMAIN:
    ALLOWED_HOSTS.append(RAILWAY_DOMAIN)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RAILWAY_DOMAIN}")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "stadiums",
    "bookings",
    "owner",
    "notifications",
    "player",
    "matches",
    "teams",
    "tournaments",
    "market",
    "kits",
    "assistant",
    "posters",
    "scouting",
    "wallet",
    "professionals",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "notifications.context_processors.unread",
                "market.context_processors.provider",
                "accounts.context_processors.appearance",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


DB_ENGINE = os.getenv("DB_ENGINE", "sqlite").lower()

if os.getenv("DATABASE_URL"):
    import dj_database_url

    DATABASES = {"default": dj_database_url.config(conn_max_age=600)}
elif DB_ENGINE in {"postgres", "postgresql"}:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "kammelna"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.PhoneOrEmailBackend"]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "player:home"
LOGOUT_REDIRECT_URL = "home"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


LANGUAGE_CODE = "ar"
LANGUAGES = [("ar", "العربية")]  # Arabic-only UI: English browsers still get Arabic dates and messages
TIME_ZONE = os.getenv("TIME_ZONE", "Asia/Riyadh")
USE_I18N = True
USE_TZ = True


STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
SERVE_MEDIA = env_bool("SERVE_MEDIA", True)
# Files that must never be reachable at /media/: portfolio originals, voice recordings, test videos, documents.
# They are served only by views that check permissions first.
PRIVATE_MEDIA_ROOT = Path(os.getenv("PRIVATE_MEDIA_ROOT", BASE_DIR / "private_media"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


def env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default

PASSWORD_RESET_TIMEOUT = env_int("PASSWORD_RESET_TIMEOUT", 60 * 60)  # reset links work for one hour


# Booking rules (Phase 2)
BOOKING_WINDOW_DAYS = env_int("BOOKING_WINDOW_DAYS", 30)  # how far ahead players can book
BOOKING_CANCEL_HOURS = env_int("BOOKING_CANCEL_HOURS", 3)  # default for new stadiums; each owner can change theirs
BOOKING_MAX_SLOTS = env_int("BOOKING_MAX_SLOTS", 4)  # most consecutive slots in one booking

# Email: printed to the console unless a real backend is configured.
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "Taqseema <no-reply@taqseema.local>")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10

# Full address of the site, used for links in emails and SMS and for QR check-in codes.
SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8000")
# Who signs the referee accreditation certificates.
CERTIFICATE_SIGNER_NAME = os.getenv("CERTIFICATE_SIGNER_NAME", "مراد الشهري")
CERTIFICATE_SIGNER_TITLE = os.getenv("CERTIFICATE_SIGNER_TITLE", "مدير منصة تقسيمة")

# Booking and match messages outside the app. Off until email and SMS are set up; in-app notifications always work.
# Password-reset emails are sent either way.
NOTIFY_BY_EMAIL = env_bool("NOTIFY_BY_EMAIL", False)
NOTIFY_BY_SMS = env_bool("NOTIFY_BY_SMS", False)

# Web Push (browsers and the iPhone Home Screen app). Generate the keys with
# `python manage.py generate_vapid_keys`; the private key stays on the server. Push is off while they're empty.
WEBPUSH_VAPID_PUBLIC_KEY = os.getenv("WEBPUSH_VAPID_PUBLIC_KEY", "")
WEBPUSH_VAPID_PRIVATE_KEY = os.getenv("WEBPUSH_VAPID_PRIVATE_KEY", "")
WEBPUSH_VAPID_SUBJECT = os.getenv("WEBPUSH_VAPID_SUBJECT", "")  # mailto:you@example.com or https://your-site
WEBPUSH_TIMEOUT = env_int("WEBPUSH_TIMEOUT", 5)
WEBPUSH_BACKGROUND = env_bool("WEBPUSH_BACKGROUND", True)  # send pushes off the request thread
# Push services the server may post to (the subscription endpoint comes from the browser).
WEBPUSH_ALLOWED_HOSTS = env_list(
    "WEBPUSH_ALLOWED_HOSTS",
    "fcm.googleapis.com,updates.push.services.mozilla.com,push.services.mozilla.com,.push.apple.com,.notify.windows.com",
)
WEBPUSH_MAX_DEVICES = env_int("WEBPUSH_MAX_DEVICES", 10)
PWA_VERSION = "3"  # bump to refresh what the service worker keeps for offline use

# SMS for booking status: console (print only), unifonic or taqnyat. See notifications/sms.py.
SMS_BACKEND = os.getenv("SMS_BACKEND", "console")
SMS_SENDER = os.getenv("SMS_SENDER", "TAQSEEMA")
SMS_UNIFONIC_APP_SID = os.getenv("SMS_UNIFONIC_APP_SID", "")
SMS_TAQNYAT_TOKEN = os.getenv("SMS_TAQNYAT_TOKEN", "")

# Smart assistant. ASSISTANT_PROVIDER picks the AI behind it:
#   claude  : Claude API (paid). The SDK reads ANTHROPIC_API_KEY from the environment (.env).
#   gemini, groq : free tiers of OpenAI-compatible APIs; need ASSISTANT_API_KEY.
#   ollama  : a model running on this machine (free, no key).
#   custom  : any OpenAI-compatible API; set ASSISTANT_BASE_URL and ASSISTANT_FREE_MODEL.
ASSISTANT_ENABLED = env_bool("ASSISTANT_ENABLED", True)
ASSISTANT_PROVIDER = os.getenv("ASSISTANT_PROVIDER", "claude").strip().lower()
ASSISTANT_MODEL = os.getenv("ASSISTANT_MODEL", "claude-opus-5-5")  # Claude model
ASSISTANT_API_KEY = os.getenv("ASSISTANT_API_KEY", "")  # key for gemini, groq or custom
ASSISTANT_BASE_URL = os.getenv("ASSISTANT_BASE_URL", "")  # override the provider's address
ASSISTANT_FREE_MODEL = os.getenv("ASSISTANT_FREE_MODEL", "")  # override the provider's default model
ASSISTANT_MAX_TURNS = env_int("ASSISTANT_MAX_TURNS", 20)  # questions per conversation before starting a new one
ASSISTANT_TIMEOUT = env_int("ASSISTANT_TIMEOUT", 45)  # seconds to wait for the AI provider per request
ASSISTANT_RATE_LIMIT = env_int("ASSISTANT_RATE_LIMIT", 30)  # questions per player per hour (0 = no limit)

# Posters. The design (text, numbers, QR) is always drawn by KAMMELNA itself. Optionally, an AI image service can
# paint the background picture behind it: POSTER_IMAGE_PROVIDER=openai means any OpenAI-compatible images API.
POSTER_IMAGE_PROVIDER = os.getenv("POSTER_IMAGE_PROVIDER", "none").strip().lower()  # none | openai
POSTER_IMAGE_API_KEY = os.getenv("POSTER_IMAGE_API_KEY", "")
POSTER_IMAGE_BASE_URL = os.getenv("POSTER_IMAGE_BASE_URL", "")  # e.g. https://api.example.com/v1
POSTER_IMAGE_MODEL = os.getenv("POSTER_IMAGE_MODEL", "")
POSTER_IMAGE_TIMEOUT = env_int("POSTER_IMAGE_TIMEOUT", 60)

# Scouts. Reminder hours before a shared activity (comma separated), and limits against spam and scraping.
SCOUT_REMINDER_HOURS = [int(h) for h in os.getenv("SCOUT_REMINDER_HOURS", "24,3").split(",") if h.strip().isdigit()]
SCOUT_REQUESTS_PER_DAY = env_int("SCOUT_REQUESTS_PER_DAY", 10)  # contact requests + trial invitations per scout
SCOUT_VIEWS_PER_HOUR = env_int("SCOUT_VIEWS_PER_HOUR", 200)  # discovery pages and player profiles per scout
SCOUT_REQUEST_EXPIRY_DAYS = env_int("SCOUT_REQUEST_EXPIRY_DAYS", 14)

# Digital Player Passport (wallet app): the card a player saves on their phone's home screen.
WALLET_SPORT = os.getenv("WALLET_SPORT", "كرة القدم")

# Matches
MATCH_VOTE_HOURS = env_int("MATCH_VOTE_HOURS", 48)  # ratings and MVP voting stay open this long after a match

# Sports professionals (photographers, commentators, referees).
# Speech-to-text for commentary assessments: an OpenAI-compatible /audio/transcriptions API (Whisper).
#   none : not configured; recordings wait with a clear status and are never scored.
#   groq : Groq's Whisper (free tier); openai : OpenAI; custom : set PRO_STT_BASE_URL.
PRO_STT_PROVIDER = os.getenv("PRO_STT_PROVIDER", "none").strip().lower()
PRO_STT_API_KEY = os.getenv("PRO_STT_API_KEY", "")
PRO_STT_BASE_URL = os.getenv("PRO_STT_BASE_URL", "")
PRO_STT_MODEL = os.getenv("PRO_STT_MODEL", "")
PRO_AI_TIMEOUT = env_int("PRO_AI_TIMEOUT", 120)  # seconds per speech-to-text or feedback request
# Default weights of the commentary criteria (percent). A test can override them in the admin.
PRO_COMMENTARY_WEIGHTS = {
    "enthusiasm": 15, "clarity": 15, "event_accuracy": 25, "timing": 20,
    "fluency": 10, "vocabulary": 10, "reaction": 5,
}
PRO_ASSESSMENTS_PER_HOUR = env_int("PRO_ASSESSMENTS_PER_HOUR", 10)  # commentary submissions per user per hour
PRO_REFEREE_ATTEMPTS_PER_DAY = env_int("PRO_REFEREE_ATTEMPTS_PER_DAY", 10)
PRO_ASSESS_IN_BACKGROUND = env_bool("PRO_ASSESS_IN_BACKGROUND", True)  # tests run assessments inline
PRO_AUDIO_MAX_MB = env_int("PRO_AUDIO_MAX_MB", 24)  # Whisper APIs accept about 25 MB
PRO_FREE_SAMPLE_MAX_SECONDS = env_int("PRO_FREE_SAMPLE_MAX_SECONDS", 300)
PRO_PHOTO_MAX_MB = env_int("PRO_PHOTO_MAX_MB", 15)
PRO_PHOTOS_PER_UPLOAD = env_int("PRO_PHOTOS_PER_UPLOAD", 12)
PRO_CANCEL_HOURS = env_int("PRO_CANCEL_HOURS", 12)  # a requester can cancel an accepted request until this many hours before
PRO_REQUESTS_PER_DAY = env_int("PRO_REQUESTS_PER_DAY", 15)  # hiring requests a user can send per day
MARKET_REQUESTS_PER_DAY = env_int("MARKET_REQUESTS_PER_DAY", 20)  # marketplace booking requests a user can send per day
MARKET_CANCEL_HOURS = env_int("MARKET_CANCEL_HOURS", 24)  # a customer can cancel a confirmed booking until this many hours before

# HTTPS hardening for production (DEBUG off). Behind a proxy that terminates TLS (nginx, a PaaS, a tunnel),
# set SECURE_PROXY_SSL_HEADER=1 so Django trusts its X-Forwarded-Proto header.
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", True)
    CSRF_COOKIE_SECURE = env_bool("CSRF_COOKIE_SECURE", True)
    SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 3600)  # raise to 31536000 once HTTPS is confirmed
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
    SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
    if env_bool("SECURE_PROXY_SSL_HEADER", False):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
