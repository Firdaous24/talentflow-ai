"""Recruiter pipeline, two-candidate comparison, PDF evidence reports and the persistent
LangGraph review (phase 9).

Same isolation as the recruiter space: every route starts with the membership check
and every resource is filtered by organization and by the visibility rule of
app.storage.matching, so another organization's identifiers answer 404.

Non-negotiable: a move between stages is always one person's explicit request,
recorded with its author and time; no stage, including « Décision », sends an e-mail
or does anything to the candidate. The comparison of two candidates names no
winner, and reports stay anonymous unless the identity was revealed beforehand.
"""

import uuid

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.errors import WorkflowFault
from app.api.v2.candidate import MasterKey, unreadable
from app.api.v2.deps import DbDep, SettingsDep, api_error, audit
from app.api.v2.pipeline_schemas import (
    CompareCell,
    CompareRow,
    CompareSide,
    MatchHistory,
    MoveRequest,
    MoveResult,
    Pipeline,
    PipelineCard,
    PipelineColumn,
    PipelineEventOut,
    ReportOut,
    ReportRequest,
    Stage,
    StageCreate,
    StageLabel,
    StageUpdate,
    TwoCandidateComparison,
    WorkflowAcknowledge,
    WorkflowErrorOut,
    WorkflowRunOut,
    WorkflowStep,
    WorkflowView,
)
from app.api.v2.recruiter import Recruiter, counts, member, org_job, org_match
from app.core.config import Settings
from app.db.models import EvidenceReport, Match, PipelineEvent, PipelineStage, User, WorkflowRun
from app.storage import matching, pipeline, reports, workflows
from app.storage.crypto import DecryptionFailed

router = APIRouter(prefix="/orgs/{organization_id}", tags=["Recruiter pipeline"])


def pipeline_failure(error: pipeline.PipelineError):
    return api_error(error.status, error.code, error.message)


def visible_count(db: Session, organization_id: uuid.UUID, stage_id: uuid.UUID | None = None) -> dict[uuid.UUID, int]:
    visible = matching.visible_matches(organization_id).subquery()
    query = select(visible.c.pipeline_stage_id, func.count()).group_by(visible.c.pipeline_stage_id)
    if stage_id is not None:
        query = query.where(visible.c.pipeline_stage_id == stage_id)
    return dict(db.execute(query).all())


def stage_out(stage: PipelineStage, count: int) -> Stage:
    return Stage(id=stage.id, key=stage.key, name=stage.name, position=stage.position, match_count=count)


def org_stage(db: Session, organization_id: uuid.UUID, stage_id: uuid.UUID) -> PipelineStage:
    stage = pipeline.org_stage(db, organization_id, stage_id)
    if stage is None:
        raise api_error(404, "not_found", "Stage not found.")
    return stage


def card(match: Match) -> PipelineCard:
    return PipelineCard(
        match_id=match.id, alias=match.alias_number, source=match.source, status=match.status, counts=counts(match) if match.status == "current" else None,
        identity_revealed=match.identity_revealed_at is not None, stage_changed_at=match.stage_changed_at,
    )


def event_out(db: Session, event: PipelineEvent) -> PipelineEventOut:
    actor = db.get(User, event.actor_id) if event.actor_id else None
    return PipelineEventOut(
        id=event.id, at=event.created_at, actor_email=actor.email if actor else None,
        from_stage=StageLabel(key=event.from_key, name=event.from_name), to_stage=StageLabel(key=event.to_key, name=event.to_name),
    )


# --- Stages ----------------------------------------------------------------


