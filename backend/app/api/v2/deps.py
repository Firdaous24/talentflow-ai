"""Shared dependencies for /api/v2: settings, errors, current session, role checks and audit."""

from collections.abc import Callable, Iterator
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.security import hash_token
from app.core.config import ConfigurationError, Settings, get_settings
from app.db import rls
from app.db.models import AuthSession, User, utcnow
from app.db.session import get_db
from app.storage.audit import audit

__all__ = ["audit"]  # Re-exported: routes record audit entries through `deps.audit`.

SESSION_ABSOLUTE = timedelta(days=7)
SESSION_IDLE = timedelta(hours=12)
SESSION_TOUCH_EVERY = timedelta(minutes=5)
PRIVACY_POLICY_VERSION = "2026-11-27"


def api_error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message}, headers=headers)


def settings_dependency() -> Settings:
    try:
        return get_settings()
    except ConfigurationError as error:
        raise api_error(503, "service_not_configured", "The account service is not configured on this server.") from error


def database(settings: Settings = Depends(settings_dependency)) -> Iterator[Session]:
    yield from get_db()


SettingsDep = Depends(settings_dependency)
DbDep = Depends(database)


def session_token(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(settings.session_cookie) or None


def current_session(request: Request, db: Session = DbDep, settings: Settings = SettingsDep) -> AuthSession:
    token = session_token(request, settings)
    row = db.scalar(select(AuthSession).options(joinedload(AuthSession.user)).where(AuthSession.token_hash == hash_token(token))) if token else None
    now = utcnow()
    if row is None or row.expires_at <= now or row.last_seen_at + SESSION_IDLE <= now:
        raise api_error(401, "not_authenticated", "Sign in to use this resource.")
    rls.set_context(db, user_id=row.user_id)  # Row-level security: this account's rows (phase 11).
    if now - row.last_seen_at >= SESSION_TOUCH_EVERY:
        row.last_seen_at = now
        row.user.last_active_at = now
        db.commit()
    return row


def mfa_pending(auth_session: AuthSession) -> bool:
    """Recruiters must confirm their second factor in each session (phase 11, decision D11)."""
    return auth_session.user.role == "recruiter" and auth_session.mfa_verified_at is None


def current_user(auth_session: AuthSession = Depends(current_session)) -> User:
    if mfa_pending(auth_session):
        raise api_error(403, "mfa_required", "Confirm your second factor to continue.")
    return auth_session.user


def require_role(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise api_error(403, "forbidden_role", "This resource is not available for your account type.")
        return user

    return dependency
