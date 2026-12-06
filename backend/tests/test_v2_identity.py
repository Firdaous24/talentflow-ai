"""Identity with Clerk (ADR 0001) through the real API and database: onboarding, the recruiter
second-factor rule, consents, deletion here and in Clerk, the signed webhook, the daily
reconciliation and the purge of accounts made before Clerk. Clerk itself is `clerk_fake`."""

from datetime import timedelta

import clerk_fake
import pytest
from conftest import TEST_SECRET, new_v2_client
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session
from v2_helpers import authenticate, login, onboard, sign_up, unsafe

from app.api.v2.deps import PRIVACY_POLICY_VERSION
from app.auth import mailer
from app.auth.security import pseudonym
from app.db.models import AuditLog, ClerkDeletion, Consent, Membership, Organization, User, WebhookEvent, utcnow
from app.worker import reconcile, run_once


def db(url: str) -> Session:
    return Session(create_engine(url))


def detail(response) -> str:
    return response.json()["detail"]["code"]


def count(url: str, model) -> int:
    with db(url) as session:
        return session.scalar(select(func.count()).select_from(model))


# --- Onboarding --------------------------------------------------------------


def test_onboarding_creates_the_local_account_from_the_verified_clerk_address(v2_client, v2_env):
    subject = clerk_fake.CLERK.add("Ada.Candidate@Example.com")
    authenticate(v2_client, subject)
    before = v2_client.get("/api/v2/me/account")
    assert (before.status_code, detail(before)) == (403, "onboarding_required")
    assert count(v2_env, User) == 0  # Nothing is stored for someone who never finishes onboarding.
    created = onboard(v2_client, "candidate", marketing=True, locale="ar")
    assert created.status_code == 201, created.text
    account = created.json()
    assert (account["email"], account["role"], account["locale"], account["email_verified"], account["organizations"]) == ("ada.candidate@example.com", "candidate", "ar", True, [])
    assert account["mfa"] == {"required": False, "verified": False}
    assert v2_client.get("/api/v2/me/account").json()["id"] == account["id"]
    overview = v2_client.get("/api/v2/candidate/overview").json()
    assert overview["next_step"] == "upload_cv"
    with db(v2_env) as session:
        user = session.scalar(select(User))
        assert (user.clerk_user_id, user.email_verified_at is not None, user.last_active_at is not None) == (subject, True, True)
        consents = {row.purpose: row.policy_version for row in session.scalars(select(Consent))}
        assert consents == {"processing": PRIVACY_POLICY_VERSION, "marketing": PRIVACY_POLICY_VERSION}
        created_entry = session.scalar(select(AuditLog).where(AuditLog.action == "account.created"))
        assert created_entry.details == {"role": "candidate", "policy_version": PRIVACY_POLICY_VERSION}
        assert created_entry.actor_ref == pseudonym(TEST_SECRET.encode(), account["id"])
        assert "example.com" not in repr(session.execute(text("SELECT * FROM audit_log")).all())


@pytest.mark.parametrize("body", [
    {"role": "candidate", "accept_terms": False},
    {"role": "candidate"},
    {"role": "admin", "accept_terms": True},
    {"accept_terms": True},
    {"role": "candidate", "accept_terms": True, "locale": "de"},
    {"role": "candidate", "accept_terms": True, "email": "other@example.com"},
])
def test_onboarding_needs_the_terms_and_a_self_service_role(v2_client, v2_env, body):
    authenticate(v2_client, clerk_fake.CLERK.add("terms@example.com"))
    assert v2_client.post("/api/v2/onboarding", json=body).status_code == 422
    assert count(v2_env, User) == 0


def test_onboarding_happens_once(v2_client, v2_env):
    sign_up(v2_client, "once@example.com", "candidate")
    again = onboard(v2_client, "recruiter")
    assert (again.status_code, detail(again)) == (409, "already_onboarded")
    assert v2_client.get("/api/v2/me/account").json()["role"] == "candidate"


def test_onboarding_needs_an_address_verified_by_clerk(v2_client, v2_env):
    authenticate(v2_client, clerk_fake.CLERK.add("unverified@example.com", verified=False))
    assert detail(onboard(v2_client)) == "email_not_verified"
    authenticate(v2_client, clerk_fake.new_id("user"))  # A token for a user Clerk does not know.
    assert detail(onboard(v2_client)) == "email_not_verified"
    assert count(v2_env, User) == 0


