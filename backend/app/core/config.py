"""Runtime settings for the account platform (/api/v2), read from the environment only.

No secret has a default value. /api/v1 (the public demo) never reads these
settings, so it keeps working when they are absent; /api/v2 answers 503
`service_not_configured` instead of starting with an unsafe configuration.
"""

import os
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy.engine import URL, make_url

MIN_SECRET_LENGTH = 32
PLACEHOLDER_PREFIX = "change-me"


class ConfigurationError(RuntimeError):
    """The environment does not provide a safe configuration for /api/v2."""


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return default
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be true or false.")


def database_url() -> URL:
    """DATABASE_URL, or a URL assembled from POSTGRES_* (password escaped by SQLAlchemy)."""
    explicit = os.environ.get("DATABASE_URL", "").strip()
    if explicit:
        url = make_url(explicit)
    else:
        user, password, name = (os.environ.get(key, "").strip() for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"))
        if not (user and password and name):
            raise ConfigurationError("Set DATABASE_URL, or POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB.")
        url = URL.create(
            "postgresql+psycopg", username=user, password=password, database=name,
            host=os.environ.get("POSTGRES_HOST", "db").strip() or "db",
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
        )
    if url.get_backend_name() != "postgresql":
        raise ConfigurationError("The account platform requires PostgreSQL.")
    return url.set(drivername="postgresql+psycopg")


@dataclass(frozen=True)
class Settings:
    database_url: URL
    secret_key: bytes
    app_base_url: str
    email_backend: str
    smtp_host: str
    smtp_port: int
    mail_from: str
    # Identity with Clerk (ADR 0001). Optional here: without them the worker and the demo still
    # run, and account routes answer 503 service_not_configured.
    clerk_publishable_key: str | None = None
    clerk_secret_key: str | None = None
    clerk_webhook_secret: str | None = None
    clerk_api_url: str = "https://api.clerk.com/v1"
    clerk_authorized_parties: tuple[str, ...] = ()
    # The backend's rule: a recruiter's request needs a second factor verified in the session.
    # On in development and test; it can be turned off in production while the Clerk plan does
    # not include multi-factor authentication (an honest, documented limit: ADR 0001).
    require_recruiter_mfa: bool = True

    @property
    def clerk_frontend_api(self) -> str | None:
        from app.auth.clerk import frontend_api_host

        return frontend_api_host(self.clerk_publishable_key or "")

    @property
    def clerk_issuer(self) -> str | None:
        host = self.clerk_frontend_api
        return f"https://{host}" if host else None

    @property
    def clerk_jwks_url(self) -> str | None:
        issuer = self.clerk_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    secret = os.environ.get("TALENTFLOW_SECRET_KEY", "")
    if len(secret) < MIN_SECRET_LENGTH or secret.lower().startswith(PLACEHOLDER_PREFIX):
        raise ConfigurationError("TALENTFLOW_SECRET_KEY must be a generated secret of at least 32 characters.")
    email_backend = os.environ.get("EMAIL_BACKEND", "smtp").strip().lower()
    if email_backend not in {"smtp", "memory"}:
        raise ConfigurationError("EMAIL_BACKEND must be smtp or memory.")
    app_base_url = os.environ.get("APP_BASE_URL", "http://localhost:5173").strip().rstrip("/")
    parties = tuple(item.strip().rstrip("/") for item in os.environ.get("CLERK_AUTHORIZED_PARTIES", "").split(",") if item.strip())
    return Settings(
        database_url=database_url(),
        secret_key=secret.encode("utf-8"),
        app_base_url=app_base_url,
        email_backend=email_backend,
        smtp_host=os.environ.get("SMTP_HOST", "mailpit").strip(),
        smtp_port=int(os.environ.get("SMTP_PORT", "1025")),
        mail_from=os.environ.get("MAIL_FROM", "TalentFlow AI <no-reply@talentflow.example>").strip(),
        # The Vite-style name is accepted too, as Clerk's quickstart writes it.
        clerk_publishable_key=(os.environ.get("CLERK_PUBLISHABLE_KEY") or os.environ.get("VITE_CLERK_PUBLISHABLE_KEY") or "").strip() or None,
        clerk_secret_key=os.environ.get("CLERK_SECRET_KEY", "").strip() or None,
        clerk_webhook_secret=os.environ.get("CLERK_WEBHOOK_SIGNING_SECRET", "").strip() or None,
        clerk_api_url=os.environ.get("CLERK_API_URL", "https://api.clerk.com/v1").strip().rstrip("/"),
        clerk_authorized_parties=parties or (app_base_url,),
        require_recruiter_mfa=_flag("REQUIRE_RECRUITER_MFA", True),
    )
