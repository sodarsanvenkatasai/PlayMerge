import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
PRODUCTION = os.getenv("PM_PRODUCTION") == "1"
DEBUG = not PRODUCTION
SECRET_KEY = os.getenv("PM_SECRET_KEY")
if PRODUCTION and not SECRET_KEY:
    raise ImproperlyConfigured("Set PM_SECRET_KEY")
if not SECRET_KEY:
    key = BASE_DIR / ".local-key"
    if not key.exists():
        key.write_text(get_random_secret_key(), encoding="utf8")
    SECRET_KEY = key.read_text(encoding="utf8")
ALLOWED_HOSTS = os.getenv("PM_HOSTS", "127.0.0.1,localhost,[::1]").split(",")
if PRODUCTION:
    SECURE_SSL_REDIRECT = True
    CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 3600
    SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_PRELOAD = False
    if os.getenv("PM_TRUST_PROXY") == "1":
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "matches",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.traffic.TrafficGuard",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"traffic_summary": {"()": "config.traffic.GuardLogFilter"}},
    "loggers": {"django.request": {"filters": ["traffic_summary"], "propagate": True}},
}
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
                "matches.accounts.unread",
            ]
        },
    }
]
WSGI_APPLICATION = "config.wsgi.application"
if os.getenv("PM_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["PM_DB_NAME"],
            "USER": os.getenv("PM_DB_USER", "playmerge"),
            "PASSWORD": os.environ["PM_DB_PASSWORD"],
            "HOST": os.getenv("PM_DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("PM_DB_PORT", "5432"),
            "OPTIONS": {"sslmode": os.getenv("PM_SSLMODE", "prefer")},
        }
    }
elif PRODUCTION:
    raise ImproperlyConfigured("Set PM_DB_NAME and PostgreSQL credentials")
else:
    # SQLite has no FOR UPDATE. Acquire its write lock at BEGIN, before checking capacity.
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("PM_LOCAL_DB", "playmerge.sqlite3"),
            "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 15},
        }
    }
# The optional portable test cluster ships without named timezone files.
if not PRODUCTION and os.getenv("PM_PORTABLE_PG") == "1":
    DATABASES["default"]["TIME_ZONE"] = "GMT"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/me/"
LOGOUT_REDIRECT_URL = "/matches/"
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = not PRODUCTION
WHITENOISE_AUTOREFRESH = not PRODUCTION
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CSRF_FAILURE_VIEW = "matches.views.csrf_failed"

PM_WHATSAPP_ENABLED = os.getenv("PM_WHATSAPP_ENABLED") == "1"
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
PM_VERIFY_SID = os.getenv("PM_VERIFY_SID", "")
PM_WHATSAPP_FROM = os.getenv("PM_WHATSAPP_FROM", "")
PM_CONTENT_SID = os.getenv("PM_CONTENT_SID", "")
FILE_UPLOAD_MAX_MEMORY_SIZE = 524288

# The sample mailbox is limited to the local demo and reserved test addresses.
PM_MAIL_TEST = os.getenv("PM_MAIL_TEST") == "1" and not PRODUCTION
PM_MAIL_SYNC = False
PM_MAIL_HOME = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PlayMerge"
PM_MAIL_DIR = Path(os.getenv("PM_MAIL_DIR") or PM_MAIL_HOME / "TestMail")
PM_GMAIL_FILE = PM_MAIL_HOME / "gmail.xml"
PM_SMTP_USER = os.getenv("PM_SMTP_USER", "")
PM_SMTP_PASSWORD = os.getenv("PM_SMTP_PASSWORD", "")
PM_SMTP_HOST = os.getenv("PM_SMTP_HOST", "smtp.gmail.com")
PM_SMTP_PORT = int(os.getenv("PM_SMTP_PORT", "587"))

PM_RZP_KEY = os.getenv("PM_RZP_KEY", "")
PM_RZP_SECRET = os.getenv("PM_RZP_SECRET", "")
PM_RZP_HOST = os.getenv("PM_RZP_HOST", "")
PM_RZP_LIVE = os.getenv("PM_RZP_LIVE") == "1"
