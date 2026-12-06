"""Signed-in account management: language, consents and complete deletion (CV content included)."""

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v2.deps import (
    PRIVACY_POLICY_VERSION,
    DbDep,
    Identity,
    SettingsDep,
    api_error,
    audit,
    current_identity,
    current_user,
    onboarded,
    require_recent_first_factor,
)
from app.api.v2.identity import account_payload
from app.api.v2.schemas import (
    Account,
    ConsentRecord,
    Consents,
    ConsentState,
    ConsentUpdate,
    EditablePurpose,
    UpdateAccountRequest,
)
from app.core.config import Settings
from app.db.models import CONSENT_PURPOSES, Consent, Membership, User, utcnow
from app.storage import accounts
from app.storage import identity as identity_store

router = APIRouter(prefix="/me", tags=["Accounts"])


@router.patch("", response_model=Account, summary="Update account preferences")
def update_account(body: UpdateAccountRequest, user: User = Depends(current_user), identity: Identity = Depends(current_identity), db: Session = DbDep, settings: Settings = SettingsDep) -> Account:
    user.locale = body.locale
    db.commit()
    return account_payload(user, identity, settings)


@router.delete("", status_code=204, summary="Delete the account and its personal data (here and in Clerk)")
def delete_account(identity: Identity = Depends(current_identity), db: Session = DbDep, settings: Settings = SettingsDep) -> Response:
    # Erasure never waits for the second factor: a recruiter who enrolled one verified it at sign-in
    # (Clerk asks for it), and one who never enrolled can still leave. A first factor verified in the
    # last 10 minutes (Clerk reverification) replaces the password.
    user = onboarded(identity)
    require_recent_first_factor(identity)
    originals = accounts.erase(db, settings, user)
    db.commit()
    accounts.remove_files(originals)
    # The Clerk user goes now when Clerk answers; otherwise the worker retries (clerk_deletions).
    identity_store.flush_deletions(db, settings)
    return Response(status_code=204)


def consent_payload(db: Session, user: User) -> Consents:
    rows = db.scalars(select(Consent).where(Consent.user_id == user.id).order_by(Consent.granted_at, Consent.id)).all()
    active = {row.purpose: row for row in rows if row.withdrawn_at is None}
    return Consents(
        current_policy_version=PRIVACY_POLICY_VERSION,
        consents=[ConsentState(purpose=purpose, granted=purpose in active, policy_version=active[purpose].policy_version if purpose in active else None, granted_at=active[purpose].granted_at if purpose in active else None) for purpose in CONSENT_PURPOSES],
        history=[ConsentRecord(purpose=row.purpose, policy_version=row.policy_version, granted_at=row.granted_at, withdrawn_at=row.withdrawn_at) for row in rows],
    )


@router.get("/consents", response_model=Consents, summary="Current consents and their versioned history")
def get_consents(user: User = Depends(current_user), db: Session = DbDep) -> Consents:
    return consent_payload(db, user)


@router.put("/consents/{purpose}", response_model=Consents, summary="Grant or withdraw one consent purpose")
def update_consent(body: ConsentUpdate, purpose: EditablePurpose = Path(), user: User = Depends(current_user), db: Session = DbDep, settings: Settings = SettingsDep) -> Consents:
    if purpose == "model_assistance":
        raise api_error(409, "consent_per_request", "Model assistance is consented to for each request, never in advance.")
    if purpose == "recruiter_visibility" and user.role != "candidate":
        raise api_error(403, "forbidden_role", "Only candidates can make their profile visible to recruiters.")
    if purpose == "processing" and not body.granted:
        raise api_error(409, "consent_required", "Processing is required for the account. Delete the account to withdraw it.")
    current = db.scalar(select(Consent).where(Consent.user_id == user.id, Consent.purpose == purpose, Consent.withdrawn_at.is_(None)).with_for_update())
    now = utcnow()
    if current is not None:
        # A grant made at sign-up carries the database's clock (server default), which can run
        # slightly ahead of this process: a withdrawal is never dated before its grant.
        now = max(now, current.granted_at)
    if body.granted and (current is None or current.policy_version != PRIVACY_POLICY_VERSION):
        if current is not None:
            current.withdrawn_at = now
            db.flush()
        db.add(Consent(user_id=user.id, purpose=purpose, policy_version=PRIVACY_POLICY_VERSION, granted_at=now))
        audit(db, settings, "consent.granted", user.id, "user", user.id, purpose=purpose, policy_version=PRIVACY_POLICY_VERSION)
    elif not body.granted and current is not None:
        current.withdrawn_at = now
        audit(db, settings, "consent.withdrawn", user.id, "user", user.id, purpose=purpose, policy_version=current.policy_version)
    db.commit()
    return consent_payload(db, user)


def member_count(db: Session, organization_id) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == organization_id)) or 0
