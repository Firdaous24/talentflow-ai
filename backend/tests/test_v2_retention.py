"""Automated retention (design §5.4, phase 11), with a simulated clock: inactive candidate
accounts (notice at 11 months, deletion at 12 months and at least 30 days after the notice)
and offers closed for 6 months. Every pass that purged something is audited with counts only."""

from datetime import UTC, datetime, timedelta

import clerk_fake
import pytest
from conftest import new_v2_client
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session
from v2_helpers import login, publish, recruiter_job, registered_candidate, sign_up, unsafe

from app.auth import mailer
from app.db.models import CVDataKey, CVVersion, JobOffer, Match, User, utcnow
from app.retention import months_before
from app.worker import run_once


def db(url: str) -> Session:
    return Session(create_engine(url))


def last_active(session: Session, email: str, moment: datetime) -> None:
    session.execute(update(User).where(User.email == email).values(last_active_at=moment))
    session.commit()


def audit_rows(session: Session, action: str) -> list:
    return [row.details for row in session.execute(text("SELECT details FROM audit_log WHERE action = :action ORDER BY id"), {"action": action})]


@pytest.mark.parametrize(("moment", "months", "expected"), [
    (datetime(2026, 3, 31, 12, tzinfo=UTC), 1, datetime(2026, 2, 28, 12, tzinfo=UTC)),
    (datetime(2026, 1, 15, 8, tzinfo=UTC), 11, datetime(2025, 2, 15, 8, tzinfo=UTC)),
    (datetime(2028, 2, 29, 0, tzinfo=UTC), 12, datetime(2027, 2, 28, 0, tzinfo=UTC)),
    (datetime(2026, 12, 2, 9, tzinfo=UTC), 6, datetime(2026, 6, 2, 9, tzinfo=UTC)),
])
def test_months_are_calendar_months(moment, months, expected):
    assert months_before(moment, months) == expected


def test_the_notice_is_sent_after_11_months_of_inactivity_and_only_once(v2_client, v2_env):
    registered_candidate(v2_client, 1, ["Python"], visible=False)
    assert unsafe(v2_client, "PATCH", "/api/v2/me", {"locale": "ar"}).status_code == 200
    now = utcnow()
    with db(v2_env) as session:
        last_active(session, "registered1@example.com", months_before(now, 11) + timedelta(hours=1))
        mailer.outbox.clear()
        assert run_once(session, now=now)["inactivity_notices"] == 0  # Not yet 11 months.
        last_active(session, "registered1@example.com", months_before(now, 11) - timedelta(hours=1))
        assert run_once(session, now=now)["inactivity_notices"] == 1
        assert run_once(session, now=now + timedelta(days=1))["inactivity_notices"] == 0  # Sent once.
        assert session.scalar(select(User.inactivity_notice_at).where(User.email == "registered1@example.com")) == now
        assert audit_rows(session, "email.sent")[-1] == {"template": "inactivity_notice"}
    [mail] = mailer.outbox
    assert (mail.to, mail.locale, mail.subject) == ("registered1@example.com", "ar", "سيُحذف حسابك على TalentFlow AI بعد 30 يومًا")
    assert "https://localhost/login" in mail.body


def test_an_account_is_deleted_only_30_days_after_its_notice(v2_client, v2_env):
    """Even when the worker was stopped for months: first the notice, then 30 days, then the deletion."""
    registered_candidate(v2_client, 1, ["Python", "Docker"])
    subject = clerk_fake.CLERK.by_email("registered1@example.com")
    now = utcnow()
    with db(v2_env) as session:
        last_active(session, "registered1@example.com", months_before(now, 14))
        counts = run_once(session, now=now)
        assert (counts["inactivity_notices"], counts["inactive_accounts"]) == (1, 0)
        assert run_once(session, now=now + timedelta(days=29))["inactive_accounts"] == 0
        assert session.scalar(select(func.count()).select_from(CVVersion)) == 1
        assert run_once(session, now=now + timedelta(days=30, minutes=1))["inactive_accounts"] == 1
        assert session.scalar(select(User).where(User.email == "registered1@example.com")) is None
        assert clerk_fake.CLERK.deleted == [subject]  # And the Clerk user (ADR 0001), from the outbox.
        # Complete deletion (§5.3): CV versions and their data keys go with the account.
        assert session.scalar(select(func.count()).select_from(CVVersion)) == 0
        assert session.scalar(select(func.count()).select_from(CVDataKey)) == 0
        assert audit_rows(session, "account.deleted") == [{"role": "candidate", "reason": "inactivity"}]
        purged = audit_rows(session, "retention.purged")
        assert {"inactivity_notices": 1} in [{key: row[key] for key in row if key == "inactivity_notices"} for row in purged]
        assert any(row.get("inactive_accounts") == 1 for row in purged)
        assert "registered1@example.com" not in repr(purged)


