"""Shared dependencies for /api/v2: settings, errors, the signed-in identity, role checks and audit.

Identity comes from Clerk (ADR 0001): every request carries `Authorization: Bearer <session
token>`, checked locally (`app.auth.clerk`). Authorization stays here: the local account (role,
organizations, consents) is found by its Clerk user id, and row-level security is set from the
internal user id only.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import clerk
from app.auth.ratelimit import Rule, limiter
from app.core.config import ConfigurationError, Settings, get_settings
from app.db import rls
from app.db.models import User, utcnow
from app.db.session import get_db
from app.storage import identity as identity_store
from app.storage.audit import audit

__all__ = ["audit"]  # Re-exported: routes record audit entries through `deps.audit`.

ACTIVITY_TOUCH_EVERY = timedelta(minutes=5)
# A sensitive action (deleting the account) needs a first factor verified this recently.
RECENT_FIRST_FACTOR_MINUTES = 10
PRIVACY_POLICY_VERSION = "2026-12-06"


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


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def enforce(scope: str, subject: str, rules: tuple[Rule, ...]) -> None:
    wait = limiter.retry_after(scope, subject, rules)
    if wait:
        raise api_error(429, "too_many_attempts", "Too many attempts. Try again later.", headers={"Retry-After": str(wait)})


@dataclass(frozen=True)
class Identity:
    """A checked Clerk session, with the local account once onboarding is done."""

    claims: clerk.Claims
    user: User | None


def bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def verified_claims(request: Request, settings: Settings) -> clerk.Claims:
    if not (settings.clerk_issuer and settings.clerk_jwks_url):
        raise api_error(503, "service_not_configured", "The account service is not configured on this server.")
    token = bearer_token(request)
    if token is None:
        raise api_error(401, "not_authenticated", "Sign in to use this resource.")
    try:
        return clerk.verify_session_token(token, issuer=settings.clerk_issuer, jwks_url=settings.clerk_jwks_url, authorized_parties=settings.clerk_authorized_parties)
    except clerk.InvalidToken as error:
        raise api_error(401, "not_authenticated", "Sign in to use this resource.") from error
    except clerk.ClerkUnavailable as error:
        raise api_error(503, "identity_unavailable", "The sign-in service cannot be reached. Try again later.") from error


def current_identity(request: Request, db: Session = DbDep, settings: Settings = SettingsDep) -> Identity:
    claims = verified_claims(request, settings)
    # `users` holds no organization data and is read before any context exists (migration 0007).
    user = db.scalar(select(User).where(User.clerk_user_id == claims.subject))
    if user is None:
        return Identity(claims, None)
    rls.set_context(db, user_id=user.id)  # Row-level security: this account's rows (phase 11).
    now = utcnow()
    if user.last_active_at is None or now - user.last_active_at >= ACTIVITY_TOUCH_EVERY:
        user.last_active_at = now  # Inactivity retention (§5.4) counts from the last request.
        db.commit()
    return Identity(claims, user)


def onboarded(identity: Identity) -> User:
    if identity.user is None:
        raise api_error(403, "onboarding_required", "Choose your role to finish creating the account.")
    return identity.user


def second_factor_required(settings: Settings, identity: Identity) -> bool:
    user = identity.user
    return settings.require_recruiter_mfa and user is not None and user.role == "recruiter"


def second_factor_satisfied(settings: Settings, identity: Identity) -> bool:
    """Decision D11: a recruiter has an authenticator app enrolled in Clerk AND a second factor
    verified in this session. Both are needed: Clerk's `fva` also counts the e-mail code it asks
    on a new device ("client trust"), which is not an authenticator."""
    if not identity.claims.second_factor_verified:
        return False
    if not second_factor_required(settings, identity):
        return True
    try:
        return identity_store.totp_enrolled(settings, identity.claims.subject)
    except clerk.ClerkUnavailable as error:
        raise api_error(503, "identity_unavailable", "The sign-in service cannot be reached. Try again later.") from error


def second_factor_pending(settings: Settings, identity: Identity) -> bool:
    return second_factor_required(settings, identity) and not second_factor_satisfied(settings, identity)


def current_user(identity: Identity = Depends(current_identity), settings: Settings = SettingsDep) -> User:
    user = onboarded(identity)
    if second_factor_pending(settings, identity):
        raise api_error(403, "mfa_required", "Confirm your second factor to continue.")
    return user


def require_recent_first_factor(identity: Identity) -> None:
    if not identity.claims.first_factor_within(RECENT_FIRST_FACTOR_MINUTES):
        raise api_error(403, "reverification_required", "Confirm your identity again to continue.")


def require_role(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise api_error(403, "forbidden_role", "This resource is not available for your account type.")
        return user

    return dependency
