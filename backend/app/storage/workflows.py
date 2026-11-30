"""Repository for LangGraph evidence reviews of a match (phase 9).

The seven-node graph of the demo (`app/agents/graph.py`) runs unchanged on the
match's comparison input (confirmed criteria, qualification projection of the
reviewed CV). It stops at the real `human_review` interrupt; the run, its
checkpoints and its state are then sealed with the CV version's data key in
`workflow_runs`, so a review in progress survives a restart. Resuming requires a
recruiter's explicit acknowledgment, which is recorded (who, when) and audited.

Any change of criteria or CV version after the start makes the run `stale`: it can
no longer be resumed, exactly like the demo's snapshot checks. Once a run ends,
its checkpoints and the document snapshot are dropped; only the trace is kept.
"""

import json
import uuid
from typing import Any

from langgraph.types import Command
from langsmith import tracing_context
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.durable import DurableSaver
from app.agents.errors import WorkflowFault
from app.agents.graph import NODES, make_graph
from app.agents.verification import snapshot_hash, validate_minimization
from app.db.models import WORKFLOW_STATUSES, CVVersion, Match, WorkflowRun, utcnow
from app.storage import cv as store
from app.storage import matching
from app.storage.crypto import open_sealed, seal

TERMINAL = {"completed", "blocked", "failed", "cancelled", "stale"}
PUBLIC_KEYS = ("status", "current_node", "completed_nodes", "human_review_status", "errors", "validation_notes")


def _context(run: WorkflowRun) -> str:
    return f"workflow_run|{run.id}|state"


def _config(run: WorkflowRun) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(run.id)}, "recursion_limit": 16}


def _key(db: Session, master: bytes, run: WorkflowRun) -> bytes:
    return store.data_key(master, db.get(CVVersion, run.cv_version_id))


def _write(db: Session, master: bytes, run: WorkflowRun, state: dict[str, Any], checkpoints: dict[str, Any] | None) -> None:
    payload = {"state": {key: state.get(key) for key in PUBLIC_KEYS}, "checkpoints": checkpoints}
    run.state_enc = seal(_key(db, master, run), json.dumps(payload, ensure_ascii=False).encode("utf-8"), _context(run))
    run.updated_at = utcnow()


def read(db: Session, master: bytes, run: WorkflowRun) -> dict[str, Any]:
    return json.loads(open_sealed(_key(db, master, run), run.state_enc, _context(run)))


def _execute(graph, value, config) -> dict[str, Any]:
    try:
        # Same rule as the demo: never export qualification text to a tracing service.
        with tracing_context(enabled=False):
            graph.invoke(value, config)
        return dict(graph.get_state(config).values)
    except Exception:  # noqa: BLE001 - no document text or exception detail leaves the graph.
        checkpoint = graph.get_state(config)
        state = dict(checkpoint.values)
        node = checkpoint.next[0] if checkpoint.next else state.get("current_node", NODES[0])
        state.update(status="failed", current_node=node, errors=[{"code": "graph_execution_failed", "message": "The bounded graph execution failed.", "node": node, "recoverable": False}])
        return state


def _store(db: Session, master: bytes, run: WorkflowRun, saver: DurableSaver, state: dict[str, Any]) -> None:
    status = state.get("status")
    run.status = status if status in WORKFLOW_STATUSES else "failed"
    run.current_node = state.get("current_node")
    # Only a run paused at the interrupt keeps its checkpoints (and with them the snapshot).
    _write(db, master, run, state, saver.export_thread(str(run.id)) if run.status == "waiting_for_review" else None)


def latest(db: Session, match: Match) -> WorkflowRun | None:
    return db.scalar(select(WorkflowRun).where(WorkflowRun.match_id == match.id).order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc()).limit(1))