def test_signing_in_after_the_notice_cancels_the_deletion(v2_client, v2_env):
    registered_candidate(v2_client, 1, ["Python"])
    now = utcnow()
    with db(v2_env) as session:
        last_active(session, "registered1@example.com", months_before(now, 13))
        assert run_once(session, now=now)["inactivity_notices"] == 1
    with new_v2_client() as returning:
        assert login(returning, "registered1@example.com").status_code == 200
    with db(v2_env) as session:
        assert run_once(session, now=now + timedelta(days=31))["inactive_accounts"] == 0
        assert session.scalar(select(func.count()).select_from(User)) == 1
        # A new period starts from the last activity: a new notice only after 11 more months.
        assert run_once(session, now=now + timedelta(days=200))["inactivity_notices"] == 0
        assert run_once(session, now=now + timedelta(days=340))["inactivity_notices"] == 1


def test_recruiter_accounts_are_not_deleted_for_inactivity(v2_client, v2_env):
    sign_up(v2_client, "recruiter@example.com", "recruiter")
    now = utcnow()
    with db(v2_env) as session:
        last_active(session, "recruiter@example.com", months_before(now, 24))
        counts = run_once(session, now=now)
        assert (counts["inactivity_notices"], counts["inactive_accounts"]) == (0, 0)
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_no_notice_no_deadline_when_the_mail_server_is_down(v2_client, v2_env, monkeypatch):
    registered_candidate(v2_client, 1, ["Python"])
    now = utcnow()

    def unavailable(*args, **kwargs):
        raise OSError("mail server down")

    monkeypatch.setattr(mailer, "send", unavailable)
    with db(v2_env) as session:
        last_active(session, "registered1@example.com", months_before(now, 13))
        assert run_once(session, now=now)["inactivity_notices"] == 0
        assert run_once(session, now=now + timedelta(days=40))["inactive_accounts"] == 0
        assert session.scalar(select(User.inactivity_notice_at)) is None
        assert audit_rows(session, "email.sent")[-1:] != [{"template": "inactivity_notice"}]


def test_offers_closed_for_6_months_are_deleted_with_everything_attached(v2_client, v2_env):
    org, closed = recruiter_job(v2_client, "recruiter@example.com", "Retention Org")
    publish(v2_client, org, closed)
    with new_v2_client() as other:
        _, kept = recruiter_job(other, "other@example.com", "Other Org")
    with new_v2_client() as candidate:
        registered_candidate(candidate, 1, ["Python", "Docker"])
        assert unsafe(candidate, "POST", "/api/v2/me/applications", {"job_id": closed}).status_code == 201
    assert unsafe(v2_client, "PATCH", f"/api/v2/orgs/{org}/jobs/{closed}", {"status": "closed", "visibility": "private"}).status_code == 200
    now = utcnow()
    with db(v2_env) as session:
        assert session.scalar(select(func.count()).select_from(Match).where(Match.job_offer_id == closed)) == 1
        session.execute(update(JobOffer).where(JobOffer.id == closed).values(closed_at=months_before(now, 6) + timedelta(hours=1)))
        session.commit()
        assert run_once(session, now=now)["closed_offers"] == 0
        session.execute(update(JobOffer).where(JobOffer.id == closed).values(closed_at=months_before(now, 6) - timedelta(hours=1)))
        session.commit()
        assert run_once(session, now=now)["closed_offers"] == 1
        assert session.get(JobOffer, closed) is None and session.get(JobOffer, kept) is not None
        assert session.scalar(select(func.count()).select_from(Match).where(Match.job_offer_id == closed)) == 0
        assert audit_rows(session, "job.deleted")[-1] == {"reason": "retention"}
        # The candidate's account and CV are untouched.
        assert session.scalar(select(func.count()).select_from(CVVersion)) == 1
