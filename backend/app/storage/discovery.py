"""Recommendations and discovery (phase 10): the documentary coverage of open, public
offers by registered candidates' latest confirmed CV versions.

One computation, two readers, the same rows:
- a candidate's recommendations: every open, public offer with their own counts and
  evidence, ordered by what each offer leaves uncovered (app.services.ranking.GapKey:
  required not covered, then preferred not covered, then to interpret, all ascending;
  ties grouped), so that long offers are not favoured. Never a percentage or a "match";
- an organization's discovery for one of its open, public offers: the same rows,
  in the ranking order of that offer (CoverageKey, the same totals for everyone),
  anonymous, only while the candidate's `recruiter_visibility` consent is active
  (storage.matching.visible_profile, evaluated on every query, never copied). A candidate
  can therefore see every offer for which an organization may discover them, with exactly
  the counts that organization sees.

Nothing here acts on an order: no threshold, no "top N", no automatic message. Adding a
discovered profile to a pipeline is a person's explicit request, one profile at a time.
The worker keeps the rows in step (`sync`) and computes them (`compute_pending`).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import and_, delete, exists, func, or_, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import CandidateProfile as ProfileRow
from app.db.models import CVVersion, DiscoveryOptOut, JobOffer, Match, OfferCoverage, Organization, utcnow
from app.models.job import JobComparisonResponse
from app.services import coverage, ranking
from app.services.jobs import DeterministicJobAnalyzer, JobWorkflowError, compare_job
from app.storage import cv as store
from app.storage import matching, notifications
from app.storage.crypto import DecryptionFailed, open_sealed, seal

COMPUTE_LIMIT = 200


def is_public(job: JobOffer) -> bool:
    return job.organization_id is not None and job.status == "open" and job.visibility == "public" and job.criteria_confirmed_at is not None


def set_publication(job: JobOffer, status: str, visibility: str) -> None:
    """Change an offer's status and visibility, keeping `published_at` true to them."""
    was_public = job.status == "open" and job.visibility == "public"
    job.status, job.visibility = status, visibility
    now_public = status == "open" and visibility == "public"
    if now_public and not was_public:
        job.published_at = utcnow()
    elif not now_public:
        job.published_at = None


def public_offers():
    """Open, public offers of organizations whose criteria are confirmed."""
    return select(JobOffer).where(JobOffer.organization_id.is_not(None), JobOffer.status == "open", JobOffer.visibility == "public", JobOffer.criteria_confirmed_at.is_not(None))


def current_versions():
    """The latest confirmed CV version of every registered candidate (imported profiles never)."""
    ranked = (
        select(CVVersion.candidate_profile_id.label("profile_id"), CVVersion.id.label("version_id"), func.row_number().over(partition_by=CVVersion.candidate_profile_id, order_by=CVVersion.number.desc()).label("position"))
        .join(ProfileRow, CVVersion.candidate_profile_id == ProfileRow.id)
        .where(ProfileRow.origin == "self", CVVersion.confirmed_at.is_not(None))
        .subquery()
    )
    return select(ranked.c.profile_id, ranked.c.version_id).where(ranked.c.position == 1).subquery()


def current_version(db: Session, profile_id: uuid.UUID | None) -> CVVersion | None:
    if profile_id is None:
        return None
    return db.scalar(select(CVVersion).where(CVVersion.candidate_profile_id == profile_id, CVVersion.confirmed_at.is_not(None)).order_by(CVVersion.number.desc()).limit(1))


# --- Worker: keep the rows in step, then compute them -------------------------


def _reset() -> dict:
    return {"status": "pending", "comparison_enc": None, "required_documented": None, "required_total": None, "preferred_documented": None, "preferred_total": None, "needs_review_count": None, "computed_at": None}


def sync(db: Session) -> int:
    """One row per (open public offer, registered candidate with a confirmed CV); rows that
    no longer have a reason to exist are deleted. Returns the number of changed rows."""
    offers = public_offers().with_only_columns(JobOffer.id, JobOffer.criteria_confirmed_at).subquery()
    versions = current_versions()
    removed = db.execute(
        delete(OfferCoverage).where(or_(OfferCoverage.job_offer_id.not_in(select(offers.c.id)), OfferCoverage.candidate_profile_id.not_in(select(versions.c.profile_id))))
        .execution_options(synchronize_session=False)
    ).rowcount
    stale = db.execute(
        update(OfferCoverage)
        .where(
            OfferCoverage.job_offer_id == offers.c.id, OfferCoverage.candidate_profile_id == versions.c.profile_id,
            or_(OfferCoverage.cv_version_id != versions.c.version_id, OfferCoverage.criteria_confirmed_at != offers.c.criteria_confirmed_at),
        )
        .values(cv_version_id=versions.c.version_id, criteria_confirmed_at=offers.c.criteria_confirmed_at, **_reset())
        .execution_options(synchronize_session=False)
    ).rowcount
    missing = (
        select(func.gen_random_uuid(), offers.c.id, versions.c.profile_id, versions.c.version_id, offers.c.criteria_confirmed_at)
        .select_from(offers.join(versions, true()))
        .where(~exists().where(OfferCoverage.job_offer_id == offers.c.id, OfferCoverage.candidate_profile_id == versions.c.profile_id))
    )
    # Counted through RETURNING: the driver's rowcount of an INSERT … SELECT is not reliable.
    added = len(db.execute(
        insert(OfferCoverage).from_select(["id", "job_offer_id", "candidate_profile_id", "cv_version_id", "criteria_confirmed_at"], missing)
        .on_conflict_do_nothing().returning(OfferCoverage.id)
    ).all())
    db.commit()
    return max(removed, 0) + max(stale, 0) + added