def test_an_address_already_used_here_is_never_linked_silently(v2_client, v2_env):
    with db(v2_env) as session:
        session.execute(text("INSERT INTO users (id, email, role) VALUES (gen_random_uuid(), 'legacy@example.com', 'candidate')"))
        session.commit()
    authenticate(v2_client, clerk_fake.CLERK.add("Legacy@example.com"))
    response = onboard(v2_client)
    assert (response.status_code, detail(response)) == (409, "email_in_use")
    with db(v2_env) as session:
        assert session.scalars(select(User.clerk_user_id)).all() == [None]


def test_onboarding_waits_for_clerk_when_it_cannot_be_reached(v2_client, v2_env):
    authenticate(v2_client, clerk_fake.CLERK.add("later@example.com"))
    clerk_fake.CLERK.unavailable = True
    response = onboard(v2_client)
    assert (response.status_code, detail(response)) == (503, "identity_unavailable")
    clerk_fake.CLERK.unavailable = False
    assert onboard(v2_client).status_code == 201


def test_onboarding_is_rate_limited_per_client(v2_client, v2_env):
    for index in range(10):
        with new_v2_client() as other:
            sign_up(other, f"limit{index}@example.com")
    authenticate(v2_client, clerk_fake.CLERK.add("eleventh@example.com"))
    response = onboard(v2_client)
    assert (response.status_code, detail(response)) == (429, "too_many_attempts")
    assert int(response.headers["retry-after"]) > 0


def test_the_last_activity_is_recorded_at_most_every_five_minutes(v2_client, v2_env):
    sign_up(v2_client, "active@example.com")
    with db(v2_env) as session:
        session.execute(update(User).values(last_active_at=utcnow() - timedelta(minutes=4)))
        session.commit()
    v2_client.get("/api/v2/me/account")
    with db(v2_env) as session:
        assert utcnow() - session.scalar(select(User.last_active_at)) > timedelta(minutes=3)
        session.execute(update(User).values(last_active_at=utcnow() - timedelta(days=40)))
        session.commit()
    v2_client.get("/api/v2/me/account")
    with db(v2_env) as session:
        assert utcnow() - session.scalar(select(User.last_active_at)) < timedelta(minutes=1)


# --- Second factor of recruiters ------------------------------------------------


def test_recruiters_need_an_authenticator_verified_in_the_session(v2_client, v2_env):
    sign_up(v2_client, "recruiter@example.com", "recruiter", second_factor=False)
    subject = clerk_fake.CLERK.by_email("recruiter@example.com")
    account = v2_client.get("/api/v2/me/account")
    assert account.status_code == 200 and account.json()["mfa"] == {"required": True, "verified": False}
    refused = v2_client.get("/api/v2/orgs")
    assert (refused.status_code, detail(refused)) == (403, "mfa_required")
    # Clerk's fva also counts the e-mail code asked on a new device: not an authenticator.
    assert login(v2_client, "recruiter@example.com").json()["mfa"] == {"required": True, "verified": False}
    assert detail(v2_client.get("/api/v2/orgs")) == "mfa_required"
    clerk_fake.CLERK.users[subject].totp = True  # Enrolled in Clerk's security settings.
    assert login(v2_client, "recruiter@example.com").json()["mfa"] == {"required": True, "verified": True}
    assert v2_client.get("/api/v2/orgs").status_code == 200
    # An enrolled authenticator alone is not enough: the session must have verified it.
    assert login(v2_client, "recruiter@example.com", second_factor=False).json()["mfa"] == {"required": True, "verified": False}


def test_removing_the_authenticator_is_taken_into_account(v2_client, v2_env):
    sign_up(v2_client, "removed@example.com", "recruiter")
    subject = clerk_fake.CLERK.by_email("removed@example.com")
    assert v2_client.get("/api/v2/orgs").status_code == 200
    clerk_fake.CLERK.users[subject].totp = False
    assert v2_client.get("/api/v2/orgs").status_code == 200  # Kept 5 minutes at most...
    headers = v2_client.headers.pop("Authorization")
    body, signed = clerk_fake.signed_webhook(clerk_fake.user_event("user.updated", subject, "removed@example.com"))
    assert v2_client.post("/api/v2/webhooks/clerk", content=body, headers=signed).status_code == 204
    v2_client.headers["Authorization"] = headers
    assert detail(v2_client.get("/api/v2/orgs")) == "mfa_required"  # ...or until Clerk says the user changed.


