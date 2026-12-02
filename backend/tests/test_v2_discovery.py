"""Recommendations and discovery (phase 10).

- A recommendation is an open, public offer with the candidate's documentary coverage,
  ordered by what it leaves uncovered (so long offers are not favoured), with its counts
  and evidence: never a proportion.
- Discovery shows an organization only registered candidates who opted in to recruiter
  visibility, anonymous; withdrawing the consent removes them at once.
- Adding a discovered profile is an explicit, audited request; the candidate can leave,
  and the offer's discovery then never proposes them again unless they apply.
"""

import json

from conftest import make_pdf, new_v2_client
from sqlalchemy import create_engine, text
from v2_helpers import (
    consent,
    fictional_cv,
    import_files,
    open_offer,
    publish,
    recruiter_job,
    registered_candidate,
    registered_cv,
    run_worker,
    sign_up,
    unsafe,
    upload_cv,
)

from app.auth import mailer

MARKERS = ["Registered Person", "@example.com", "+212", "Fictional College", "2019", "2022"]
# For a CV with Python, Docker and FastAPI: JOB_TEXT documents 2/3 required, 1/2 preferred, 1 to interpret,
# so it leaves 1 required and 1 preferred criterion uncovered.
PLATFORM = "Platform Engineer\nRequired qualifications:\n- Docker\nPreferred qualifications:\n- Kubernetes\n"  # 1/1 required: nothing required left uncovered.
TWIN = "Backend Engineer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\n"
STRONG = ["Python", "Docker", "FastAPI"]


def sql(url: str, statement: str, **params):
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return connection.execute(text(statement), params).all()
    finally:
        engine.dispose()


def shape(groups: list[dict], label: str = "title") -> list:
    """Discovery groups: the ranking's key (documented counts)."""
    return [((group["required_documented"], group["preferred_documented"], group["needs_review"]), [entry[label] for entry in group["entries"]]) for group in groups]


def gaps(groups: list[dict]) -> list:
    """Recommendation groups: what each offer leaves uncovered (required, preferred), then to interpret."""
    return [((group["required_missing"], group["preferred_missing"], group["needs_review"]), [entry["title"] for entry in group["entries"]]) for group in groups]


def discovery_entries(client, org: str, job: str) -> list[dict]:
    response = client.get(f"/api/v2/orgs/{org}/jobs/{job}/discovery")
    assert response.status_code == 200, response.text
    return [entry for group in response.json()["groups"] for entry in group["entries"]]