def _context(row: OfferCoverage) -> str:
    return f"offer_coverage|{row.id}|comparison"


def compute(db: Session, master: bytes, row: OfferCoverage) -> bool:
    job, version = db.get(JobOffer, row.job_offer_id), db.get(CVVersion, row.cv_version_id)
    request = matching.comparison_request(master, job, version)
    if request is None:
        return False
    try:
        result = compare_job(request, DeterministicJobAnalyzer())
    except JobWorkflowError:
        return False
    counts = coverage.coverage_counts(result.comparisons)
    row.comparison_enc = seal(store.data_key(master, version), result.model_dump_json().encode("utf-8"), _context(row))
    row.required_documented, row.required_total = counts.required_documented, counts.required_total
    row.preferred_documented, row.preferred_total = counts.preferred_documented, counts.preferred_total
    row.needs_review_count = counts.needs_review
    row.status, row.computed_at = "current", utcnow()
    if not row.announced:
        row.announced = True
        announce(db, row, job)
    return True


def announce(db: Session, row: OfferCoverage, job: JobOffer) -> bool:
    """A newly published offer, once, to a candidate who opted in before its publication."""
    profile = db.get(ProfileRow, row.candidate_profile_id)
    since = notifications.opted_in_since(db, profile.user_id if profile else None)
    if since is None or job.published_at is None or job.published_at < since:
        return False
    return notifications.notify(db, profile.user_id, "offer_published", f"offer_published:{job.id}", job_offer_id=job.id)


def compute_pending(db: Session, master: bytes, limit: int = COMPUTE_LIMIT) -> int:
    rows = db.scalars(select(OfferCoverage).where(OfferCoverage.status == "pending").order_by(OfferCoverage.created_at, OfferCoverage.id).limit(limit).with_for_update(skip_locked=True)).all()
    done = 0
    for row in rows:
        try:
            done += compute(db, master, row)
        except DecryptionFailed:
            continue
    db.commit()
    return done


def read_comparison(db: Session, master: bytes, row: OfferCoverage) -> JobComparisonResponse:
    version = db.get(CVVersion, row.cv_version_id)
    return JobComparisonResponse.model_validate_json(open_sealed(store.data_key(master, version), row.comparison_enc, _context(row)))


def key_of(row: OfferCoverage) -> ranking.CoverageKey:
    """Discovery: one offer, the same totals for everyone, so the ranking's own key."""
    return ranking.CoverageKey(row.required_documented, row.preferred_documented, row.needs_review_count)


def gap_key_of(row: OfferCoverage) -> ranking.GapKey:
    """Recommendations: across offers, what each offer leaves uncovered (never a proportion)."""
    return ranking.GapKey(row.required_total - row.required_documented, row.preferred_total - row.preferred_documented, row.needs_review_count)


# --- Candidate: recommendations -------------------------------------------------


@dataclass(frozen=True)
class Recommendation:
    job: JobOffer
    organization: str
    row: OfferCoverage | None  # None or not up to date: still being computed.


def up_to_date(row: OfferCoverage | None, job: JobOffer, version: CVVersion) -> bool:
    return row is not None and row.status == "current" and row.cv_version_id == version.id and row.criteria_confirmed_at == job.criteria_confirmed_at


def order(items: list[Recommendation]) -> list[ranking.Group[Recommendation]]:
    """Fewest uncovered required criteria first, then fewest uncovered preferred ones, then
    the fewest to interpret; ties grouped in publication order. Documenting more criteria
    of a longer offer never helps it: only what is left uncovered counts. No proportion."""
    return ranking.rank([
        ranking.Ranked(key=gap_key_of(item.row), arrived_at=item.job.published_at or item.job.created_at, tie_breaker=str(item.job.id), item=item) for item in items
    ])


