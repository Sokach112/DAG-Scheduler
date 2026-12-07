"""Environment-backed runtime configuration."""

import os


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


APP_ENV = os.environ.get("DAG_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

_default_origins = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:8000,http://127.0.0.1:8000"
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "DAG_CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

COOKIE_SECURE = _env_bool("DAG_COOKIE_SECURE", IS_PRODUCTION)
COOKIE_SAMESITE = os.environ.get("DAG_COOKIE_SAMESITE", "lax").strip().lower()
if COOKIE_SAMESITE not in {"lax", "strict", "none"}:
    COOKIE_SAMESITE = "lax"
SESSION_DAYS = _env_int("DAG_SESSION_DAYS", 7)

TRUST_PROXY = _env_bool("DAG_TRUST_PROXY", False)
RATE_LIMIT_ENABLED = _env_bool("DAG_RATE_LIMIT", True)
RATE_LIMIT_LOGIN = _env_int("DAG_RATE_LIMIT_LOGIN", 10)
RATE_LIMIT_WINDOW_SECONDS = _env_int("DAG_RATE_LIMIT_WINDOW", 300)

PUBLIC_BASE_URL = os.environ.get(
    "DAG_PUBLIC_BASE_URL", "http://localhost:5173").rstrip("/")

INVITE_DAYS = _env_int("DAG_INVITE_DAYS", 7)
RESET_MINUTES = _env_int("DAG_RESET_MINUTES", 30)
BOOTSTRAP_TOKEN = os.environ.get("DAG_BOOTSTRAP_TOKEN", "").strip()

SMTP_HOST = os.environ.get("DAG_SMTP_HOST", "").strip()
SMTP_PORT = _env_int("DAG_SMTP_PORT", 587)
SMTP_USERNAME = os.environ.get("DAG_SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.environ.get("DAG_SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("DAG_SMTP_FROM", "no-reply@localhost")
SMTP_STARTTLS = _env_bool("DAG_SMTP_STARTTLS", True)

OIDC_ISSUER = os.environ.get("DAG_OIDC_ISSUER", "").strip()
OIDC_CLIENT_ID = os.environ.get("DAG_OIDC_CLIENT_ID", "").strip()
OIDC_CLIENT_SECRET = os.environ.get("DAG_OIDC_CLIENT_SECRET", "")
OIDC_REDIRECT_URI = os.environ.get(
    "DAG_OIDC_REDIRECT_URI",
    "http://localhost:8000/auth/oidc/callback").strip()
OIDC_SCOPES = os.environ.get(
    "DAG_OIDC_SCOPES", "openid email profile").strip()
OIDC_AUTO_CREATE = _env_bool("DAG_OIDC_AUTO_CREATE", False)