def test_recruiters_wait_when_clerk_cannot_say_whether_an_authenticator_is_enrolled(v2_client, v2_env):
    from app.storage import identity

    sign_up(v2_client, "outage@example.com", "recruiter")
    identity.forget_totp()
    clerk_fake.CLERK.unavailable = True
    response = v2_client.get("/api/v2/orgs")
    assert (response.status_code, detail(response)) == (503, "identity_unavailable")


def test_the_second_factor_rule_can_be_switched_off(v2_client, v2_env, monkeypatch):
    """REQUIRE_RECRUITER_MFA=false: for a production instance without Clerk's paid MFA (documented limit)."""
    from app.core.config import get_settings

    monkeypatch.setenv("REQUIRE_RECRUITER_MFA", "false")
    get_settings.cache_clear()
    sign_up(v2_client, "nomfa@example.com", "recruiter", second_factor=False)
    assert v2_client.get("/api/v2/me/account").json()["mfa"] == {"required": False, "verified": False}
    assert v2_client.get("/api/v2/orgs").status_code == 200


def test_candidates_never_need_a_second_factor(v2_client, v2_env):
    sign_up(v2_client, "candidate@example.com", "candidate")
    assert v2_client.get("/api/v2/me/account").json()["mfa"] == {"required": False, "verified": False}
    assert v2_client.get("/api/v2/me/consents").status_code == 200


# --- Account: consents and language (unchanged by Clerk) ---------------------------