def recommendations(db: Session, profile_id: uuid.UUID, version: CVVersion) -> tuple[list[ranking.Group[Recommendation]], int]:
    """Every open, public offer: computed ones grouped by what they leave uncovered (ties
    in publication order, not meaningful), plus the number still being computed."""
    rows = db.execute(
        public_offers().add_columns(Organization.name, OfferCoverage)
        .join(Organization, JobOffer.organization_id == Organization.id)
        .outerjoin(OfferCoverage, and_(OfferCoverage.job_offer_id == JobOffer.id, OfferCoverage.candidate_profile_id == profile_id))
    ).all()
    ready = [Recommendation(job, name, row) for job, name, row in rows if up_to_date(row, job, version)]
    return order(ready), len(rows) - len(ready)


# --- Organization: discovery ---------------------------------------------------


def discoverable(organization_id: uuid.UUID):
    """Rows an organization may see right now: its open, public offers; registered
    candidates whose visibility consent is active (the single rule of storage.matching);
    not already in that offer's pipeline; not opted out of that offer."""
    return (
        select(OfferCoverage)
        .join(JobOffer, OfferCoverage.job_offer_id == JobOffer.id)
        .join(ProfileRow, OfferCoverage.candidate_profile_id == ProfileRow.id)
        .join(CVVersion, OfferCoverage.cv_version_id == CVVersion.id)
        .where(
            JobOffer.organization_id == organization_id, JobOffer.status == "open", JobOffer.visibility == "public",
            ProfileRow.origin == "self", matching.visible_profile(), CVVersion.confirmed_at.is_not(None),
            ~exists().where(Match.job_offer_id == OfferCoverage.job_offer_id, Match.candidate_profile_id == OfferCoverage.candidate_profile_id),
            ~exists().where(DiscoveryOptOut.job_offer_id == OfferCoverage.job_offer_id, DiscoveryOptOut.candidate_profile_id == OfferCoverage.candidate_profile_id),
        )
    )


def fresh():
    """A computed row whose criteria are the offer's current ones."""
    return and_(OfferCoverage.status == "current", OfferCoverage.criteria_confirmed_at == JobOffer.criteria_confirmed_at)


def assign_aliases(db: Session, job: JobOffer) -> None:
    """Give an anonymous label (D-n) to each computed profile the first time it can be
    shown, so numbers never reveal candidates the organization may not see."""
    locked = db.scalar(select(JobOffer).where(JobOffer.id == job.id).with_for_update())
    if locked is None:
        return
    unlabelled = db.scalars(discoverable(job.organization_id).where(OfferCoverage.job_offer_id == job.id, fresh(), OfferCoverage.alias_number.is_(None)).order_by(OfferCoverage.created_at, OfferCoverage.id)).all()
    if unlabelled:
        last = db.scalar(select(func.max(OfferCoverage.alias_number)).where(OfferCoverage.job_offer_id == job.id)) or 0
        for number, row in enumerate(unlabelled, start=last + 1):
            row.alias_number = number
    db.commit()


def discovery(db: Session, job: JobOffer) -> tuple[list[ranking.Group[OfferCoverage]], int]:
    assign_aliases(db, job)
    rows = db.scalars(discoverable(job.organization_id).where(OfferCoverage.job_offer_id == job.id)).all()
    shown = [row for row in rows if row.status == "current" and row.criteria_confirmed_at == job.criteria_confirmed_at and row.alias_number is not None]
    groups = ranking.rank([ranking.Ranked(key=key_of(row), arrived_at=row.created_at, tie_breaker=str(row.id), item=row) for row in shown])
    return groups, len(rows) - len(shown)


def org_row(db: Session, organization_id: uuid.UUID, coverage_id: uuid.UUID) -> OfferCoverage | None:
    return db.scalar(discoverable(organization_id).where(OfferCoverage.id == coverage_id, fresh(), OfferCoverage.alias_number.is_not(None)))


def add_to_pipeline(db: Session, row: OfferCoverage) -> Match:
    """A person's explicit request: the profile enters the offer's first stage, anonymous."""
    job, profile, version = db.get(JobOffer, row.job_offer_id), db.get(ProfileRow, row.candidate_profile_id), db.get(CVVersion, row.cv_version_id)
    match = matching.add_match(db, job, profile, version, "discovery")
    notifications.notify(db, profile.user_id, "profile_added", f"profile_added:{match.id}", job_offer_id=job.id, match_id=match.id)
    return match


def opt_out(db: Session, profile_id: uuid.UUID, job_id: uuid.UUID) -> None:
    db.execute(insert(DiscoveryOptOut).values(candidate_profile_id=profile_id, job_offer_id=job_id, created_at=utcnow()).on_conflict_do_nothing())


def opt_back_in(db: Session, profile_id: uuid.UUID, job_id: uuid.UUID) -> None:
    db.execute(delete(DiscoveryOptOut).where(DiscoveryOptOut.candidate_profile_id == profile_id, DiscoveryOptOut.job_offer_id == job_id))
