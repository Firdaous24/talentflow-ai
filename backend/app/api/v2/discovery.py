"""Recommendations for candidates and discovery for recruiters (phase 10).

- A recommendation is an open, public offer with the documentary coverage of the
  candidate's latest confirmed CV, ordered by what it leaves uncovered (required, then
  preferred, then to interpret, ascending) and shown with its counts and its evidence,
  criterion by criterion. Never a percentage or a "match".
- Discovery shows an organization, for one of its open, public offers, the registered
  candidates whose `recruiter_visibility` consent is active, anonymous, in the same order.
  Withdrawing the consent removes them at once: the rule of storage.matching runs on
  every query.
- Adding a discovered profile to a pipeline is an explicit request, one profile at a time,
  audited without identity. The candidate is told in the application only if they opted
  in to notifications. Nothing is ever triggered by a position.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v2.candidate import MasterKey, latest_version, own_profile, unreadable
from app.api.v2.deps import DbDep, SettingsDep, api_error, audit, require_role
from app.api.v2.discovery_schemas import (
    Discovery,
    DiscoveryAdded,
    DiscoveryDetail,
    DiscoveryEntry,
    DiscoveryGroup,
    RecommendationApplication,
    RecommendationDetail,
    RecommendationEntry,
    RecommendationGroup,
    Recommendations,
)
from app.api.v2.recruiter import Recruiter, member, org_job
from app.api.v2.recruiter_schemas import Counts
from app.api.v2.schemas import VersionReference
from app.core.config import Settings
from app.db.models import JobOffer, Match, OfferCoverage, Organization, User
from app.services import coverage
from app.storage import discovery
from app.storage.crypto import DecryptionFailed

candidate_router = APIRouter(prefix="/me", tags=["Recommendations"])
recruiter_router = APIRouter(prefix="/orgs/{organization_id}", tags=["Discovery"])
Candidate = Depends(require_role("candidate"))


def counts_of(row: OfferCoverage) -> Counts:
    return Counts(
        required_documented=row.required_documented, required_total=row.required_total, preferred_documented=row.preferred_documented,
        preferred_total=row.preferred_total, needs_review=row.needs_review_count,
    )


# --- Candidates: recommendations ---------------------------------------------


@candidate_router.get("/recommendations", response_model=Recommendations, summary="Open public offers, ordered by what my confirmed CV leaves uncovered")
def list_recommendations(user: User = Candidate, db: Session = DbDep) -> Recommendations:
    profile = own_profile(db, user)
    latest = latest_version(db, profile)
    version = discovery.current_version(db, profile.id if profile else None)
    public = db.scalar(select(func.count()).select_from(discovery.public_offers().subquery())) or 0
    if version is None:
        return Recommendations(cv_status="missing" if latest is None else "to_review", cv_version=None, newer_version_to_confirm=False, public_offers=public, pending=0, groups=[])
    groups, pending = discovery.recommendations(db, profile.id, version)
    entered = dict(db.execute(select(Match.job_offer_id, Match.source).where(Match.candidate_profile_id == profile.id)).all())
    return Recommendations(
        cv_status="confirmed", cv_version=VersionReference(id=version.id, number=version.number), newer_version_to_confirm=latest.id != version.id,
        public_offers=public, pending=pending,
        groups=[RecommendationGroup(
            required_missing=group.key.required_missing, preferred_missing=group.key.preferred_missing, needs_review=group.key.needs_review,
            entries=[RecommendationEntry(
                job_id=entry.item.job.id, title=entry.item.job.title, organization=entry.item.organization, published_at=entry.item.job.published_at,
                counts=counts_of(entry.item.row), application=entered.get(entry.item.job.id),
            ) for entry in group.entries],
        ) for group in groups],
    )


@candidate_router.get("/recommendations/{job_id}", response_model=RecommendationDetail, summary="One public offer: my documentary coverage, criterion by criterion")
def get_recommendation(job_id: uuid.UUID, user: User = Candidate, master: bytes = MasterKey, db: Session = DbDep) -> RecommendationDetail:
    job = db.scalar(discovery.public_offers().where(JobOffer.id == job_id))
    if job is None:
        raise api_error(404, "not_found", "Offer not found or no longer public.")
    profile = own_profile(db, user)
    version = discovery.current_version(db, profile.id if profile else None)
    if version is None:
        missing = latest_version(db, profile) is None
        raise api_error(409, "cv_missing" if missing else "cv_review_required", "Upload a CV first." if missing else "Review and confirm your current CV version first.")
    row = db.scalar(select(OfferCoverage).where(OfferCoverage.job_offer_id == job.id, OfferCoverage.candidate_profile_id == profile.id))
    if not discovery.up_to_date(row, job, version):
        raise api_error(409, "coverage_pending", "This coverage is still being computed.")
    try:
        result = discovery.read_comparison(db, master, row)
    except DecryptionFailed as error:
        raise unreadable(error) from error
    match = db.scalar(select(Match).where(Match.job_offer_id == job.id, Match.candidate_profile_id == profile.id))
    return RecommendationDetail(
        job_id=job.id, title=job.title, organization=db.get(Organization, job.organization_id).name, published_at=job.published_at, source_text=job.source_text,
        cv_version=VersionReference(id=version.id, number=version.number), counts=coverage.coverage_counts(result.comparisons), comparisons=result.comparisons,
        technical_evidence=result.technical_evidence, warnings=result.warnings, gaps=coverage.gaps(result.comparisons),
        application=RecommendationApplication(id=match.id, source=match.source, created_at=match.created_at) if match else None,
    )


# --- Recruiters: discovery -------------------------------------------------------


def detail(db: Session, master: bytes, row: OfferCoverage) -> DiscoveryDetail:
    try:
        result = discovery.read_comparison(db, master, row)
    except DecryptionFailed as error:
        raise unreadable(error) from error
    job = db.get(JobOffer, row.job_offer_id)
    return DiscoveryDetail(
        coverage_id=row.id, job_id=job.id, alias=row.alias_number, counts=counts_of(row), comparisons=result.comparisons,
        technical_evidence=result.technical_evidence, job_source_text=job.source_text,
    )


@recruiter_router.get("/jobs/{job_id}/discovery", response_model=Discovery, summary="Opt-in candidates for an open, public offer: anonymous, ordered by documentary coverage")
def job_discovery(organization_id: uuid.UUID, job_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> Discovery:
    member(db, user, organization_id)
    job = org_job(db, organization_id, job_id)
    if not discovery.is_public(job):
        raise api_error(409, "offer_not_public", "Discovery only covers open, public offers: the ones candidates also see, with their own coverage.")
    groups, pending = discovery.discovery(db, job)
    return Discovery(
        job_id=job.id, pending=pending,
        groups=[DiscoveryGroup(
            required_documented=group.key.required_documented, preferred_documented=group.key.preferred_documented, needs_review=group.key.needs_review,
            entries=[DiscoveryEntry(coverage_id=entry.item.id, alias=entry.item.alias_number, counts=counts_of(entry.item)) for entry in group.entries],
        ) for group in groups],
    )


@recruiter_router.get("/discovery/{coverage_id}", response_model=DiscoveryDetail, summary="Evidence of one discovered profile (anonymous, qualifications only)")
def discovered_profile(organization_id: uuid.UUID, coverage_id: uuid.UUID, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep) -> DiscoveryDetail:
    member(db, user, organization_id)
    row = discovery.org_row(db, organization_id, coverage_id)
    if row is None:
        raise api_error(404, "not_found", "Profile not found.")
    return detail(db, master, row)


@recruiter_router.post("/discovery/{coverage_id}/add", status_code=201, response_model=DiscoveryAdded, summary="Add one discovered profile to the offer's pipeline (explicit, audited)")
def add_discovered(organization_id: uuid.UUID, coverage_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> DiscoveryAdded:
    member(db, user, organization_id)
    row = discovery.org_row(db, organization_id, coverage_id)
    if row is None:
        raise api_error(404, "not_found", "Profile not found.")
    try:
        match = discovery.add_to_pipeline(db, row)
    except IntegrityError as error:  # Added by someone else a moment ago.
        db.rollback()
        raise api_error(409, "already_in_pipeline", "This profile is already in the offer's pipeline.") from error
    # The audit entry names the match only: never the candidate, their identity or the counts.
    audit(db, settings, "discovery.added", user.id, "match", match.id)
    db.commit()
    return DiscoveryAdded(match_id=match.id, alias=match.alias_number)
