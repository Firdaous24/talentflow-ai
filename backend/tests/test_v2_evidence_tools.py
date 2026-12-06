"""Phase 9 evidence tools: two candidates side by side without a winner, PDF evidence
reports rendered by the worker (exact quotes and offsets, anonymous unless revealed,
sealed, kept 30 days) and the LangGraph review persisted per match (real interrupt,
survives a restart, explicit acknowledgment, invalidated by any change)."""

import json
import re
import uuid
from datetime import timedelta

import pymupdf
import pytest
from conftest import make_pdf, new_v2_client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from v2_helpers import fictional_cv, import_files, login, recruiter_job, run_worker, unsafe

from app.agents.durable import DurableSaver
from app.agents.graph import make_graph
from app.db.models import WorkflowRun, utcnow
from app.storage import workflows
from app.storage.crypto import master_key
from app.worker import run_once

SKILLS = {1: ["Python", "Docker", "FastAPI"], 2: ["Python"], 3: ["Docker", "Kubernetes"]}
IDENTITY_MARKERS = ["Imported Person", "@example.com", "+212", "Fictional College", "2019", "2022"]


def sql(url: str, statement: str, **params):
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return connection.execute(text(statement), params).all()
    finally:
        engine.dispose()


@pytest.fixture
def ranked(v2_client, v2_env):
    org, job = recruiter_job(v2_client, "evidence@example.com")
    import_files(v2_client, org, job, [make_pdf(fictional_cv(number, SKILLS[number])) for number in SKILLS])
    run_worker(v2_env)
    for item in v2_client.get(f"/api/v2/orgs/{org}/jobs/{job}/review-queue").json():
        assert unsafe(v2_client, "POST", f"/api/v2/orgs/{org}/profiles/{item['profile_id']}/confirm", {"warnings_acknowledged": True}).status_code == 201
    run_worker(v2_env)
    groups = v2_client.get(f"/api/v2/orgs/{org}/jobs/{job}/ranking").json()["groups"]
    by_alias = {entry["alias"]: entry["match_id"] for group in groups for entry in group["entries"]}
    return v2_client, org, job, by_alias


def pdf_text(data: bytes) -> str:
    document = pymupdf.open("pdf", data)
    # Without TEXT_PRESERVE_LIGATURES, ligature glyphs are extracted as their letters.
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    content = " ".join(page.get_text("text", flags=flags) for page in document)
    return re.sub(r"\s+", " ", content)


