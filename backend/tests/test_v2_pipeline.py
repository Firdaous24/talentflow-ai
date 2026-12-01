"""Recruiter pipeline (phase 9): configurable stages, explicit moves recorded with their
author and time, no action toward the candidate (not even from « Décision »), and the
same visibility rule as the ranking."""

import pytest
from conftest import SYNTHETIC_CVS, make_pdf, new_v2_client
from sqlalchemy import create_engine, text
from v2_helpers import fictional_cv, import_files, recruiter_job, run_worker, sign_up, unsafe, upload_cv

from app.auth import mailer

SKILLS = {1: ["Python", "Docker", "FastAPI"], 2: ["Python"], 3: ["Docker", "Kubernetes"]}


def sql(url: str, statement: str, **params):
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return connection.execute(text(statement), params).all()
    finally:
        engine.dispose()


@pytest.fixture
def board(v2_client, v2_env):
    """A recruiter's offer with three confirmed imported profiles, all computed."""
    org, job = recruiter_job(v2_client, "pipeline@example.com")
    import_files(v2_client, org, job, [make_pdf(fictional_cv(number, SKILLS[number])) for number in SKILLS])
    run_worker(v2_env)
    for item in v2_client.get(f"/api/v2/orgs/{org}/jobs/{job}/review-queue").json():
        assert unsafe(v2_client, "POST", f"/api/v2/orgs/{org}/profiles/{item['profile_id']}/confirm", {"warnings_acknowledged": True}).status_code == 201
    run_worker(v2_env)
    return v2_client, org, job


def columns(client, org, job) -> dict[str, list[int]]:
    pipeline = client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()
    return {column["stage"]["name"] or column["stage"]["key"]: [card["alias"] for card in column["cards"]] for column in pipeline["columns"]}


def stage_ids(client, org) -> dict[str, str]:
    return {stage["name"] or stage["key"]: stage["id"] for stage in client.get(f"/api/v2/orgs/{org}/pipeline-stages").json()}


def move(client, org, match_id, from_stage, to_stage):
    return unsafe(client, "PATCH", f"/api/v2/orgs/{org}/matches/{match_id}/stage", {"from_stage_id": from_stage, "to_stage_id": to_stage})


def test_organizations_start_with_default_stages_and_matches_enter_the_first_one(board, v2_env):
    client, org, job = board
    stages = client.get(f"/api/v2/orgs/{org}/pipeline-stages").json()
    assert [(stage["key"], stage["name"], stage["position"]) for stage in stages] == [("new", None, 1), ("shortlisted", None, 2), ("interview", None, 3), ("decision", None, 4)]
    pipeline = client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()
    assert pipeline["notice"] == "moves_are_explicit_no_automatic_action"
    assert pipeline["card_order"] == "time_in_stage_not_meaningful"
    assert columns(client, org, job) == {"new": [1, 2, 3], "shortlisted": [], "interview": [], "decision": []}
    card = pipeline["columns"][0]["cards"][0]
    assert set(card) == {"match_id", "alias", "source", "status", "counts", "identity_revealed", "stage_changed_at"}
    for marker in ("Imported Person", "@example.com", "+212", "Fictional College", "score", "rank"):
        assert marker not in str(pipeline)
    # Entering the pipeline is not a move: no event, no author.
    history = client.get(f"/api/v2/orgs/{org}/matches/{card['match_id']}/history").json()
    assert history["events"] == []
    assert sql(v2_env, "SELECT count(*) FROM pipeline_events") == [(0,)]