def test_recommendations_order_public_offers_by_uncovered_criteria_never_by_proportion(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)
        platform = open_offer(recruiter, org, PLATFORM)
        twin = open_offer(recruiter, org, TWIN)
        private = open_offer(recruiter, org, TWIN, public=False)  # Open but private: never recommended.
        registered_candidate(candidate, 1, STRONG, visible=False)
        waiting = candidate.get("/api/v2/me/recommendations").json()
        assert (waiting["cv_status"], waiting["public_offers"], waiting["pending"], waiting["groups"]) == ("confirmed", 3, 3, [])

        run_worker(v2_env)
        response = candidate.get("/api/v2/me/recommendations")
        body = response.json()
        assert (body["pending"], body["cv_version"]["number"], body["newer_version_to_confirm"]) == (0, 1, False)
        assert body["sort_key"] == "required_missing_asc,preferred_missing_asc,needs_review_asc"
        assert body["notice"] == "documentary_coverage_not_an_evaluation"
        # 1/1 required comes before 2/3: what is left uncovered decides, so long offers are not favoured. Ties: publication order.
        assert gaps(body["groups"]) == [((0, 1, 0), ["Platform Engineer"]), ((1, 1, 1), ["Backend Developer", "Backend Engineer"])]
        assert [entry["job_id"] for group in body["groups"] for entry in group["entries"]] == [platform, backend, twin]
        assert all(group["tie_order"] == "publication_not_meaningful" for group in body["groups"])
        top = body["groups"][1]["entries"][0]
        assert top["counts"] == {"required_documented": 2, "required_total": 3, "preferred_documented": 1, "preferred_total": 2, "needs_review": 1}
        assert body["groups"][0]["entries"][0]["counts"] == {"required_documented": 1, "required_total": 1, "preferred_documented": 0, "preferred_total": 1, "needs_review": 0}
        assert (top["organization"], top["application"]) == ("Hiring Org", None)
        assert "%" not in response.text and not any(word in response.text.lower() for word in ("score", "percent", "match_rate"))

        # The recommendation opens on its evidence, criterion by criterion, with the same counts.
        detail = candidate.get(f"/api/v2/me/recommendations/{backend}")
        assert detail.status_code == 200, detail.text
        report = detail.json()
        assert (report["counts"]["required_documented"], report["counts"]["required_total"], report["counts"]["needs_review"]) == (2, 3, 1)
        assert (report["method"], report["notice"], report["application"]) == ("qualification-document-checklist-v1", "documentary_coverage_not_an_evaluation", None)
        documented = [item for item in report["comparisons"] if item["status"] == "documented"]
        assert {item["requirement_text"] for item in documented} >= {"Python", "Docker", "FastAPI"}
        assert all(item["candidate_evidence"] for item in documented)
        for item in report["comparisons"]:
            for evidence in item["job_evidence"]:
                assert report["source_text"][evidence["start"]:evidence["end"]] == evidence["quote"]  # Exact code-point offsets.
        listed = {gap["requirement_text"]: (gap["status"], gap["kind"]) for gap in report["gaps"]}
        assert listed["Kubernetes"] == ("not_documented", "add_if_true")
        assert listed["Fluent English"] == ("needs_review", "interpretation")
        for marker in ("Registered Person", "registered1@example.com", "+212", "Fictional College"):
            assert marker not in detail.text, marker
        assert candidate.get(f"/api/v2/me/recommendations/{private}").status_code == 404
        unknown = candidate.get(f"/api/v2/me/recommendations/{org}")
        assert (unknown.status_code, unknown.json()["detail"]["code"]) == (404, "not_found")
        # Closing an offer takes it out at once, before any worker pass.
        assert unsafe(recruiter, "PATCH", f"/api/v2/orgs/{org}/jobs/{twin}", {"status": "closed", "visibility": "private"}).status_code == 200
        after = candidate.get("/api/v2/me/recommendations").json()
        assert gaps(after["groups"]) == [((0, 1, 0), ["Platform Engineer"]), ((1, 1, 1), ["Backend Developer"])]


def test_recommendations_wait_for_a_confirmed_cv_and_follow_the_latest_confirmed_version(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)
        sign_up(candidate, "registered1@example.com", "candidate")
        assert candidate.get("/api/v2/me/recommendations").json() | {"groups": None} == {
            "notice": "documentary_coverage_not_an_evaluation", "sort_key": "required_missing_asc,preferred_missing_asc,needs_review_asc",
            "cv_status": "missing", "cv_version": None, "newer_version_to_confirm": False, "public_offers": 1, "pending": 0, "groups": None,
        }
        assert candidate.get(f"/api/v2/me/recommendations/{backend}").json()["detail"]["code"] == "cv_missing"
        first = upload_cv(candidate, make_pdf(registered_cv(1, ["Python"]))).json()
        assert candidate.get("/api/v2/me/recommendations").json()["cv_status"] == "to_review"
        assert candidate.get(f"/api/v2/me/recommendations/{backend}").json()["detail"]["code"] == "cv_review_required"
        unsafe(candidate, "POST", f"/api/v2/me/cv/versions/{first['id']}/confirm", {"warnings_acknowledged": True})
        pending = candidate.get(f"/api/v2/me/recommendations/{backend}")
        assert (pending.status_code, pending.json()["detail"]["code"]) == (409, "coverage_pending")
        run_worker(v2_env)
        assert gaps(candidate.get("/api/v2/me/recommendations").json()["groups"]) == [((2, 2, 1), ["Backend Developer"])]

        # A new, unconfirmed version changes nothing yet, and the candidate is told so.
        second = upload_cv(candidate, make_pdf(registered_cv(1, STRONG))).json()
        body = candidate.get("/api/v2/me/recommendations").json()
        assert (body["cv_version"]["number"], body["newer_version_to_confirm"], gaps(body["groups"])) == (1, True, [((2, 2, 1), ["Backend Developer"])])
        unsafe(candidate, "POST", f"/api/v2/me/cv/versions/{second['id']}/confirm", {"warnings_acknowledged": True})
        assert candidate.get("/api/v2/me/recommendations").json()["pending"] == 1  # Computed on the old version: recomputed.
        run_worker(v2_env)
        body = candidate.get("/api/v2/me/recommendations").json()
        assert (body["cv_version"]["number"], body["newer_version_to_confirm"], gaps(body["groups"])) == (2, False, [((1, 1, 1), ["Backend Developer"])])


