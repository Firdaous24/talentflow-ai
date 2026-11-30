"""Repository for the recruiter pipeline (phase 9): an organization's stages and the
explicit moves of its matches between them.

Rules (non-negotiable):
- a match enters the organization's first stage when it is created; that is not a
  move and records no event;
- every later move is one person's explicit action, recorded with its author and
  time (`pipeline_events`) and in the audit log;
- no stage triggers anything: no e-mail, no rejection, no message to the candidate,
  whatever the stage is called, including « Décision »;
- a stage that still holds matches cannot be deleted, and an organization always
  keeps at least one stage.
"""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import DEFAULT_STAGE_KEYS, Match, PipelineEvent, PipelineStage, utcnow

MAX_STAGES = 12


class PipelineError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def stages(db: Session, organization_id: uuid.UUID) -> list[PipelineStage]:
    return list(db.scalars(select(PipelineStage).where(PipelineStage.organization_id == organization_id).order_by(PipelineStage.position, PipelineStage.created_at, PipelineStage.id)).all())


def ensure_stages(db: Session, organization_id: uuid.UUID) -> list[PipelineStage]:
    """The organization's stages, creating the default ones if it has none yet."""
    current = stages(db, organization_id)
    if current:
        return current
    for position, key in enumerate(DEFAULT_STAGE_KEYS, start=1):
        db.add(PipelineStage(organization_id=organization_id, key=key, position=position))
    db.flush()
    return stages(db, organization_id)


def first_stage(db: Session, organization_id: uuid.UUID) -> PipelineStage:
    return ensure_stages(db, organization_id)[0]


def org_stage(db: Session, organization_id: uuid.UUID, stage_id: uuid.UUID) -> PipelineStage | None:
    return db.scalar(select(PipelineStage).where(PipelineStage.id == stage_id, PipelineStage.organization_id == organization_id))


def _name_taken(db: Session, organization_id: uuid.UUID, name: str, except_id: uuid.UUID | None = None) -> bool:
    query = select(PipelineStage.id).where(PipelineStage.organization_id == organization_id, func.lower(PipelineStage.name) == name.lower())
    if except_id is not None:
        query = query.where(PipelineStage.id != except_id)
    return db.scalar(query.limit(1)) is not None


def _renumber(ordered: list[PipelineStage]) -> None:
    for position, stage in enumerate(ordered, start=1):
        stage.position = position


def create_stage(db: Session, organization_id: uuid.UUID, name: str) -> PipelineStage:
    current = ensure_stages(db, organization_id)
    if len(current) >= MAX_STAGES:
        raise PipelineError(409, "stage_limit", f"A pipeline has at most {MAX_STAGES} stages.")
    if _name_taken(db, organization_id, name):
        raise PipelineError(409, "stage_exists", "A stage already has this name.")
    stage = PipelineStage(organization_id=organization_id, name=name, position=current[-1].position + 1)
    db.add(stage)
    db.flush()
    return stage


def update_stage(db: Session, stage: PipelineStage, name: str | None, position: int | None) -> PipelineStage:
    if name is not None:
        if _name_taken(db, stage.organization_id, name, stage.id):
            raise PipelineError(409, "stage_exists", "A stage already has this name.")
        stage.name = name
    if position is not None:
        ordered = [item for item in stages(db, stage.organization_id) if item.id != stage.id]
        ordered.insert(min(max(position, 1), len(ordered) + 1) - 1, stage)
        _renumber(ordered)
    db.flush()
    return stage


def delete_stage(db: Session, stage: PipelineStage, visible_count: int) -> None:
    current = stages(db, stage.organization_id)
    if len(current) <= 1:
        raise PipelineError(409, "last_stage", "A pipeline keeps at least one stage.")
    if visible_count:
        # Never move a visible candidate automatically: the recruiter empties the stage first.
        raise PipelineError(409, "stage_not_empty", "Move the candidates of this stage before deleting it.")
    remaining = [item for item in current if item.id != stage.id]
    # Matches the organization cannot see (a candidate withdrew recruiter visibility) are
    # shown nowhere; they wait in the first remaining stage, without any event, and appear
    # there only if the candidate grants visibility again.
    db.execute(update(Match).where(Match.pipeline_stage_id == stage.id).values(pipeline_stage_id=remaining[0].id).execution_options(synchronize_session=False))
    db.delete(stage)
    db.flush()
    _renumber(remaining)
    db.flush()


def move(db: Session, match: Match, expected_from: uuid.UUID, target: PipelineStage, actor_id: uuid.UUID) -> PipelineEvent:
    """One explicit move. `expected_from` is the stage the person saw: if someone else moved
    the match in between, nothing happens and the caller gets a conflict to show."""
    if target.organization_id != match.organization_id:
        raise PipelineError(404, "not_found", "Stage not found.")
    if match.pipeline_stage_id != expected_from:
        raise PipelineError(409, "stage_conflict", "This candidate was moved in the meantime. Reload the pipeline.")
    if target.id == match.pipeline_stage_id:
        raise PipelineError(409, "stage_unchanged", "The candidate is already in this stage.")
    source = db.get(PipelineStage, match.pipeline_stage_id)
    now = utcnow()
    event = PipelineEvent(
        organization_id=match.organization_id, match_id=match.id, actor_id=actor_id, from_stage_id=source.id, to_stage_id=target.id,
        from_key=source.key, from_name=source.name, to_key=target.key, to_name=target.name, created_at=now,
    )
    db.add(event)
    match.pipeline_stage_id, match.stage_changed_at = target.id, now
    db.flush()
    return event


def history(db: Session, match: Match) -> list[PipelineEvent]:
    return list(db.scalars(select(PipelineEvent).where(PipelineEvent.match_id == match.id).order_by(PipelineEvent.created_at.desc(), PipelineEvent.id.desc())).all())