def start(db: Session, master: bytes, match: Match, actor_id: uuid.UUID) -> WorkflowRun:
    request = matching.match_request(db, master, match)
    if request is None:
        raise WorkflowFault("review_required", "Both the criteria and the CV profile must be confirmed.", 409)
    validate_minimization(request)  # Before any checkpoint exists, as in the demo.
    fingerprint = snapshot_hash(request)
    run = WorkflowRun(
        organization_id=match.organization_id, match_id=match.id, cv_version_id=match.cv_version_id,
        started_by=actor_id, status="waiting_for_review", current_node=NODES[0], snapshot_hash=fingerprint,
    )
    db.add(run)
    db.flush()
    saver = DurableSaver()
    graph = make_graph(saver)
    graph.step_timeout = 10
    state = _execute(graph, {
        "workflow_id": str(run.id), "request_revision": str(run.id), "snapshot_hash": fingerprint, "request": request.model_dump(mode="json"),
        "status": "processing", "current_node": NODES[0], "completed_nodes": [], "human_review_status": "not_requested", "errors": [],
        "validation_notes": [], "retry_count": 0,
    }, _config(run))
    _store(db, master, run, saver, state)
    return run


def _mark_stale(db: Session, master: bytes, run: WorkflowRun) -> None:
    state = read(db, master, run)["state"]
    state.update(status="stale", errors=[{"code": "workflow_stale", "message": "The criteria or the CV changed after this review started.", "node": "human_review", "recoverable": False}])
    run.status = "stale"
    _write(db, master, run, state, None)


def resume(db: Session, master: bytes, run: WorkflowRun, match: Match, actor_id: uuid.UUID) -> WorkflowRun:
    if run.status != "waiting_for_review":
        raise WorkflowFault("workflow_not_waiting", "This review is not waiting for an acknowledgment.", 409)
    request = matching.match_request(db, master, match) if match.status == "current" else None
    if request is None or match.cv_version_id != run.cv_version_id or snapshot_hash(request) != run.snapshot_hash:
        _mark_stale(db, master, run)
        return run
    saver = DurableSaver.from_snapshot(read(db, master, run)["checkpoints"])
    graph = make_graph(saver)
    graph.step_timeout = 10
    paused = graph.get_state(_config(run))
    if paused.next != ("human_review",):
        raise WorkflowFault("workflow_not_waiting", "This review is not paused at the human review step.", 409)
    state = _execute(graph, Command(resume={"acknowledged": True, "request_revision": str(run.id), "snapshot_hash": run.snapshot_hash}), _config(run))
    if state.get("status") == "completed":
        run.acknowledged_by, run.acknowledged_at = actor_id, utcnow()
    _store(db, master, run, saver, state)
    return run


def cancel(db: Session, master: bytes, run: WorkflowRun) -> WorkflowRun:
    if run.status == "completed":
        raise WorkflowFault("workflow_completed", "This review is already completed.", 409)
    if run.status in TERMINAL:
        return run
    state = read(db, master, run)["state"]
    state["status"] = "cancelled"
    run.status = "cancelled"
    _write(db, master, run, state, None)
    return run


def steps(state: dict[str, Any]) -> list[dict[str, str]]:
    """Each node's status, from the graph's own trace (no simulated progress)."""
    status, current, done = state.get("status"), state.get("current_node"), set(state.get("completed_nodes") or [])
    result = []
    for node in NODES:
        step = "completed" if node in done else "pending"
        if node == current and status == "waiting_for_review":
            step = "waiting_for_review"
        elif node == current and status in {"blocked", "failed", "stale"}:
            step = "failed"
        elif step == "pending" and status in {"cancelled", "stale"}:
            step = "cancelled"
        result.append({"node": node, "status": step})
    return result


def acknowledged_review(db: Session, match: Match) -> WorkflowRun | None:
    """The completed review that covers the match's current comparison, if any."""
    if match.computed_at is None:
        return None
    return db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.match_id == match.id, WorkflowRun.status == "completed", WorkflowRun.cv_version_id == match.cv_version_id,
            WorkflowRun.acknowledged_at.is_not(None), WorkflowRun.created_at >= match.computed_at,
        ).order_by(WorkflowRun.acknowledged_at.desc()).limit(1)
    )
