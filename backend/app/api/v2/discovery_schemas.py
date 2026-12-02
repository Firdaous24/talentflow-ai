"""Contracts for recommendations, discovery and notifications (phase 10).

Counts only: no score, percentage, gauge or "match" field anywhere. Discovery payloads
are anonymous by construction: no field can carry identity, contact, place or dates."""

import uuid
from datetime import datetime
from typing import Literal

from app.api.v2.recruiter_schemas import RANKING_NOTICE, Counts, MatchSource
from app.api.v2.schemas import Schema, VersionReference
from app.models.job import RequirementComparison, TechnicalEvidence
from app.services.coverage import CoverageCounts, Gap

SortKey = Literal["required_documented_desc,preferred_documented_desc,needs_review_asc"]
SORT_KEY = "required_documented_desc,preferred_documented_desc,needs_review_asc"
# Recommendations compare offers whose totals differ: they sort on what is left uncovered.
GapSortKey = Literal["required_missing_asc,preferred_missing_asc,needs_review_asc"]
GAP_SORT_KEY = "required_missing_asc,preferred_missing_asc,needs_review_asc"
NotificationKind = Literal["offer_published", "profile_added", "application_received"]


class RecommendationEntry(Schema):
    job_id: uuid.UUID
    title: str | None
    organization: str
    published_at: datetime | None
    counts: Counts
    # Set when the candidate is already in this offer's pipeline, and how they entered it.
    application: MatchSource | None


class RecommendationGroup(Schema):
    """Offers that leave the same criteria uncovered (required, preferred) with the same number to interpret."""

    required_missing: int
    preferred_missing: int
    needs_review: int
    tie_order: Literal["publication_not_meaningful"] = "publication_not_meaningful"
    entries: list[RecommendationEntry]


class Recommendations(Schema):
    """Every open, public offer with the documentary coverage of the candidate's latest
    confirmed CV, ordered by what each offer leaves uncovered (the counts are those an
    organization sees; the order differs because totals differ between offers)."""

    notice: Literal["documentary_coverage_not_an_evaluation"] = "documentary_coverage_not_an_evaluation"
    sort_key: GapSortKey = GAP_SORT_KEY
    cv_status: Literal["confirmed", "missing", "to_review"]
    cv_version: VersionReference | None
    newer_version_to_confirm: bool
    public_offers: int
    pending: int
    groups: list[RecommendationGroup]


class RecommendationApplication(Schema):
    id: uuid.UUID
    source: MatchSource
    created_at: datetime


class RecommendationDetail(Schema):
    """One public offer and its coverage by the candidate's confirmed CV, criterion by criterion."""

    job_id: uuid.UUID
    title: str | None
    organization: str
    published_at: datetime | None
    source_text: str
    cv_version: VersionReference
    counts: CoverageCounts
    comparisons: list[RequirementComparison]
    technical_evidence: list[TechnicalEvidence]
    warnings: list[str]
    gaps: list[Gap]
    application: RecommendationApplication | None
    method: Literal["qualification-document-checklist-v1"] = "qualification-document-checklist-v1"
    notice: Literal["documentary_coverage_not_an_evaluation"] = "documentary_coverage_not_an_evaluation"


class DiscoveryEntry(Schema):
    coverage_id: uuid.UUID
    alias: int
    counts: Counts


class DiscoveryGroup(Schema):
    required_documented: int
    preferred_documented: int
    needs_review: int
    tie_order: Literal["arrival_not_meaningful"] = "arrival_not_meaningful"
    entries: list[DiscoveryEntry]


class Discovery(Schema):
    """Registered candidates who opted in to recruiter visibility, anonymous, for one open,
    public offer, in the ranking order. Nothing is done to anyone because of a position."""

    job_id: uuid.UUID
    notice: Literal["documentary_coverage_not_competence_decision_is_human"] = RANKING_NOTICE
    sort_key: SortKey = SORT_KEY
    scope: Literal["opt_in_candidates_anonymous"] = "opt_in_candidates_anonymous"
    groups: list[DiscoveryGroup]
    pending: int


class DiscoveryDetail(Schema):
    coverage_id: uuid.UUID
    job_id: uuid.UUID
    alias: int
    counts: Counts
    comparisons: list[RequirementComparison]
    technical_evidence: list[TechnicalEvidence]
    job_source_text: str


class DiscoveryAdded(Schema):
    match_id: uuid.UUID
    alias: int
    source: Literal["discovery"] = "discovery"


class NotificationOut(Schema):
    id: uuid.UUID
    kind: NotificationKind
    created_at: datetime
    read_at: datetime | None
    job_id: uuid.UUID | None
    job_title: str | None
    organization: str | None
    still_public: bool
    match_id: uuid.UUID | None
    alias: int | None
    counts: Counts | None


class Notifications(Schema):
    """In-app only. `enabled` is the `notifications` consent: without it nothing is created."""

    enabled: bool
    unread: int
    items: list[NotificationOut]
