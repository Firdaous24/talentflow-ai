"""Second factor (phase 11, decision D11): time-based codes, mandatory for recruiters.

A recruiter's session opens unconfirmed: every data route answers 403 `mfa_required` until
the second factor is confirmed for that session (`deps.current_user`). The first sign-in
enrolls an authenticator application (setup, then enable); later sign-ins confirm a code
(verify), or a single-use recovery code when the device is lost.

- Enabling and verifying rotate the session identifier (and so the CSRF token).
- The secret is sealed with the master key; recovery codes are kept as keyed hashes only.
- A code is accepted once (replay refused); failures are rate limited per account.
- The audit log records the event and the method, never a code or a secret.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.v2.auth import account_payload, enforce, set_cookie
from app.api.v2.deps import DbDep, SettingsDep, api_error, audit, current_session
from app.api.v2.schemas import LoginResponse, MfaCode, MfaEnabled, MfaSetup
from app.auth import mfa
from app.auth.ratelimit import MFA_FAILURES_PER_ACCOUNT, limiter
from app.auth.security import csrf_token, new_token
from app.core.config import Settings
from app.db.models import AuthSession, MfaRecoveryCode, User, utcnow
from app.storage.crypto import DecryptionFailed, EncryptionNotConfigured, master_key, open_sealed, seal

router = APIRouter(prefix="/auth/mfa", tags=["Accounts"])
SCOPE = "mfa-account"


def sealing_key() -> bytes:
    try:
        return master_key()
    except EncryptionNotConfigured as error:
        raise api_error(503, "encryption_not_configured", "Encrypted storage is not configured on this server.") from error


def _context(user: User) -> str:
    return f"mfa-secret|{user.id}"


def recruiter_session(auth_session: AuthSession = Depends(current_session)) -> AuthSession:
    if auth_session.user.role != "recruiter":
        raise api_error(403, "forbidden_role", "This resource is not available for your account type.")
    return auth_session


def _secret(user: User, key: bytes) -> str:
    try:
        return open_sealed(key, user.mfa_secret_enc, _context(user)).decode("ascii")
    except DecryptionFailed as error:
        raise api_error(503, "mfa_unreadable", "The second factor cannot be read with the server's current key.") from error


def _failed(db: Session, settings: Settings, user: User) -> None:
    limiter.hit(SCOPE, str(user.id))
    audit(db, settings, "auth.mfa_failed", user.id, "user", user.id)
    db.commit()
    raise api_error(400, "invalid_mfa_code", "This code is not valid. Check the time on your device and try again.")


def _rotated(db: Session, request: Request, settings: Settings, auth_session: AuthSession, payload_type: type[LoginResponse], **extra: object) -> JSONResponse:
    """Replace the session with a confirmed one (new identifier, same absolute expiry)."""
    user = auth_session.user
    token, digest = new_token()
    now = utcnow()
    fresh = AuthSession(user_id=user.id, token_hash=digest, last_seen_at=now, expires_at=auth_session.expires_at, mfa_verified_at=now)
    db.delete(auth_session)
    db.add(fresh)
    db.commit()
    db.refresh(user)
    seed = request.cookies.get(settings.csrf_cookie, "")
    payload = payload_type(account=account_payload(user, fresh), csrf_token=csrf_token(settings.secret_key, seed, token), **extra)
    response = JSONResponse(payload.model_dump(mode="json"))
    set_cookie(response, settings, settings.session_cookie, token, max(int((fresh.expires_at - now).total_seconds()), 1), "lax")
    return response


@router.post("/setup", response_model=MfaSetup, summary="Start enrolling an authenticator application")
def setup(auth_session: AuthSession = Depends(recruiter_session), db: Session = DbDep, settings: Settings = SettingsDep, key: bytes = Depends(sealing_key)) -> MfaSetup:
    user = auth_session.user
    if user.mfa_enabled_at is not None:
        raise api_error(409, "mfa_already_enabled", "The second factor is already enabled for this account.")
    secret = mfa.new_secret()
    user.mfa_secret_enc = seal(key, secret.encode("ascii"), _context(user))
    user.mfa_last_step = None
    audit(db, settings, "auth.mfa_setup", user.id, "user", user.id)
    db.commit()
    return MfaSetup(secret=secret, otpauth_uri=mfa.otpauth_uri(secret, user.email))


@router.post("/enable", response_model=MfaEnabled, summary="Confirm the first code and turn the second factor on")
def enable(body: MfaCode, request: Request, auth_session: AuthSession = Depends(recruiter_session), db: Session = DbDep, settings: Settings = SettingsDep, key: bytes = Depends(sealing_key)) -> JSONResponse:
    user = auth_session.user
    enforce(SCOPE, str(user.id), MFA_FAILURES_PER_ACCOUNT)
    db.refresh(user, with_for_update=True)
    if user.mfa_enabled_at is not None:
        raise api_error(409, "mfa_already_enabled", "The second factor is already enabled for this account.")
    if user.mfa_secret_enc is None:
        raise api_error(409, "mfa_setup_required", "Start the setup of the second factor first.")
    step = mfa.matching_step(_secret(user, key), body.code, None)
    if step is None:
        _failed(db, settings, user)
    limiter.reset(SCOPE, str(user.id))
    user.mfa_enabled_at = utcnow()
    user.mfa_last_step = step
    codes = mfa.new_recovery_codes()
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    db.add_all(MfaRecoveryCode(user_id=user.id, code_hash=mfa.recovery_hash(settings.secret_key, code)) for code in codes)
    audit(db, settings, "auth.mfa_enabled", user.id, "user", user.id)
    return _rotated(db, request, settings, auth_session, MfaEnabled, recovery_codes=codes)


@router.post("/verify", response_model=LoginResponse, summary="Confirm the second factor for this session")
def verify(body: MfaCode, request: Request, auth_session: AuthSession = Depends(recruiter_session), db: Session = DbDep, settings: Settings = SettingsDep, key: bytes = Depends(sealing_key)) -> JSONResponse:
    user = auth_session.user
    enforce(SCOPE, str(user.id), MFA_FAILURES_PER_ACCOUNT)
    db.refresh(user, with_for_update=True)
    if user.mfa_enabled_at is None:
        raise api_error(409, "mfa_setup_required", "Start the setup of the second factor first.")
    if mfa.looks_like_recovery(body.code):
        row = db.scalar(select(MfaRecoveryCode).where(
            MfaRecoveryCode.user_id == user.id, MfaRecoveryCode.code_hash == mfa.recovery_hash(settings.secret_key, body.code), MfaRecoveryCode.used_at.is_(None),
        ).with_for_update())
        if row is None:
            _failed(db, settings, user)
        row.used_at = utcnow()
        method = "recovery_code"
    else:
        step = mfa.matching_step(_secret(user, key), body.code, user.mfa_last_step)
        if step is None:
            _failed(db, settings, user)
        user.mfa_last_step = step
        method = "totp"
    limiter.reset(SCOPE, str(user.id))
    audit(db, settings, "auth.mfa_verified", user.id, "user", user.id, method=method)
    return _rotated(db, request, settings, auth_session, LoginResponse)
