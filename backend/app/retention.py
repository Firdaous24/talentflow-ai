"""Scheduled retention of accounts and closed offers (design §5.4, phase 11), run by the
worker's retention pass with the other purges.

- Inactive candidate accounts: after 11 months without activity (a sign-in or any use of
  the session), one `inactivity_notice` e-mail; after 12 months, and at least 30 days after
  that notice, the complete deletion of §5.3. Only a notice sent after the last activity
  counts, so signing in cancels it; an account is never deleted without its notice.
- Closed offers: deleted 6 months after their closure, with their criteria, matches,
  pipeline history, reports, workflows, coverages and notifications (database cascades).

Recruiter accounts are not deleted for inactivity (the design sets no duration for them;
listed in docs/LEGAL_REVIEW.md). Only counts and pseudonymous audit entries are recorded.
"""

import calendar
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.api.v2.auth import send_mail
from app.core.config import Settings
from app.db.models import JobOffer, User
from app.storage import accounts
from app.storage.audit import audit

NOTICE_AFTER_MONTHS = 11
DELETE_AFTER_MONTHS = 12
NOTICE_PERIOD = timedelta(days=30)
CLOSED_OFFER_MONTHS = 6
BATCH = 100


def months_before(moment: datetime, months: int) -> datetime:
    """The same day and time `months` calendar months earlier (clamped to the month's last day)."""
    year, month = divmod(moment.year * 12 + moment.month - 1 - months, 12)
    return moment.replace(year=year, month=month + 1, day=min(moment.day, calendar.monthrange(year, month + 1)[1]))


def last_activity():
    return func.coalesce(User.last_active_at, User.created_at)


def notify_inactive(db: Session, settings: Settings, now: datetime) -> int:
    """Send the 30-day notice to candidates inactive for 11 months who have not received it since."""
    due = db.scalars(select(User).where(
        User.role == "candidate",
        last_activity() <= months_before(now, NOTICE_AFTER_MONTHS),
        or_(User.inactivity_notice_at.is_(None), User.inactivity_notice_at < last_activity()),
    ).order_by(User.created_at).limit(BATCH)).all()
    sent = 0
    for user in due:
        try:
            send_mail(db, settings, user, "inactivity_notice", user.locale, f"{settings.app_base_url}/login")
        except HTTPException:  # Mail server unavailable: the next pass tries again, the deadline waits.
            db.rollback()
            continue
        user.inactivity_notice_at = now
        db.commit()
        sent += 1
    return sent


def delete_inactive(db: Session, settings: Settings, now: datetime) -> int:
    """Delete candidates inactive for 12 months whose notice was sent at least 30 days ago."""
    due = db.scalars(select(User).where(
        User.role == "candidate",
        last_activity() <= months_before(now, DELETE_AFTER_MONTHS),
        User.inactivity_notice_at.is_not(None),
        User.inactivity_notice_at >= last_activity(),
        User.inactivity_notice_at <= now - NOTICE_PERIOD,
    ).order_by(User.created_at).limit(BATCH)).all()
    originals: list[str] = []
    for user in due:
        originals += accounts.erase(db, settings, user, reason="inactivity")
    db.commit()
    accounts.remove_files(originals)
    return len(due)


def delete_closed_offers(db: Session, settings: Settings, now: datetime) -> int:
    """Delete organizations' offers closed for 6 months (everything attached cascades)."""
    due = db.scalars(select(JobOffer.id).where(
        JobOffer.organization_id.is_not(None), JobOffer.status == "closed", JobOffer.closed_at <= months_before(now, CLOSED_OFFER_MONTHS),
    ).order_by(JobOffer.closed_at).limit(BATCH)).all()
    for job_id in due:
        audit(db, settings, "job.deleted", None, "job_offer", job_id, reason="retention")
    if due:
        db.execute(delete(JobOffer).where(JobOffer.id.in_(due)).execution_options(synchronize_session=False))
    db.commit()
    return len(due)


def run(db: Session, settings: Settings, now: datetime) -> dict[str, int]:
    return {
        "inactivity_notices": notify_inactive(db, settings, now),
        "inactive_accounts": delete_inactive(db, settings, now),
        "closed_offers": delete_closed_offers(db, settings, now),
    }
