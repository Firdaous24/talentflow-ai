"""Contracts for the recruiter pipeline, the two-candidate comparison, PDF reports and
the persistent LangGraph review (phase 9).

Like the ranking, these payloads are anonymous by construction (aliases only) and
have no field for a score, a rank, a winner or a recommendation."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from app.api.v2.recruiter_schemas import Counts
from app.api.v2.schemas import Schema
from app.models.job import (
    CandidateRequirementEvidence,
    RequirementCategory,
    RequirementClassification,
    RequirementEvidence,
    RequirementOrigin,
)

StageKey = Literal["new", "shortlisted", "interview", "decision"]
EvidenceStatus = Literal["documented", "not_documented", "needs_review"]
StageName = Annotated[str, BeforeValidator(lambda value: " ".join(value.split()) if isinstance(value, str) else value), Field(min_length=1, max_length=60)]


class Stage(Schema):
    id: uuid.UUID
    key: StageKey | None
    name: str | None
    position: int
    match_count: int


class StageCreate(Schema):
    name: StageName


class StageUpdate(Schema):
    name: StageName | None = None
    position: int | None = Field(default=None, ge=1, le=12)


class PipelineCard(Schema):
    match_id: uuid.UUID
    alias: int
    source: Literal["import", "application"]
    status: Literal["pending", "current"]
    counts: Counts | None
    identity_revealed: bool
    stage_changed_at: datetime


class PipelineColumn(Schema):
    stage: Stage
    cards: list[PipelineCard]


class Pipeline(Schema):
    job_id: uuid.UUID
    notice: Literal["moves_are_explicit_no_automatic_action"] = "moves_are_explicit_no_automatic_action"
    card_order: Literal["time_in_stage_not_meaningful"] = "time_in_stage_not_meaningful"
    columns: list[PipelineColumn]


class MoveRequest(Schema):
    from_stage_id: uuid.UUID = Field(description="The stage the person saw the candidate in (conflict check).")
    to_stage_id: uuid.UUID


class StageLabel(Schema):
    key: StageKey | None
    name: str | None


class PipelineEventOut(Schema):
    id: uuid.UUID
    at: datetime
    actor_email: str | None = Field(description="The member who made the move; null once that account is deleted.")
    from_stage: StageLabel
    to_stage: StageLabel


class MatchHistory(Schema):
    match_id: uuid.UUID
    entered_at: datetime
    events: list[PipelineEventOut]


class MoveResult(Schema):
    card: PipelineCard
    event: PipelineEventOut


class CompareSide(Schema):
    match_id: uuid.UUID
    alias: int
    source: Literal["import", "application"]
    counts: Counts
    identity_revealed: bool


class CompareCell(Schema):
    status: EvidenceStatus
    candidate_evidence: list[CandidateRequirementEvidence]


class CompareRow(Schema):
    requirement_id: str
    requirement_text: str
    category: RequirementCategory
    classification: RequirementClassification
    origin: RequirementOrigin
    job_evidence: list[RequirementEvidence]
    a: CompareCell
    b: CompareCell


class TwoCandidateComparison(Schema):
    job_id: uuid.UUID
    notice: Literal["side_by_side_no_winner"] = "side_by_side_no_winner"
    a: CompareSide
    b: CompareSide
    rows: list[CompareRow]
    job_source_text: str


class ReportRequest(Schema):
    locale: Literal["fr", "en"] | None = None


class ReportOut(Schema):
    id: uuid.UUID
    match_id: uuid.UUID
    status: Literal["queued", "rendering", "ready", "failed"]
    locale: Literal["fr", "en"]
    include_identity: bool
    page_count: int | None
    error_code: str | None
    created_at: datetime
    completed_at: datetime | None
    expires_at: datetime


WorkflowStatus = Literal["waiting_for_review", "completed", "blocked", "failed", "cancelled", "stale"]


class WorkflowStep(Schema):
    node: str
    status: Literal["completed", "pending", "waiting_for_review", "failed", "cancelled"]


class WorkflowErrorOut(Schema):
    code: str
    node: str | None


class WorkflowRunOut(Schema):
    id: uuid.UUID
    match_id: uuid.UUID
    status: WorkflowStatus
    current_node: str | None
    human_review_status: str
    steps: list[WorkflowStep]
    errors: list[WorkflowErrorOut]
    started_at: datetime
    updated_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by_email: str | None


class WorkflowView(Schema):
    run: WorkflowRunOut | None


class WorkflowAcknowledge(Schema):
    acknowledged: Literal[True] = Field(description="« J'ai examiné les preuves de chaque critère. » Required to resume the graph.")
