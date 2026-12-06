"""Identity routes with Clerk (ADR 0001): the signed-in account, onboarding, and Clerk's webhook.

Sign-up, sign-in, e-mail verification, sessions and the second factor happen in Clerk. A
local account exists only once onboarding is done: the person chooses the role, accepts the
terms (a versioned consent) and the optional consents. No authorization data goes to Clerk.
"""

import json

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v2.deps import (
    PRIVACY_POLICY_VERSION,
    DbDep,
    Identity,
    SettingsDep,
    api_error,
    audit,
    client_key,
    current_identity,
    enforce,
    onboarded,
    second_factor_required,
    second_factor_satisfied,
)
from app.api.v2.schemas import Account, MfaState, OnboardingRequest, OrganizationSummary
from app.auth import clerk
from app.auth.ratelimit import ONBOARDINGS_PER_CLIENT, limiter
from app.core.config import Settings
from app.db import rls
from app.db.models import Consent, User, utcnow
from app.storage import identity as identity_store

router = APIRouter(tags=["Accounts"])


def account_payload(user: User, identity: Identity, settings: Settings) -> Account:
    return Account(
        id=user.id, email=user.email, role=user.role, locale=user.locale, email_verified=user.email_verified_at is not None, created_at=user.created_at,
        organizations=[OrganizationSummary(id=item.organization.id, name=item.organization.name, org_role=item.org_role) for item in sorted(user.memberships, key=lambda item: item.created_at)],
        mfa=MfaState(required=second_factor_required(settings, identity), verified=second_factor_satisfied(settings, identity)),
    )


@router.get("/me/account", response_model=Account, summary="The signed-in account (also while the second factor is pending)")
def get_account(identity: Identity = Depends(current_identity), settings: Settings = SettingsDep) -> Account:
    return account_payload(onboarded(identity), identity, settings)


@router.post("/onboarding", status_code=201, response_model=Account, summary="Finish the account: role, terms and optional consents")
def onboard(body: OnboardingRequest, request: Request, identity: Identity = Depends(current_identity), db: Session = DbDep, settings: Settings = SettingsDep) -> Account:
    if identity.user is not None:
        raise api_error(409, "already_onboarded", "This account is already set up.")
    enforce("onboarding", client_key(request), ONBOARDINGS_PER_CLIENT)
    limiter.hit("onboarding", client_key(request))
    api = identity_store.backend_api(settings)
    if api is None:
        raise api_error(503, "service_not_configured", "The account service is not configured on this server.")
    try:
        details = api.user(identity.claims.subject)
    except clerk.ClerkUnavailable as error:
        raise api_error(503, "identity_unavailable", "The sign-in service cannot be reached. Try again later.") from error
    if details is None or not details.email or not details.email_verified:
        raise api_error(409, "email_not_verified", "Confirm your e-mail address first.")
    if db.scalar(select(User.id).where(User.email == details.email)) is not None:
        # An account made before Clerk keeps its address until it is purged: never linked silently.
        raise api_error(409, "email_in_use", "This e-mail address is already used by another account.")
    now = utcnow()
    user = User(clerk_user_id=identity.claims.subject, email=details.email, role=body.role, locale=body.locale, email_verified_at=now, last_active_at=now)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise api_error(409, "already_onboarded", "This account is already set up.") from error
    rls.set_context(db, user_id=user.id)
    db.add(Consent(user_id=user.id, purpose="processing", policy_version=PRIVACY_POLICY_VERSION))
    if body.marketing:
        db.add(Consent(user_id=user.id, purpose="marketing", policy_version=PRIVACY_POLICY_VERSION))
    audit(db, settings, "account.created", user.id, "user", user.id, role=body.role, policy_version=PRIVACY_POLICY_VERSION)
    db.commit()
    db.refresh(user)
    return account_payload(user, Identity(identity.claims, user), settings)


@router.post("/webhooks/clerk", status_code=204, summary="Clerk's signed user events (Svix): update or erase the local account")
async def clerk_webhook(request: Request, db: Session = DbDep, settings: Settings = SettingsDep) -> Response:
    if not settings.clerk_webhook_secret:
        raise api_error(503, "service_not_configured", "Webhooks are not configured on this server.")
    body = await request.body()
    try:
        clerk.verify_webhook(settings.clerk_webhook_secret, request.headers, body)
        event = json.loads(body)
    except (clerk.InvalidWebhook, ValueError) as error:
        raise api_error(400, "invalid_webhook", "The webhook signature or body is invalid.") from error
    if not isinstance(event, dict):
        raise api_error(400, "invalid_webhook", "The webhook signature or body is invalid.")
    await run_in_threadpool(identity_store.apply_event, db, settings, request.headers["svix-id"][:64], event)
    return Response(status_code=204)