def test_discovery_shows_only_opted_in_candidates_anonymously_and_withdrawal_is_immediate(v2_env):
    clients = [new_v2_client().__enter__() for _ in range(5)]
    recruiter, first, second, third, fourth = clients
    try:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)
        # An imported profile of the organization is in its ranking, never in discovery.
        _, responses = import_files(recruiter, org, backend, [make_pdf(fictional_cv(9, STRONG))])
        assert responses[0].status_code == 202
        run_worker(v2_env)
        [item] = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/review-queue").json()
        unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/profiles/{item['profile_id']}/confirm", {"warnings_acknowledged": True})
        registered_candidate(first, 1, STRONG)  # Visible.
        registered_candidate(second, 2, ["Python"])  # Visible.
        registered_candidate(third, 3, ["Docker", "Kubernetes"], visible=False)  # Not visible.
        registered_candidate(fourth, 4, STRONG, confirm=False)  # Visible, CV not confirmed.
        run_worker(v2_env)

        response = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/discovery")
        assert response.status_code == 200, response.text
        body = response.json()
        assert (body["scope"], body["notice"], body["pending"]) == ("opt_in_candidates_anonymous", "documentary_coverage_not_competence_decision_is_human", 0)
        assert [key for key, _ in shape(body["groups"], "alias")] == [(2, 1, 1), (1, 0, 1)]
        aliases = {entry["alias"] for group in body["groups"] for entry in group["entries"]}
        assert aliases == {1, 2}
        for marker in MARKERS:
            assert marker not in response.text, marker
        assert "%" not in response.text and "score" not in response.text.lower()
        top = body["groups"][0]["entries"][0]
        detail = recruiter.get(f"/api/v2/orgs/{org}/discovery/{top['coverage_id']}")
        assert detail.status_code == 200 and detail.json()["counts"] == top["counts"]
        assert "identity" not in detail.json()
        assert any(item["status"] == "documented" and item["candidate_evidence"] for item in detail.json()["comparisons"])
        for marker in MARKERS:
            assert marker not in detail.text, marker
        # The candidate sees exactly the counts the organization sees.
        assert first.get("/api/v2/me/recommendations").json()["groups"][0]["entries"][0]["counts"] == top["counts"]

        # Granting the consent shows the profile at once, with the next label.
        consent(third, "recruiter_visibility")
        body = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/discovery").json()
        assert [key for key, _ in shape(body["groups"], "alias")] == [(2, 1, 1), (1, 1, 1), (1, 0, 1)]
        assert body["groups"][1]["entries"][0]["alias"] == 3

        # Withdrawing it removes the profile at once: list, evidence and additions.
        consent(first, "recruiter_visibility", False)
        remaining = discovery_entries(recruiter, org, backend)
        assert top["coverage_id"] not in {entry["coverage_id"] for entry in remaining} and len(remaining) == 2
        assert recruiter.get(f"/api/v2/orgs/{org}/discovery/{top['coverage_id']}").status_code == 404
        assert unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/discovery/{top['coverage_id']}/add").status_code == 404
        consent(first, "recruiter_visibility")
        assert top["coverage_id"] in {entry["coverage_id"] for entry in discovery_entries(recruiter, org, backend)}

        # Discovery only covers open, public offers.
        publish(recruiter, org, backend, public=False)
        closed = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/discovery")
        assert (closed.status_code, closed.json()["detail"]["code"]) == (409, "offer_not_public")

        # Comparisons are stored encrypted: nothing of the CVs in clear.
        dump = json.dumps([list(map(str, row)) for row in sql(v2_env, "SELECT * FROM offer_coverages")])
        for marker in ("Registered Person", "Fictional College", "FastAPI"):
            assert marker not in dump, marker
    finally:
        for client in clients:
            client.__exit__(None, None, None)


