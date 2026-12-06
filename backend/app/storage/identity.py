"""Keeping our accounts in step with Clerk's users (ADR 0001).

- `flush_deletions`: Clerk users queued by a local erasure (`clerk_deletions`) are deleted in
  Clerk; a failure keeps the row for the worker's next pass (local erasure never waits).
- `reconcile`: once a day, the worker asks Clerk which linked users still exist and erases the
  local accounts of the others. The local stack is not reachable from the Internet, so this is
  the guarantee; the signed webhook only makes it faster once deployed.
- `apply_event`: a verified webhook event. `user.updated` refreshes the e-mail address,
  `user.deleted` erases the account completely, `user.created` does nothing (a local account
  exists only once onboarding is done). Each delivery is processed once (`webhook_events`).

Every step here is cross-tenant by design and runs in an explicit system scope.
"""

import threading
import time
from collections.abc import Mapping
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import clerk
from app.core.config import Settings
from app.db import rls
from app.db.models import ClerkDeletion, User, WebhookEvent, utcnow
from app.storage import accounts
from app.storage.audit import audit

WEBHOOK_EVENT_RETENTION = timedelta(hours=24)
# A secret key from another Clerk instance would answer "none of these users exist": the
# reconciliation then refuses to erase more than half of the linked accounts at once (when
# there are more than a few) and leaves an audit entry instead. Deleting them stays possible,
# one by one, through the webhook or `DELETE /me`.
MASS_ERASURE_MINIMUM = 5
MASS_ERASURE_SHARE = 0.5


class ReconciliationRefused(Exception):
    """Too many linked accounts look deleted in Clerk at once: a configuration error is likelier."""


def api_for(settings: Settings) -> clerk.ClerkAPI | None:
    """The Backend API client, or None when no secret key is configured."""
    return clerk.ClerkAPI(settings.clerk_api_url, settings.clerk_secret_key) if settings.clerk_secret_key else None


# Tests (and nothing else) replace the Backend API client.
api_override: object | None = None


def backend_api(settings: Settings):
    return api_override if api_override is not None else api_for(settings)


# Recruiters' authenticator enrolment (decision D11), read from Clerk. Only a positive answer is
# kept, for 5 minutes: enrolling takes effect at once, removing it within 5 minutes.
TOTP_CACHE_SECONDS = 300
_totp_enrolled: dict[str, float] = {}
_totp_lock = threading.Lock()


def totp_enrolled(settings: Settings, clerk_user_id: str) -> bool:
    """Whether the Clerk user has an authenticator app enrolled. Raises ClerkUnavailable."""
    now = time.monotonic()
    with _totp_lock:
        if _totp_enrolled.get(clerk_user_id, 0) > now:
            return True
    api = backend_api(settings)
    if api is None:
        raise clerk.ClerkUnavailable("The Backend API is not configured.")
    details = api.user(clerk_user_id)
    enrolled = bool(details and details.totp_enabled)
    with _totp_lock:
        if enrolled:
            _totp_enrolled[clerk_user_id] = now + TOTP_CACHE_SECONDS
        else:
            _totp_enrolled.pop(clerk_user_id, None)
    return enrolled


def forget_totp(clerk_user_id: str | None = None) -> None:
    with _totp_lock:
        if clerk_user_id is None:
            _totp_enrolled.clear()
        else:
            _totp_enrolled.pop(clerk_user_id, None)


def flush_deletions(db: Session, settings: Settings, limit: int = 50) -> int:
    """Delete queued Clerk users; stop at the first failure (Clerk unreachable) and retry later."""
    api = backend_api(settings)
    if api is None:
        return 0
    done = 0
    with rls.system_scope(db):
        rows = db.scalars(select(ClerkDeletion).order_by(ClerkDeletion.created_at).limit(limit)).all()
        for row in rows:
            try:
                api.delete_user(row.clerk_user_id)
            except clerk.ClerkUnavailable:
                row.attempts += 1
                row.last_attempt_at = utcnow()
                break
            db.delete(row)
            done += 1
        db.commit()
    return done


def reconcile(db: Session, settings: Settings) -> int:
    """Erase the local accounts whose Clerk user no longer exists. Returns how many."""
    api = backend_api(settings)
    if api is None:
        return 0
    with rls.system_scope(db):
        linked = db.scalars(select(User).where(User.clerk_user_id.is_not(None))).all()
        if not linked:
            return 0
        existing = api.existing([user.clerk_user_id for user in linked])
        gone = [user for user in linked if user.clerk_user_id not in existing]
        if len(gone) > MASS_ERASURE_MINIMUM and len(gone) > MASS_ERASURE_SHARE * len(linked):
            audit(db, settings, "identity.reconciliation_refused", None, linked=len(linked), missing=len(gone))
            db.commit()
            raise ReconciliationRefused(f"{len(gone)} of {len(linked)} linked accounts are missing in Clerk; check CLERK_SECRET_KEY.")
        originals: list[str] = []
        for user in gone:
            originals += accounts.erase(db, settings, user, delete_identity=False, reason="identity_deleted")
        db.commit()
    accounts.remove_files(originals)
    return len(gone)


def purge_webhook_events(db: Session, now: datetime) -> int:
    with rls.system_scope(db):
        removed = db.execute(delete(WebhookEvent).where(WebhookEvent.received_at < now - WEBHOOK_EVENT_RETENTION).returning(WebhookEvent.id)).all()
        db.commit()
    return len(removed)


def apply_event(db: Session, settings: Settings, delivery_id: str, event: Mapping) -> str:
    """Apply one verified webhook event; returns what was done (for the response, never logged)."""
    with rls.system_scope(db):
        db.add(WebhookEvent(id=delivery_id))
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return "duplicate"
        kind = event.get("type")
        data = event.get("data") or {}
        clerk_id = str(data.get("id") or "")
        user = db.scalar(select(User).where(User.clerk_user_id == clerk_id)) if clerk_id else None
        outcome = "ignored"
        originals: list[str] = []
        if kind == "user.deleted" and user is not None:
            originals = accounts.erase(db, settings, user, delete_identity=False, reason="identity_deleted")
            outcome = "erased"
        elif kind == "user.updated" and user is not None:
            forget_totp(clerk_id)  # The authenticator may have been removed: ask Clerk again.
            details = clerk.primary_email(data)
            taken = details.email and db.scalar(select(User.id).where(User.email == details.email, User.id != user.id))
            if details.email and details.email_verified and not taken and details.email != user.email:
                user.email = details.email
                user.email_verified_at = user.email_verified_at or utcnow()
                audit(db, settings, "account.email_updated", user.id, "user", user.id)
                outcome = "updated"
        db.commit()
    accounts.remove_files(originals)
    return outcome