@router.get("/pipeline-stages", response_model=list[Stage], summary="The organization's pipeline stages, in order")
def list_stages(organization_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> list[Stage]:
    member(db, user, organization_id)
    found = visible_count(db, organization_id)
    return [stage_out(stage, found.get(stage.id, 0)) for stage in pipeline.stages(db, organization_id)]


@router.post("/pipeline-stages", status_code=201, response_model=Stage, summary="Add a stage at the end of the pipeline")
def create_stage(organization_id: uuid.UUID, body: StageCreate, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> Stage:
    member(db, user, organization_id)
    try:
        stage = pipeline.create_stage(db, organization_id, body.name)
    except pipeline.PipelineError as error:
        raise pipeline_failure(error) from error
    audit(db, settings, "pipeline.stage_created", user.id, "pipeline_stage", stage.id)
    db.commit()
    return stage_out(stage, 0)


@router.patch("/pipeline-stages/{stage_id}", response_model=Stage, summary="Rename or reorder a stage")
def update_stage(organization_id: uuid.UUID, stage_id: uuid.UUID, body: StageUpdate, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> Stage:
    member(db, user, organization_id)
    stage = org_stage(db, organization_id, stage_id)
    try:
        pipeline.update_stage(db, stage, body.name, body.position)
    except pipeline.PipelineError as error:
        raise pipeline_failure(error) from error
    audit(db, settings, "pipeline.stage_updated", user.id, "pipeline_stage", stage.id, renamed=body.name is not None, position=stage.position)
    db.commit()
    return stage_out(stage, visible_count(db, organization_id, stage.id).get(stage.id, 0))


@router.delete("/pipeline-stages/{stage_id}", status_code=204, summary="Delete an empty stage")
def delete_stage(organization_id: uuid.UUID, stage_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> Response:
    member(db, user, organization_id)
    stage = org_stage(db, organization_id, stage_id)
    try:
        pipeline.delete_stage(db, stage, visible_count(db, organization_id, stage.id).get(stage.id, 0))
    except pipeline.PipelineError as error:
        raise pipeline_failure(error) from error
    audit(db, settings, "pipeline.stage_deleted", user.id, "pipeline_stage", stage_id)
    db.commit()
    return Response(status_code=204)


# --- Board and moves -------------------------------------------------------


@router.get("/jobs/{job_id}/pipeline", response_model=Pipeline, summary="Kanban of an offer: visible candidates per stage, anonymous")
def job_pipeline(organization_id: uuid.UUID, job_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> Pipeline:
    member(db, user, organization_id)
    job = org_job(db, organization_id, job_id)
    stages = pipeline.stages(db, organization_id)
    # Within a stage, cards follow the time they entered it: never the ranking.
    rows = db.scalars(matching.visible_matches(organization_id).where(Match.job_offer_id == job.id).order_by(Match.stage_changed_at, Match.alias_number)).all()
    by_stage: dict[uuid.UUID, list[Match]] = {stage.id: [] for stage in stages}
    for row in rows:
        by_stage.setdefault(row.pipeline_stage_id, []).append(row)
    return Pipeline(job_id=job.id, columns=[PipelineColumn(stage=stage_out(stage, len(by_stage[stage.id])), cards=[card(row) for row in by_stage[stage.id]]) for stage in stages])


@router.patch("/matches/{match_id}/stage", response_model=MoveResult, summary="Move a candidate to another stage (explicit, recorded, no action)")
def move_match(organization_id: uuid.UUID, match_id: uuid.UUID, body: MoveRequest, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> MoveResult:
    member(db, user, organization_id)
    match = db.scalar(matching.visible_matches(organization_id).where(Match.id == match_id).with_for_update(of=Match))
    if match is None:
        raise api_error(404, "not_found", "Match not found.")
    target = org_stage(db, organization_id, body.to_stage_id)
    try:
        event = pipeline.move(db, match, body.from_stage_id, target, user.id)
    except pipeline.PipelineError as error:
        raise pipeline_failure(error) from error
    audit(db, settings, "pipeline.moved", user.id, "match", match.id, from_stage=str(event.from_stage_id), to_stage=str(event.to_stage_id))
    db.commit()
    return MoveResult(card=card(match), event=event_out(db, event))


@router.get("/matches/{match_id}/history", response_model=MatchHistory, summary="Every move of a candidate: who, when, from and to which stage")
def match_history(organization_id: uuid.UUID, match_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> MatchHistory:
    member(db, user, organization_id)
    match = org_match(db, organization_id, match_id)
    return MatchHistory(match_id=match.id, entered_at=match.created_at, events=[event_out(db, event) for event in pipeline.history(db, match)])


# --- Two-candidate comparison ----------------------------------------------


@router.get("/jobs/{job_id}/compare", response_model=TwoCandidateComparison, summary="Two candidates side by side on the same criteria, without a winner")
def compare_two(
    organization_id: uuid.UUID, job_id: uuid.UUID, a: uuid.UUID = Query(description="First match"), b: uuid.UUID = Query(description="Second match"),
    user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep,
) -> TwoCandidateComparison:
    member(db, user, organization_id)
    job = org_job(db, organization_id, job_id)
    left, right = org_match(db, organization_id, a), org_match(db, organization_id, b)
    if left.job_offer_id != job.id or right.job_offer_id != job.id:
        raise api_error(404, "not_found", "Match not found.")
    if left.id == right.id:
        raise api_error(422, "same_match", "Choose two different candidates.")
    if left.status != "current" or right.status != "current":
        raise api_error(409, "match_pending", "This comparison is still being computed.")
    try:
        first, second = matching.read_comparison(db, master, left), matching.read_comparison(db, master, right)
    except DecryptionFailed as error:
        raise unreadable(error) from error
    if [item.requirement_id for item in first.comparisons] != [item.requirement_id for item in second.comparisons]:
        raise api_error(409, "match_pending", "This comparison is still being computed.")
    rows = [
        CompareRow(
            requirement_id=x.requirement_id, requirement_text=x.requirement_text, category=x.category, classification=x.classification, origin=x.origin, job_evidence=x.job_evidence,
            a=CompareCell(status=x.status, candidate_evidence=x.candidate_evidence), b=CompareCell(status=y.status, candidate_evidence=y.candidate_evidence),
        )
        for x, y in zip(first.comparisons, second.comparisons, strict=True)
    ]
    side = lambda match: CompareSide(match_id=match.id, alias=match.alias_number, source=match.source, counts=counts(match), identity_revealed=match.identity_revealed_at is not None)  # noqa: E731
    return TwoCandidateComparison(job_id=job.id, a=side(left), b=side(right), rows=rows, job_source_text=job.source_text)


# --- PDF evidence reports --------------------------------------------------


def report_out(report: EvidenceReport) -> ReportOut:
    return ReportOut(
        id=report.id, match_id=report.match_id, status=report.status, locale=report.locale, include_identity=report.include_identity, page_count=report.page_count,
        error_code=report.error_code, created_at=report.created_at, completed_at=report.completed_at, expires_at=report.expires_at,
    )


def org_report(db: Session, organization_id: uuid.UUID, report_id: uuid.UUID) -> EvidenceReport:
    report = reports.org_report(db, organization_id, report_id)
    if report is None:
        raise api_error(404, "not_found", "Report not found.")
    return report


@router.post("/matches/{match_id}/reports", status_code=202, response_model=ReportOut, summary="Request the PDF evidence report of a match (rendered by the worker)")
def request_report(organization_id: uuid.UUID, match_id: uuid.UUID, body: ReportRequest, user: User = Recruiter, db: Session = DbDep, settings: Settings = SettingsDep) -> ReportOut:
    member(db, user, organization_id)
    match = org_match(db, organization_id, match_id)
    if match.status != "current":
        raise api_error(409, "match_pending", "This comparison is still being computed.")
    report = reports.request(db, match, user.id, body.locale or user.locale)
    audit(db, settings, "report.requested", user.id, "match", match.id, report=str(report.id), identity_included=report.include_identity)
    db.commit()
    return report_out(report)


@router.get("/matches/{match_id}/reports", response_model=list[ReportOut], summary="Reports of a match (kept 30 days)")
def list_reports(organization_id: uuid.UUID, match_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> list[ReportOut]:
    member(db, user, organization_id)
    return [report_out(report) for report in reports.for_match(db, org_match(db, organization_id, match_id))]


@router.get("/reports/{report_id}", response_model=ReportOut, summary="Status of a report")
def get_report(organization_id: uuid.UUID, report_id: uuid.UUID, user: User = Recruiter, db: Session = DbDep) -> ReportOut:
    member(db, user, organization_id)
    return report_out(org_report(db, organization_id, report_id))


@router.get("/reports/{report_id}/pdf", summary="Download a ready report", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def download_report(organization_id: uuid.UUID, report_id: uuid.UUID, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep, settings: Settings = SettingsDep) -> Response:
    member(db, user, organization_id)
    report = org_report(db, organization_id, report_id)
    if report.status != "ready":
        raise api_error(409, "report_not_ready", "This report is not ready.")
    try:
        data = reports.read_pdf(db, master, report)
    except DecryptionFailed as error:
        raise unreadable(error) from error
    alias = db.get(Match, report.match_id).alias_number
    audit(db, settings, "report.downloaded", user.id, "evidence_report", report.id)
    db.commit()
    filename = f"rapport-preuves-A-{alias}.pdf" if report.locale == "fr" else f"evidence-report-A-{alias}.pdf"
    return Response(content=data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


# --- Persistent LangGraph review -------------------------------------------


def run_out(db: Session, master: bytes, run: WorkflowRun) -> WorkflowRunOut:
    try:
        state = workflows.read(db, master, run)["state"]
    except DecryptionFailed as error:
        raise unreadable(error) from error
    acknowledger = db.get(User, run.acknowledged_by) if run.acknowledged_by else None
    return WorkflowRunOut(
        id=run.id, match_id=run.match_id, status=run.status, current_node=run.current_node, human_review_status=state.get("human_review_status") or "not_requested",
        steps=[WorkflowStep(**step) for step in workflows.steps(state)], errors=[WorkflowErrorOut(code=error["code"], node=error.get("node")) for error in state.get("errors") or []],
        started_at=run.created_at, updated_at=run.updated_at, acknowledged_at=run.acknowledged_at, acknowledged_by_email=acknowledger.email if acknowledger else None,
    )


def workflow_failure(error: WorkflowFault):
    return api_error(error.status_code, error.code, error.message)


@router.get("/matches/{match_id}/workflow", response_model=WorkflowView, summary="The latest guided evidence review of a match")
def get_workflow(organization_id: uuid.UUID, match_id: uuid.UUID, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep) -> WorkflowView:
    member(db, user, organization_id)
    run = workflows.latest(db, org_match(db, organization_id, match_id))
    return WorkflowView(run=run_out(db, master, run) if run else None)


@router.post("/matches/{match_id}/workflow", status_code=201, response_model=WorkflowRunOut, summary="Start a guided evidence review (pauses for a human acknowledgment)")
def start_workflow(organization_id: uuid.UUID, match_id: uuid.UUID, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep, settings: Settings = SettingsDep) -> WorkflowRunOut:
    member(db, user, organization_id)
    match = db.scalar(matching.visible_matches(organization_id).where(Match.id == match_id).with_for_update(of=Match))
    if match is None:
        raise api_error(404, "not_found", "Match not found.")
    if match.status != "current":
        raise api_error(409, "match_pending", "This comparison is still being computed.")
    previous = workflows.latest(db, match)
    if previous is not None and previous.status == "waiting_for_review":
        raise api_error(409, "workflow_in_progress", "A review of this candidate is already waiting for an acknowledgment.")
    try:
        run = workflows.start(db, master, match, user.id)
    except WorkflowFault as error:
        raise workflow_failure(error) from error
    except DecryptionFailed as error:
        raise unreadable(error) from error
    audit(db, settings, "workflow.started", user.id, "match", match.id, run=str(run.id), status=run.status)
    db.commit()
    return run_out(db, master, run)


def current_run(db: Session, organization_id: uuid.UUID, match_id: uuid.UUID) -> tuple[Match, WorkflowRun]:
    match = org_match(db, organization_id, match_id)
    run = db.scalar(select(WorkflowRun).where(WorkflowRun.match_id == match.id).order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc()).limit(1).with_for_update())
    if run is None:
        raise api_error(404, "workflow_not_found", "No review was started for this candidate.")
    return match, run


@router.post("/matches/{match_id}/workflow/resume", response_model=WorkflowRunOut, summary="Acknowledge the evidence and let the graph finish its report")
def resume_workflow(organization_id: uuid.UUID, match_id: uuid.UUID, body: WorkflowAcknowledge, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep, settings: Settings = SettingsDep) -> WorkflowRunOut:
    member(db, user, organization_id)
    match, run = current_run(db, organization_id, match_id)
    try:
        workflows.resume(db, master, run, match, user.id)
    except WorkflowFault as error:
        raise workflow_failure(error) from error
    except DecryptionFailed as error:
        raise unreadable(error) from error
    if run.status == "stale":
        db.commit()
        raise api_error(409, "workflow_stale", "The criteria or the CV changed after this review started. Start a new review.")
    audit(db, settings, "workflow.acknowledged", user.id, "match", match.id, run=str(run.id), status=run.status)
    db.commit()
    return run_out(db, master, run)


@router.post("/matches/{match_id}/workflow/cancel", response_model=WorkflowRunOut, summary="Cancel the review in progress")
def cancel_workflow(organization_id: uuid.UUID, match_id: uuid.UUID, user: User = Recruiter, master: bytes = MasterKey, db: Session = DbDep, settings: Settings = SettingsDep) -> WorkflowRunOut:
    member(db, user, organization_id)
    match, run = current_run(db, organization_id, match_id)
    try:
        workflows.cancel(db, master, run)
    except WorkflowFault as error:
        raise workflow_failure(error) from error
    except DecryptionFailed as error:
        raise unreadable(error) from error
    audit(db, settings, "workflow.cancelled", user.id, "match", match.id, run=str(run.id))
    db.commit()
    return run_out(db, master, run)