def test_adding_a_discovered_profile_is_an_explicit_audited_request_the_candidate_can_undo(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)
        registered_candidate(candidate, 1, STRONG)
        run_worker(v2_env)
        mails = len(mailer.outbox)
        [entry] = discovery_entries(recruiter, org, backend)
        added = unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/discovery/{entry['coverage_id']}/add")
        assert added.status_code == 201, added.text
        match = added.json()
        assert (match["alias"], match["source"]) == (1, "discovery")
        assert unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/discovery/{entry['coverage_id']}/add").status_code == 404
        assert discovery_entries(recruiter, org, backend) == []  # Now in the pipeline, not in discovery.
        [(target, details)] = sql(v2_env, "SELECT target_id, details FROM audit_log WHERE action = 'discovery.added'")
        assert (str(target), details) == (match["match_id"], {})  # Never the candidate, the identity or the counts.

        # It enters the first stage anonymously; entering is not a move; the ranking shows its source.
        pipeline = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/pipeline").json()
        assert [card["alias"] for card in pipeline["columns"][0]["cards"]] == [1]
        assert sql(v2_env, "SELECT count(*) FROM pipeline_events") == [(0,)]
        run_worker(v2_env)
        [group] = recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/ranking").json()["groups"]
        assert [(item["alias"], item["source"], item["counts"]) for item in group["entries"]] == [(1, "discovery", entry["counts"])]

        # The candidate sees it, and can leave: the offer's discovery then never proposes them again.
        [application] = candidate.get("/api/v2/me/applications").json()
        assert (application["source"], application["visible_to_recruiters"], application["organization"]) == ("discovery", True, "Hiring Org")
        assert candidate.get("/api/v2/me/recommendations").json()["groups"][0]["entries"][0]["application"] == "discovery"
        assert candidate.get(f"/api/v2/me/recommendations/{backend}").json()["application"]["source"] == "discovery"
        assert unsafe(candidate, "DELETE", f"/api/v2/me/applications/{application['id']}").status_code == 204
        assert recruiter.get(f"/api/v2/orgs/{org}/jobs/{backend}/ranking").json()["groups"] == []
        assert discovery_entries(recruiter, org, backend) == []
        assert sql(v2_env, "SELECT count(*) FROM discovery_opt_outs") == [(1,)]
        # Applying again is the candidate's own choice: it lifts the opt-out.
        assert unsafe(candidate, "POST", "/api/v2/me/applications", {"job_id": backend}).status_code == 201
        assert sql(v2_env, "SELECT count(*) FROM discovery_opt_outs") == [(0,)]
        [mine] = candidate.get("/api/v2/me/applications").json()
        assert mine["source"] == "application"
        assert len(mailer.outbox) == mails  # Nothing was e-mailed to anyone.