def test_every_move_is_explicit_recorded_with_its_author_and_time_and_sends_nothing(board, v2_env):
    client, org, job = board
    stages = stage_ids(client, org)
    card = client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()["columns"][0]["cards"][1]
    mails_before = len(mailer.outbox)

    moved = move(client, org, card["match_id"], stages["new"], stages["interview"])
    assert moved.status_code == 200, moved.text
    event = moved.json()["event"]
    assert event["actor_email"] == "pipeline@example.com"
    assert (event["from_stage"], event["to_stage"]) == ({"key": "new", "name": None}, {"key": "interview", "name": None})
    assert moved.json()["card"]["counts"] == card["counts"]  # A move changes nothing else.
    decided = move(client, org, card["match_id"], stages["interview"], stages["decision"])
    assert decided.status_code == 200
    assert columns(client, org, job) == {"new": [1, 3], "shortlisted": [], "interview": [], "decision": [2]}

    # « Décision » triggers nothing: no e-mail, no status, no message for anyone.
    assert len(mailer.outbox) == mails_before
    history = client.get(f"/api/v2/orgs/{org}/matches/{card['match_id']}/history").json()
    assert [(item["from_stage"]["key"], item["to_stage"]["key"], item["actor_email"]) for item in history["events"]] == [
        ("interview", "decision", "pipeline@example.com"), ("new", "interview", "pipeline@example.com"),
    ]
    assert all(item["at"] for item in history["events"])
    audit = sql(v2_env, "SELECT actor_ref, details FROM audit_log WHERE action = 'pipeline.moved' ORDER BY id")
    assert len(audit) == 2
    assert all(actor and "@" not in actor for actor, _ in audit)
    assert audit[0][1] == {"from_stage": stages["new"], "to_stage": stages["interview"]}

    # The person must see the current stage: a stale view, a no-op or a foreign stage is refused.
    stale = move(client, org, card["match_id"], stages["new"], stages["shortlisted"])
    assert (stale.status_code, stale.json()["detail"]["code"]) == (409, "stage_conflict")
    same = move(client, org, card["match_id"], stages["decision"], stages["decision"])
    assert (same.status_code, same.json()["detail"]["code"]) == (409, "stage_unchanged")
    with new_v2_client() as other:
        foreign_org, _ = recruiter_job(other, "other-pipeline@example.com", "Other Org")
        foreign_stage = stage_ids(other, foreign_org)["new"]
    foreign = move(client, org, card["match_id"], stages["decision"], foreign_stage)
    assert foreign.status_code == 404
    assert len(sql(v2_env, "SELECT id FROM pipeline_events")) == 2


def test_stages_are_configurable_and_never_move_anyone_on_their_own(board, v2_env):
    client, org, job = board
    stages = stage_ids(client, org)
    created = unsafe(client, "POST", f"/api/v2/orgs/{org}/pipeline-stages", {"name": "  Test   technique "})
    assert created.status_code == 201
    assert (created.json()["name"], created.json()["position"], created.json()["key"]) == ("Test technique", 5, None)
    duplicate = unsafe(client, "POST", f"/api/v2/orgs/{org}/pipeline-stages", {"name": "test TECHNIQUE"})
    assert (duplicate.status_code, duplicate.json()["detail"]["code"]) == (409, "stage_exists")
    assert unsafe(client, "POST", f"/api/v2/orgs/{org}/pipeline-stages", {"name": ""}).status_code == 422

    # Reorder: the new stage becomes second.
    reordered = unsafe(client, "PATCH", f"/api/v2/orgs/{org}/pipeline-stages/{created.json()['id']}", {"position": 2})
    assert reordered.json()["position"] == 2
    assert list(stage_ids(client, org)) == ["new", "Test technique", "shortlisted", "interview", "decision"]

    # A renamed stage keeps its label in the history as it was at the time of the move.
    card = client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()["columns"][0]["cards"][0]
    assert move(client, org, card["match_id"], stages["new"], stages["shortlisted"]).status_code == 200
    renamed = unsafe(client, "PATCH", f"/api/v2/orgs/{org}/pipeline-stages/{stages['shortlisted']}", {"name": "Présélection RH"})
    assert (renamed.json()["key"], renamed.json()["name"], renamed.json()["match_count"]) == ("shortlisted", "Présélection RH", 1)
    [event] = client.get(f"/api/v2/orgs/{org}/matches/{card['match_id']}/history").json()["events"]
    assert event["to_stage"] == {"key": "shortlisted", "name": None}

    # A stage that holds a candidate cannot be deleted: nobody is moved automatically.
    refused = unsafe(client, "DELETE", f"/api/v2/orgs/{org}/pipeline-stages/{stages['shortlisted']}")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "stage_not_empty")
    assert columns(client, org, job)["Présélection RH"] == [1]
    assert unsafe(client, "DELETE", f"/api/v2/orgs/{org}/pipeline-stages/{stages['interview']}").status_code == 204
    assert list(stage_ids(client, org)) == ["new", "Test technique", "Présélection RH", "decision"]
    assert [stage["position"] for stage in client.get(f"/api/v2/orgs/{org}/pipeline-stages").json()] == [1, 2, 3, 4]
    assert [row[0] for row in sql(v2_env, "SELECT action FROM audit_log WHERE action LIKE 'pipeline.stage%' ORDER BY id")] == [
        "pipeline.stage_created", "pipeline.stage_updated", "pipeline.stage_updated", "pipeline.stage_deleted",
    ]
    # Limits: at most 12 stages, at least one.
    for number in range(8):
        assert unsafe(client, "POST", f"/api/v2/orgs/{org}/pipeline-stages", {"name": f"Étape {number}"}).status_code == 201
    over = unsafe(client, "POST", f"/api/v2/orgs/{org}/pipeline-stages", {"name": "Une de trop"})
    assert (over.status_code, over.json()["detail"]["code"]) == (409, "stage_limit")
    with new_v2_client() as other:
        lone_org, _ = recruiter_job(other, "lone@example.com", "Lone Org", confirm=False)
        lone = stage_ids(other, lone_org)
        for key in ("new", "shortlisted", "interview"):
            assert unsafe(other, "DELETE", f"/api/v2/orgs/{lone_org}/pipeline-stages/{lone[key]}").status_code == 204
        last = unsafe(other, "DELETE", f"/api/v2/orgs/{lone_org}/pipeline-stages/{lone['decision']}")
        assert (last.status_code, last.json()["detail"]["code"]) == (409, "last_stage")


