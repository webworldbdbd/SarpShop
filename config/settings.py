import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
env = os.environ.get
DEBUG = env("DEBUG", "1") == "1"  # set DEBUG=0 in production
SECRET_KEY = env("SECRET_KEY") or ("dev-only-key" if DEBUG else None)
ALLOWED_HOSTS = env("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
ADMIN_URL = env("ADMIN_URL", "manage-panel/")
INSTALLED_APPS = [f"django.contrib.{a}" for a in ("admin", "auth", "contenttypes", "sessions", "messages", "staticfiles")] + ["shop"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "shop.middleware.Maintenance",
    "shop.middleware.OldLinks",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True, "DIRS": [BASE_DIR / "shop" / "templates"], "OPTIONS": {"builtins": ["shop.templatetags.lang"], "context_processors": [
    "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
    "django.contrib.messages.context_processors.messages", "shop.views.common"]}}]
if env("POSTGRES_DB"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": env("POSTGRES_DB"), "USER": env("POSTGRES_USER"), "PASSWORD": env("POSTGRES_PASSWORD"), "HOST": env("POSTGRES_HOST", "localhost")}}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"}]
LOGIN_URL, LOGIN_REDIRECT_URL = "login", "account"
TIME_ZONE, USE_TZ = "Asia/Dhaka", True
STATIC_URL, STATIC_ROOT = "static/", BASE_DIR / "staticfiles"
MEDIA_URL, MEDIA_ROOT = "media/", BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = not DEBUG
AUTHENTICATION_BACKENDS = ["shop.auth.LimitedBackend"]
EMAIL_BACKEND = "django.core.mail.backends." + ("smtp.EmailBackend" if env("EMAIL_HOST") else "console.EmailBackend")
EMAIL_HOST, EMAIL_PORT, EMAIL_USE_TLS = env("EMAIL_HOST", ""), int(env("EMAIL_PORT", "587")), True
EMAIL_HOST_USER, EMAIL_HOST_PASSWORD = env("EMAIL_USER", ""), env("EMAIL_PASSWORD", "")
DEFAULT_FROM_EMAIL = env("EMAIL_FROM") or EMAIL_HOST_USER or "shop@localhost"
TRUST_PROXY_IP = env("TRUST_PROXY") == "1"  # 1 only when the host puts the visitor IP in X-Forwarded-For
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # hosting behind a proxy
if env("CLOUDINARY_URL"):
    STORAGES = {"default": {"BACKEND": "shop.storage.CloudinaryStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}

if env("DATABASE_URL"):
    from urllib.parse import parse_qsl, unquote, urlparse
    u = urlparse(env("DATABASE_URL"))
    DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": u.path.lstrip("/"),
        "USER": unquote(u.username or ""), "PASSWORD": unquote(u.password or ""), "HOST": u.hostname,
        "PORT": u.port or 5432, "OPTIONS": dict(parse_qsl(u.query))}}
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS if h not in ("127.0.0.1", "localhost", "*")]