def test_consents_are_versioned_and_withdrawable(v2_client, v2_env):
    sign_up(v2_client, "consent@example.com")
    initial = v2_client.get("/api/v2/me/consents").json()
    state = {item["purpose"]: item for item in initial["consents"]}
    assert initial["current_policy_version"] == PRIVACY_POLICY_VERSION
    assert state["processing"]["granted"] and state["processing"]["policy_version"] == PRIVACY_POLICY_VERSION
    assert not state["marketing"]["granted"] and not state["recruiter_visibility"]["granted"]
    granted = unsafe(v2_client, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    assert {item["purpose"]: item["granted"] for item in granted.json()["consents"]}["recruiter_visibility"] is True
    withdrawn = unsafe(v2_client, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": False}).json()
    history = [item for item in withdrawn["history"] if item["purpose"] == "recruiter_visibility"]
    assert len(history) == 1 and history[0]["withdrawn_at"] is not None
    unsafe(v2_client, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    with db(v2_env) as session:
        assert session.scalar(select(func.count()).select_from(Consent).where(Consent.purpose == "recruiter_visibility")) == 2
        actions = session.scalars(select(AuditLog.action).where(AuditLog.action.like("consent.%")).order_by(AuditLog.id)).all()
        assert actions == ["consent.granted", "consent.withdrawn", "consent.granted"]
    assert detail(unsafe(v2_client, "PUT", "/api/v2/me/consents/processing", {"granted": False})) == "consent_required"
    assert detail(unsafe(v2_client, "PUT", "/api/v2/me/consents/model_assistance", {"granted": True})) == "consent_per_request"
    assert unsafe(v2_client, "PUT", "/api/v2/me/consents/unknown", {"granted": True}).status_code == 422


def test_older_policy_consent_is_replaced_on_renewal(v2_client, v2_env):
    sign_up(v2_client, "renew@example.com")
    with db(v2_env) as session:
        session.execute(update(Consent).where(Consent.purpose == "processing").values(policy_version="2020-01-01"))
        session.commit()
    renewed = unsafe(v2_client, "PUT", "/api/v2/me/consents/processing", {"granted": True}).json()
    assert [item["policy_version"] for item in renewed["history"] if item["purpose"] == "processing"] == ["2020-01-01", PRIVACY_POLICY_VERSION]


def test_recruiters_cannot_opt_into_candidate_visibility(v2_client, v2_env):
    sign_up(v2_client, "rec@example.com", "recruiter")
    assert detail(unsafe(v2_client, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})) == "forbidden_role"


def test_locale_preference_is_saved(v2_client, v2_env):
    sign_up(v2_client, "locale@example.com")
    assert unsafe(v2_client, "PATCH", "/api/v2/me", {"locale": "en"}).json()["locale"] == "en"
    assert unsafe(v2_client, "PATCH", "/api/v2/me", {"locale": "de"}).status_code == 422


def test_a_withdrawal_is_never_dated_before_its_grant(v2_client, v2_env):
    """The database clock can run ahead of the API process (Docker on Windows: about half a
    second). A grant dated by the database two seconds ahead can still be withdrawn at once."""
    sign_up(v2_client, "clock@example.com")
    assert unsafe(v2_client, "PUT", "/api/v2/me/consents/marketing", {"granted": True}).status_code == 200
    with db(v2_env) as session:
        session.execute(update(Consent).where(Consent.purpose == "marketing").values(granted_at=func.now() + timedelta(seconds=2)))
        session.commit()
    assert unsafe(v2_client, "PUT", "/api/v2/me/consents/marketing", {"granted": False}).status_code == 200
    with db(v2_env) as session:
        granted, withdrawn = session.execute(select(Consent.granted_at, Consent.withdrawn_at).where(Consent.purpose == "marketing")).one()
    assert withdrawn is not None and withdrawn >= granted


# --- Deletion here and in Clerk ------------------------------------------------


def test_account_deletion_needs_a_recently_verified_first_factor(v2_client, v2_env):
    sign_up(v2_client, "recent@example.com")
    subject = clerk_fake.CLERK.by_email("recent@example.com")
    for first_factor in (11, -1, None):
        authenticate(v2_client, subject, first_factor=first_factor)
        refused = v2_client.delete("/api/v2/me")
        assert (refused.status_code, detail(refused)) == (403, "reverification_required"), first_factor
    assert count(v2_env, User) == 1 and clerk_fake.CLERK.deleted == []
    authenticate(v2_client, subject, first_factor=10)
    assert v2_client.delete("/api/v2/me").status_code == 204


def test_account_deletion_erases_everything_here_and_the_clerk_user(v2_client, v2_env):
    payload = sign_up(v2_client, "erase@example.com", "recruiter")
    subject = clerk_fake.CLERK.by_email("erase@example.com")
    organization = unsafe(v2_client, "POST", "/api/v2/orgs", {"name": "Fictional Hiring Co"}).json()
    assert v2_client.delete("/api/v2/me").status_code == 204
    assert clerk_fake.CLERK.deleted == [subject] and subject not in clerk_fake.CLERK.users
    with db(v2_env) as session:
        for model in (User, Consent, Membership, Organization, ClerkDeletion):
            assert session.scalar(select(func.count()).select_from(model)) == 0, model.__name__
        audit = session.execute(text("SELECT actor_ref, action, target_id, details::text FROM audit_log ORDER BY id")).all()
    assert audit[-1].action == "account.deleted" and audit[-1].target_id is None
    assert ("organization.deleted", organization["id"]) in {(row.action, str(row.target_id)) for row in audit}
    dump = repr(audit)
    assert "erase@example.com" not in dump and payload["id"] not in dump and subject not in dump
    assert audit[-1].actor_ref == pseudonym(TEST_SECRET.encode(), payload["id"])
    # The same (still unexpired) token now finds no account: nothing is recreated by itself.
    assert detail(v2_client.get("/api/v2/me/account")) == "onboarding_required"


def test_a_recruiter_without_a_second_factor_can_still_delete_the_account(v2_client, v2_env):
    sign_up(v2_client, "leaving@example.com", "recruiter", second_factor=False)
    assert v2_client.delete("/api/v2/me").status_code == 204
    assert count(v2_env, User) == 0


def test_when_clerk_is_unreachable_the_deletion_waits_in_the_outbox(v2_client, v2_env):
    sign_up(v2_client, "outbox@example.com")
    subject = clerk_fake.CLERK.by_email("outbox@example.com")
    clerk_fake.CLERK.unavailable = True
    assert v2_client.delete("/api/v2/me").status_code == 204  # Local erasure never waits for Clerk.
    with db(v2_env) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
        row = session.scalar(select(ClerkDeletion))
        assert (row.clerk_user_id, row.attempts, row.last_attempt_at is not None) == (subject, 1, True)
        assert run_once(session)["clerk_deletions"] == 0  # Still unreachable: kept for the next pass.
        clerk_fake.CLERK.unavailable = False
        assert run_once(session)["clerk_deletions"] == 1
        assert session.scalar(select(func.count()).select_from(ClerkDeletion)) == 0
    assert clerk_fake.CLERK.deleted == [subject]


def test_deleting_an_owner_hands_the_organization_to_a_remaining_member(v2_client, v2_env):
    sign_up(v2_client, "owner@example.com", "recruiter")
    organization = unsafe(v2_client, "POST", "/api/v2/orgs", {"name": "Shared Team"}).json()
    with new_v2_client() as colleague:
        sign_up(colleague, "colleague@example.com", "recruiter")
        with db(v2_env) as session:
            colleague_id = session.scalar(select(User.id).where(User.email == "colleague@example.com"))
            session.add(Membership(user_id=colleague_id, organization_id=organization["id"], org_role="member"))
            session.commit()
        assert v2_client.delete("/api/v2/me").status_code == 204
        remaining = colleague.get(f"/api/v2/orgs/{organization['id']}").json()
        assert (remaining["org_role"], remaining["member_count"]) == ("owner", 1)


def test_every_e_mail_sent_is_logged_with_its_template_and_time_only(v2_client, v2_env):
    """One `email.sent` audit entry per message: the template and the time, the recipient
    pseudonymous; never the address, the subject or the body."""
    payload = sign_up(v2_client, "logged@example.com")
    with db(v2_env) as session:
        user = session.get(User, payload["id"])
        mailer.send_mail(session, get_settings(), user, "inactivity_notice", "fr", "https://localhost/login")
        session.commit()
        rows = session.execute(text("SELECT actor_ref, target_type, target_id, details, at FROM audit_log WHERE action = 'email.sent'")).all()
    assert [row.details for row in rows] == [{"template": "inactivity_notice"}]
    assert rows[0].actor_ref == pseudonym(TEST_SECRET.encode(), payload["id"]) and rows[0].target_id is None
    [mail] = mailer.outbox
    dump = repr(rows)
    assert "@example.com" not in dump and mail.subject not in dump and mail.body not in dump


def get_settings():
    from app.core.config import get_settings as settings

    return settings()


# --- Clerk's webhook -----------------------------------------------------------


def post_webhook(client, event: dict, **signing):
    body, headers = clerk_fake.signed_webhook(event, **signing)
    return client.post("/api/v2/webhooks/clerk", content=body, headers=headers)


def test_unsigned_wrongly_signed_or_stale_webhooks_are_refused(v2_client, v2_env):
    sign_up(v2_client, "kept@example.com")
    subject = clerk_fake.CLERK.by_email("kept@example.com")
    event = clerk_fake.user_event("user.deleted", subject)
    v2_client.headers.pop("Authorization")
    unsigned = v2_client.post("/api/v2/webhooks/clerk", json=event)
    wrong = post_webhook(v2_client, event, secret="whsec_" + "QUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUE=")
    stale = post_webhook(v2_client, event, sent=int(utcnow().timestamp()) - 3600)
    for response in (unsigned, wrong, stale):
        assert (response.status_code, detail(response)) == (400, "invalid_webhook")
    body, headers = clerk_fake.signed_webhook(event)
    tampered = v2_client.post("/api/v2/webhooks/clerk", content=body.replace(b"user.deleted", b"user.updated"), headers=headers)
    assert tampered.status_code == 400
    not_json = clerk_fake.signed_webhook({})[1]
    assert v2_client.post("/api/v2/webhooks/clerk", content=b"[1, 2]", headers=not_json).status_code == 400  # Signature of another body.
    assert count(v2_env, User) == 1 and count(v2_env, WebhookEvent) == 0


def test_without_a_signing_secret_the_webhook_is_closed(v2_client, v2_env, monkeypatch):
    from app.core.config import get_settings as settings

    monkeypatch.delenv("CLERK_WEBHOOK_SIGNING_SECRET")
    settings.cache_clear()
    response = post_webhook(v2_client, clerk_fake.user_event("user.deleted", clerk_fake.new_id("user")))
    assert (response.status_code, detail(response)) == (503, "service_not_configured")


def test_a_deleted_clerk_user_is_erased_completely_and_once(v2_client, v2_env):
    from conftest import SYNTHETIC_CVS, make_pdf
    from v2_helpers import upload_cv

    sign_up(v2_client, "gone@example.com")
    assert upload_cv(v2_client, make_pdf(SYNTHETIC_CVS[0]["text"])).status_code == 201
    subject = clerk_fake.CLERK.by_email("gone@example.com")
    v2_client.headers.pop("Authorization")
    event = clerk_fake.user_event("user.deleted", subject)
    assert post_webhook(v2_client, event, delivery="msg_fictional_delete").status_code == 204
    assert post_webhook(v2_client, event, delivery="msg_fictional_delete").status_code == 204  # Svix retries: processed once.
    with db(v2_env) as session:
        for table in ("users", "candidate_profiles", "cv_versions", "cv_data_keys", "consents", "clerk_deletions"):
            assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        assert session.scalars(select(AuditLog.details).where(AuditLog.action == "account.deleted")).all() == [{"role": "candidate", "reason": "identity_deleted"}]
        assert session.scalars(select(WebhookEvent.id)).all() == ["msg_fictional_delete"]
    assert clerk_fake.CLERK.deleted == []  # Already deleted in Clerk: nothing to ask.


def test_an_updated_address_is_taken_only_once_verified_and_free(v2_client, v2_env):
    sign_up(v2_client, "before@example.com")
    subject = clerk_fake.CLERK.by_email("before@example.com")
    with new_v2_client() as other:
        sign_up(other, "taken@example.com")
    v2_client.headers.pop("Authorization")
    for email, verified in (("unverified@example.com", False), ("taken@example.com", True)):
        assert post_webhook(v2_client, clerk_fake.user_event("user.updated", subject, email, verified)).status_code == 204
    with db(v2_env) as session:
        assert session.scalar(select(User.email).where(User.clerk_user_id == subject)) == "before@example.com"
    assert post_webhook(v2_client, clerk_fake.user_event("user.updated", subject, "After@Example.com")).status_code == 204
    with db(v2_env) as session:
        assert session.scalar(select(User.email).where(User.clerk_user_id == subject)) == "after@example.com"
        assert session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "account.email_updated")) == 1


