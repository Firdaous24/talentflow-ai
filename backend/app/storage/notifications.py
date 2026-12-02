"""In-app notifications (phase 10). Rules:

- nothing is created without the recipient's explicit `notifications` consent, checked
  here, in the creating transaction: `notify` is the only writer. Withdrawing the
  consent stops new notifications at once; existing ones stay until read or deleted;
- in-app only: no e-mail, no SMS, nothing leaves the platform;
- a notification holds references, never content; what it shows is read at display time,
  and a recruiter sees an application notification only while the match is visible
  (storage.matching.visible_matches: the candidate's consent rule, never copied);
- notifications are deleted 90 days after creation (retention pass of the worker).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import rls
from app.db.models import CandidateProfile as ProfileRow
from app.db.models import Consent, JobOffer, Match, Membership, Notification, OfferCoverage, Organization, utcnow, uuid7
from app.storage import matching

RETENTION = timedelta(days=90)
LIST_LIMIT = 100


def opted_in_since(db: Session, user_id: uuid.UUID | None) -> datetime | None:
    """When the user's active `notifications` consent was granted; None when there is none."""
    if user_id is None:
        return None
    return db.scalar(select(Consent.granted_at).where(Consent.user_id == user_id, Consent.purpose == "notifications", Consent.withdrawn_at.is_(None)))


def notify(db: Session, user_id: uuid.UUID | None, kind: str, dedupe_key: str, job_offer_id: uuid.UUID | None = None, match_id: uuid.UUID | None = None) -> bool:
    """Create one notification if, and only if, the recipient opted in. Idempotent per dedupe key."""
    if opted_in_since(db, user_id) is None:
        return False
    statement = insert(Notification).values(id=uuid7(), user_id=user_id, kind=kind, dedupe_key=dedupe_key, job_offer_id=job_offer_id, match_id=match_id)
    with rls.system_scope(db):  # Written for another account: the recipient's row (phase 11).
        return db.execute(statement.on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])).rowcount == 1


def notify_members(db: Session, organization_id: uuid.UUID, kind: str, dedupe_key: str, job_offer_id: uuid.UUID, match_id: uuid.UUID) -> int:
    with rls.system_scope(db):  # The members of the offer's organization, read for a candidate's action.
        members = db.scalars(select(Membership.user_id).where(Membership.organization_id == organization_id)).all()
    return sum(notify(db, user_id, kind, dedupe_key, job_offer_id, match_id) for user_id in members)


@dataclass(frozen=True)
class View:
    """What one notification shows, read now: titles, organization, alias and counts."""

    row: Notification
    job_title: str | None = None
    organization: str | None = None
    alias: int | None = None
    counts: OfferCoverage | None = None
    still_public: bool = False


def _view(db: Session, row: Notification) -> View | None:
    job = db.get(JobOffer, row.job_offer_id) if row.job_offer_id else None
    organization = db.get(Organization, job.organization_id) if job and job.organization_id else None
    if job is None or organization is None:
        return None
    public = job.status == "open" and job.visibility == "public"
    if row.kind == "offer_published":
        profile = db.scalar(select(ProfileRow).where(ProfileRow.user_id == row.user_id))
        coverage = db.scalar(select(OfferCoverage).where(OfferCoverage.job_offer_id == job.id, OfferCoverage.candidate_profile_id == profile.id, OfferCoverage.status == "current")) if profile else None
        return View(row, job.title, organization.name, counts=coverage if public else None, still_public=public)
    if row.kind == "profile_added":
        return View(row, job.title, organization.name, still_public=public)
    # application_received: only while the recipient is a member and the match is visible.
    member = db.scalar(select(Membership.user_id).where(Membership.user_id == row.user_id, Membership.organization_id == organization.id))
    match = db.scalar(matching.visible_matches(organization.id).where(Match.id == row.match_id)) if member and row.match_id else None
    if match is None:
        return None
    return View(row, job.title, organization.name, alias=match.alias_number, still_public=public)


def views(db: Session, user_id: uuid.UUID) -> list[View]:
    rows = db.scalars(select(Notification).where(Notification.user_id == user_id).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(LIST_LIMIT)).all()
    return [view for row in rows if (view := _view(db, row)) is not None]


def own(db: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification | None:
    return db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == user_id))


def mark_all_read(db: Session, user_id: uuid.UUID) -> None:
    db.execute(update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None)).values(read_at=utcnow()))


def delete_all(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(Notification).where(Notification.user_id == user_id))


def expire(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    return db.execute(delete(Notification).where(Notification.created_at <= now - RETENTION).execution_options(synchronize_session=False)).rowcount