def normalized(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def test_two_candidates_side_by_side_without_a_winner(ranked, v2_env):
    client, org, job, alias = ranked
    response = client.get(f"/api/v2/orgs/{org}/jobs/{job}/compare", params={"a": alias[1], "b": alias[2]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["notice"] == "side_by_side_no_winner"
    assert set(body) == {"job_id", "notice", "a", "b", "rows", "job_source_text"}
    assert (body["a"]["alias"], body["b"]["alias"]) == (1, 2)
    assert set(body["a"]) == {"match_id", "alias", "source", "counts", "identity_revealed"}
    assert set(body["rows"][0]) == {"requirement_id", "requirement_text", "category", "classification", "origin", "job_evidence", "a", "b"}
    statuses = {row["requirement_text"]: (row["a"]["status"], row["b"]["status"]) for row in body["rows"]}
    assert statuses["Python"] == ("documented", "documented")
    assert statuses["Docker"] == ("documented", "not_documented")
    assert statuses["Kubernetes"] == ("not_documented", "not_documented")
    serialized = json.dumps({key: value for key, value in body.items() if key != "notice"}).lower()
    for word in ("winner", "best", "better", "score", "rank", "recommend", "percent"):
        assert word not in serialized
    for marker in IDENTITY_MARKERS:
        assert marker.lower() not in serialized
    # Symmetric: swapping the two sides swaps the columns, nothing else.
    swapped = client.get(f"/api/v2/orgs/{org}/jobs/{job}/compare", params={"a": alias[2], "b": alias[1]}).json()
    assert [(row["a"], row["b"]) for row in swapped["rows"]] == [(row["b"], row["a"]) for row in body["rows"]]
    same = client.get(f"/api/v2/orgs/{org}/jobs/{job}/compare", params={"a": alias[1], "b": alias[1]})
    assert (same.status_code, same.json()["detail"]["code"]) == (422, "same_match")
    # Changed criteria: matches are recomputed, the comparison waits.
    requirements = client.get(f"/api/v2/orgs/{org}/jobs/{job}").json()["requirements"]
    unsafe(client, "PUT", f"/api/v2/orgs/{org}/jobs/{job}/requirements", {"requirements": requirements[:3]})
    unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs/{job}/confirm")
    pending = client.get(f"/api/v2/orgs/{org}/jobs/{job}/compare", params={"a": alias[1], "b": alias[2]})
    assert (pending.status_code, pending.json()["detail"]["code"]) == (409, "match_pending")
    # A match of another offer of the same organization is not part of this comparison.
    other_job = unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs", {"text": "Data Analyst\nRequired qualifications:\n- SQL"}).json()["id"]
    assert client.get(f"/api/v2/orgs/{org}/jobs/{other_job}/compare", params={"a": alias[1], "b": alias[2]}).status_code == 404


def test_pdf_report_is_rendered_by_the_worker_exact_anonymous_and_sealed(ranked, v2_env):
    client, org, job, alias = ranked
    match_id = alias[1]
    detail = client.get(f"/api/v2/orgs/{org}/matches/{match_id}").json()
    requested = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/reports", {"locale": "fr"})
    assert requested.status_code == 202, requested.text
    report = requested.json()
    assert (report["status"], report["include_identity"], report["locale"]) == ("queued", False, "fr")
    not_ready = client.get(f"/api/v2/orgs/{org}/reports/{report['id']}/pdf")
    assert (not_ready.status_code, not_ready.json()["detail"]["code"]) == (409, "report_not_ready")
    assert run_worker(v2_env)["reports"] == 1
    ready = client.get(f"/api/v2/orgs/{org}/reports/{report['id']}").json()
    assert ready["status"] == "ready" and ready["page_count"] >= 1
    downloaded = client.get(f"/api/v2/orgs/{org}/reports/{report['id']}/pdf")
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"] == "application/pdf"
    assert downloaded.headers["content-disposition"] == 'attachment; filename="rapport-preuves-A-1.pdf"'
    assert downloaded.headers["cache-control"] == "no-store"
    assert downloaded.content.startswith(b"%PDF-")
    content = pdf_text(downloaded.content)
    assert "Rapport de preuves · Candidat·e A-1" in content
    assert "Classement par couverture documentaire. Il n'évalue pas la compétence réelle. La décision appartient au recruteur." in content
    assert "Aucune action automatique : ni rejet, ni acceptation, ni e-mail au candidat." in content
    counts = detail["counts"]
    assert f"{counts['required_documented']}/{counts['required_total']} requis · {counts['preferred_documented']}/{counts['preferred_total']} souhaités · {counts['needs_review']} à interpréter" in content
    # Every quote and offset is reproduced exactly.
    for comparison in detail["comparisons"]:
        assert normalized(comparison["requirement_text"]) in content
        for evidence in comparison["job_evidence"]:
            assert f"car. {evidence['start']}–{evidence['end']}" in content
            assert normalized(evidence["quote"]) in content
            assert detail["job_source_text"][evidence["start"]:evidence["end"]] == evidence["quote"]
        for evidence in comparison["candidate_evidence"]:
            assert evidence["field"] in content
            quote = evidence["excerpt"]["quote"] if evidence.get("excerpt") else evidence["quote"]
            assert normalized(quote) in content
    for marker in IDENTITY_MARKERS:
        assert marker not in content
    for word in ("score", "%", "recommand", "rang"):
        assert word not in content.lower()
    metadata = pymupdf.open("pdf", downloaded.content).metadata
    assert metadata["title"] == "Rapport de preuves · Candidat·e A-1"
    assert metadata["author"] == ""

    # Stored sealed: the PDF is not readable in the database.
    [(stored,)] = sql(v2_env, "SELECT pdf_enc FROM evidence_reports")
    assert not bytes(stored).startswith(b"%PDF") and b"Candidat" not in bytes(stored)
    assert [row[0] for row in sql(v2_env, "SELECT action FROM audit_log WHERE action LIKE 'report.%' ORDER BY id")] == ["report.requested", "report.downloaded"]

    # After a reasoned reveal, a new report carries the name (only the name); English labels on request.
    unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/reveal", {"reason": "interview_scheduled", "note": "Entretien fictif"})
    english = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/reports", {"locale": "en"}).json()
    assert english["include_identity"] is True
    run_worker(v2_env)
    named = client.get(f"/api/v2/orgs/{org}/reports/{english['id']}/pdf")
    assert named.headers["content-disposition"] == 'attachment; filename="evidence-report-A-1.pdf"'
    named_text = pdf_text(named.content)
    assert "Identity revealed before the request: Imported Person 1" in named_text
    assert "imported1@example.com" not in named_text and "+212" not in named_text
    assert "Ordering by documentary coverage. It does not assess actual competence." in named_text
    assert "Imported Person" not in pymupdf.open("pdf", named.content).metadata["title"]
    assert [item["id"] for item in client.get(f"/api/v2/orgs/{org}/matches/{match_id}/reports").json()] == [english["id"], report["id"]]

    # A report whose comparison changed before rendering fails explicitly instead of showing stale evidence.
    stale = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[2]}/reports", {}).json()
    requirements = client.get(f"/api/v2/orgs/{org}/jobs/{job}").json()["requirements"]
    unsafe(client, "PUT", f"/api/v2/orgs/{org}/jobs/{job}/requirements", {"requirements": requirements[:2]})
    with Session(create_engine(v2_env)) as session:
        from app.storage import reports as report_store

        assert report_store.render_next(session, master_key()) is True
    failed = client.get(f"/api/v2/orgs/{org}/reports/{stale['id']}").json()
    assert (failed["status"], failed["error_code"]) == ("failed", "match_changed")
    pending = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[2]}/reports", {})
    assert (pending.status_code, pending.json()["detail"]["code"]) == (409, "match_pending")

    # Design §5.4: reports are deleted 30 days after the request.
    engine = create_engine(v2_env)
    with Session(engine) as session:
        assert run_once(session, now=utcnow() + timedelta(days=29))["expired_reports"] == 0
        assert run_once(session, now=utcnow() + timedelta(days=31))["expired_reports"] == 3
    engine.dispose()
    assert login(client, "evidence@example.com").status_code == 200  # A fresh session token after the simulated clock.
    assert client.get(f"/api/v2/orgs/{org}/reports/{report['id']}").status_code == 404


def test_guided_review_pauses_at_the_real_interrupt_survives_a_restart_and_needs_an_acknowledgment(ranked, v2_env):
    client, org, job, alias = ranked
    match_id = alias[1]
    assert client.get(f"/api/v2/orgs/{org}/matches/{match_id}/workflow").json() == {"run": None}
    started = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow")
    assert started.status_code == 201, started.text
    run = started.json()
    assert (run["status"], run["current_node"], run["human_review_status"]) == ("waiting_for_review", "human_review", "required")
    assert [step["status"] for step in run["steps"]] == ["completed"] * 5 + ["waiting_for_review", "pending"]
    assert run["acknowledged_at"] is None
    again = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "workflow_in_progress")

    # The checkpoints are sealed in PostgreSQL; nothing of the CV is readable there.
    [(state,)] = sql(v2_env, "SELECT state_enc FROM workflow_runs")
    for marker in (b"Python", b"Computer Science", b"checkpoints", b"request"):
        assert marker not in bytes(state)
    # A real LangGraph interrupt, rebuilt from the database alone (as after a restart).
    engine = create_engine(v2_env)
    with Session(engine) as session:
        row = session.get(WorkflowRun, uuid.UUID(run["id"]))
        saver = DurableSaver.from_snapshot(workflows.read(session, master_key(), row)["checkpoints"])
        paused = make_graph(saver).get_state({"configurable": {"thread_id": run["id"]}})
        assert paused.next == ("human_review",)
        assert paused.tasks[0].interrupts and paused.tasks[0].interrupts[0].value["review_required"] is True
    engine.dispose()

    # A new application process (fresh client, fresh graph objects) resumes from PostgreSQL.
    with new_v2_client() as restarted:
        assert login(restarted, "evidence@example.com").status_code == 200
        refused = unsafe(restarted, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow/resume", {"acknowledged": False})
        assert refused.status_code == 422
        resumed = unsafe(restarted, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow/resume", {"acknowledged": True})
        assert resumed.status_code == 200, resumed.text
        done = resumed.json()
        assert (done["status"], done["human_review_status"]) == ("completed", "acknowledged")
        assert [step["status"] for step in done["steps"]] == ["completed"] * 7
        assert done["acknowledged_by_email"] == "evidence@example.com" and done["acknowledged_at"]
        repeat = unsafe(restarted, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow/resume", {"acknowledged": True})
        assert (repeat.status_code, repeat.json()["detail"]["code"]) == (409, "workflow_not_waiting")
    # Once finished, the checkpoints and the document snapshot are dropped.
    engine = create_engine(v2_env)
    with Session(engine) as session:
        row = session.get(WorkflowRun, uuid.UUID(run["id"]))
        assert workflows.read(session, master_key(), row)["checkpoints"] is None
    engine.dispose()
    assert [row[0] for row in sql(v2_env, "SELECT action FROM audit_log WHERE action LIKE 'workflow.%' ORDER BY id")] == ["workflow.started", "workflow.acknowledged"]

    # The acknowledgment appears in the next report's review status.
    report = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/reports", {"locale": "fr"}).json()
    run_worker(v2_env)
    content = pdf_text(client.get(f"/api/v2/orgs/{org}/reports/{report['id']}/pdf").content)
    assert "Revue guidée des preuves (LangGraph) : accusée le" in content
    cancel_done = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{match_id}/workflow/cancel")
    assert (cancel_done.status_code, cancel_done.json()["detail"]["code"]) == (409, "workflow_completed")


def test_a_review_becomes_stale_when_criteria_change_and_can_be_cancelled(ranked, v2_env):
    client, org, job, alias = ranked
    assert unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[2]}/workflow").status_code == 201
    cancelled = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[2]}/workflow/cancel")
    assert cancelled.json()["status"] == "cancelled"
    assert [step["status"] for step in cancelled.json()["steps"]][-2:] == ["cancelled", "cancelled"]

    assert unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[1]}/workflow").status_code == 201
    requirements = client.get(f"/api/v2/orgs/{org}/jobs/{job}").json()["requirements"]
    unsafe(client, "PUT", f"/api/v2/orgs/{org}/jobs/{job}/requirements", {"requirements": requirements[:3]})
    unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs/{job}/confirm")
    run_worker(v2_env)
    stale = unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[1]}/workflow/resume", {"acknowledged": True})
    assert (stale.status_code, stale.json()["detail"]["code"]) == (409, "workflow_stale")
    view = client.get(f"/api/v2/orgs/{org}/matches/{alias[1]}/workflow").json()["run"]
    assert (view["status"], view["acknowledged_at"]) == ("stale", None)
    assert view["errors"] == [{"code": "workflow_stale", "node": "human_review"}]
    # A new review of the current comparison can start.
    assert unsafe(client, "POST", f"/api/v2/orgs/{org}/matches/{alias[1]}/workflow").json()["status"] == "waiting_for_review"