def test_a_new_clerk_user_creates_nothing_here(v2_client, v2_env):
    v2_client.headers.pop("Authorization", None)
    assert post_webhook(v2_client, clerk_fake.user_event("user.created", clerk_fake.new_id("user"), "new@example.com")).status_code == 204
    assert count(v2_env, User) == 0


# --- Daily reconciliation and accounts made before Clerk -----------------------------


def test_reconciliation_erases_the_accounts_deleted_in_clerk(v2_client, v2_env):
    sign_up(v2_client, "stays@example.com")
    with new_v2_client() as other:
        sign_up(other, "leaves@example.com", "recruiter")
    clerk_fake.CLERK.users.pop(clerk_fake.CLERK.by_email("leaves@example.com"))
    with db(v2_env) as session:
        assert reconcile(session) == {"identities_erased": 1}
        assert session.scalars(select(User.email)).all() == ["stays@example.com"]
        assert reconcile(session) == {"identities_erased": 0}
    clerk_fake.CLERK.unavailable = True
    with db(v2_env) as session:
        assert reconcile(session) == {"identities_erased": 0, "identity_unavailable": 1}
    assert clerk_fake.CLERK.deleted == []


def test_reconciliation_refuses_a_mass_erasure(v2_client, v2_env):
    """A secret key of another Clerk instance would say that nobody exists: refuse, and say so."""
    for index in range(7):
        with new_v2_client() as client:
            sign_up(client, f"member{index}@example.com")
    clerk_fake.CLERK.users.clear()
    with db(v2_env) as session:
        assert reconcile(session) == {"identities_erased": 0, "refused": 1}
        assert session.scalar(select(func.count()).select_from(User)) == 7
        assert session.scalar(select(AuditLog.details).where(AuditLog.action == "identity.reconciliation_refused")) == {"linked": 7, "missing": 7}


def test_accounts_made_before_clerk_are_purged_only_on_request(v2_client, v2_env, capsys):
    from app import ops

    sign_up(v2_client, "linked@example.com")
    with db(v2_env) as session:
        session.execute(text("INSERT INTO users (id, email, role) VALUES (gen_random_uuid(), 'before-clerk@example.com', 'candidate')"))
        session.commit()
    assert ops.main(["purge_unlinked_accounts"]) == 0
    assert "1 account(s) without a Clerk identity. Nothing erased" in capsys.readouterr().out
    assert count(v2_env, User) == 2
    assert ops.main(["purge_unlinked_accounts", "--apply"]) == 0
    output = capsys.readouterr().out
    assert "Erased 1 account(s)" in output and "@example.com" not in output
    with db(v2_env) as session:
        assert session.scalars(select(User.email)).all() == ["linked@example.com"]
        assert session.scalars(select(AuditLog.details).where(AuditLog.action == "account.deleted")).all() == [{"role": "candidate", "reason": "unlinked_before_clerk"}]
    assert clerk_fake.CLERK.deleted == []