def test_a_candidate_who_withdraws_visibility_leaves_the_board_at_once(v2_client, v2_env):
    client = v2_client
    org, job = recruiter_job(client, "board-consent@example.com")
    assert unsafe(client, "PATCH", f"/api/v2/orgs/{org}/jobs/{job}", {"status": "open", "visibility": "public"}).status_code == 200
    stages = stage_ids(client, org)
    with new_v2_client() as candidate:
        sign_up(candidate, "board-applicant@example.com", "candidate")
        version = upload_cv(candidate, make_pdf(SYNTHETIC_CVS[0]["text"])).json()
        unsafe(candidate, "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
        unsafe(candidate, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
        assert unsafe(candidate, "POST", "/api/v2/me/applications", {"job_id": job}).status_code == 201
        run_worker(v2_env)
        [card] = client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()["columns"][0]["cards"]
        mails_before = len(mailer.outbox)
        assert move(client, org, card["match_id"], stages["new"], stages["decision"]).status_code == 200
        # The candidate's own view shows no stage and received nothing.
        applications = candidate.get("/api/v2/me/applications").json()
        assert "decision" not in str(applications).lower() and "stage" not in str(applications)
        assert len(mailer.outbox) == mails_before

        unsafe(candidate, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": False})
        assert all(column["cards"] == [] for column in client.get(f"/api/v2/orgs/{org}/jobs/{job}/pipeline").json()["columns"])
        assert client.get(f"/api/v2/orgs/{org}/pipeline-stages").json()[3]["match_count"] == 0
        assert move(client, org, card["match_id"], stages["decision"], stages["new"]).status_code == 404
        assert client.get(f"/api/v2/orgs/{org}/matches/{card['match_id']}/history").status_code == 404
        # The stage looks empty to the recruiter, so it can be deleted; the hidden match waits, unseen.
        assert unsafe(client, "DELETE", f"/api/v2/orgs/{org}/pipeline-stages/{stages['decision']}").status_code == 204
        unsafe(candidate, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
        assert columns(client, org, job) == {"new": [1], "shortlisted": [], "interview": []}
        assert len(client.get(f"/api/v2/orgs/{org}/matches/{card['match_id']}/history").json()["events"]) == 1
