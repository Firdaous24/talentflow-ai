"""In-app notifications (phase 10): nothing is created without the explicit, revocable
`notifications` opt-in; withdrawing it stops them at once; nothing is ever e-mailed; a
recruiter sees an application notification only while the candidate is visible."""

from datetime import timedelta

from conftest import make_pdf, new_v2_client
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from v2_helpers import (
    PASSWORD,
    consent,
    login,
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
from app.db.models import utcnow
from app.worker import run_once

PLATFORM = "Platform Engineer\nRequired qualifications:\n- Docker\nPreferred qualifications:\n- Kubernetes\n"
STRONG = ["Python", "Docker", "FastAPI"]
VERIFICATION_SUBJECTS = {"Confirmez votre adresse e-mail"}


def sql(url: str, statement: str, **params):
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            return connection.execute(text(statement), params).all()
    finally:
        engine.dispose()


def items(client) -> list[dict]:
    response = client.get("/api/v2/me/notifications")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def discovered(recruiter, org: str, job: str) -> list[dict]:
    return [entry for group in recruiter.get(f"/api/v2/orgs/{org}/jobs/{job}/discovery").json()["groups"] for entry in group["entries"]]


def test_nothing_is_created_without_the_opt_in_and_nothing_is_ever_e_mailed(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as applicant, new_v2_client() as found:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        registered_candidate(applicant, 1, STRONG)
        registered_candidate(found, 2, ["Python"])
        publish(recruiter, org, backend)  # Published after both candidates joined.
        run_worker(v2_env)
        assert unsafe(applicant, "POST", "/api/v2/me/applications", {"job_id": backend}).status_code == 201
        [entry] = discovered(recruiter, org, backend)
        assert unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/discovery/{entry['coverage_id']}/add").status_code == 201
        run_worker(v2_env)
        for client in (recruiter, applicant, found):
            assert client.get("/api/v2/me/notifications").json() == {"enabled": False, "unread": 0, "items": []}
        assert sql(v2_env, "SELECT count(*) FROM notifications") == [(0,)]
        # The only e-mails are the sign-up confirmations, through the mailer (Mailpit in Compose).
        assert {mail.subject for mail in mailer.outbox} == VERIFICATION_SUBJECTS


def test_candidates_who_opted_in_hear_once_about_offers_published_after_their_opt_in(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)  # Before the opt-in: never announced.
        registered_candidate(candidate, 1, STRONG, visible=False, notify=True)
        platform = open_offer(recruiter, org, PLATFORM)  # After the opt-in.
        run_worker(v2_env)
        body = candidate.get("/api/v2/me/notifications").json()
        assert (body["enabled"], body["unread"]) == (True, 1)
        [item] = body["items"]
        assert (item["kind"], item["job_id"], item["job_title"], item["organization"], item["still_public"]) == ("offer_published", platform, "Platform Engineer", "Hiring Org", True)
        recommended = {entry["job_id"]: entry["counts"] for group in candidate.get("/api/v2/me/recommendations").json()["groups"] for entry in group["entries"]}
        assert item["counts"] == recommended[platform]  # The recommendation's own counts, never a percentage.
        assert item["read_at"] is None and item["alias"] is None

        # A recomputation (new confirmed CV version) never announces the offer again.
        version = upload_cv(candidate, make_pdf(registered_cv(1, ["Docker"]))).json()
        unsafe(candidate, "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
        run_worker(v2_env)
        assert len(items(candidate)) == 1

        assert unsafe(candidate, "POST", f"/api/v2/me/notifications/{item['id']}/read").status_code == 204
        body = candidate.get("/api/v2/me/notifications").json()
        assert body["unread"] == 0 and body["items"][0]["read_at"] is not None
        # An offer that stops being public stays in the list, without counts.
        publish(recruiter, org, platform, public=False)
        [closed] = items(candidate)
        assert (closed["still_public"], closed["counts"]) == (False, None)
        assert unsafe(candidate, "DELETE", f"/api/v2/me/notifications/{item['id']}").status_code == 204
        assert items(candidate) == []
        assert [row[0]["purpose"] for row in sql(v2_env, "SELECT details FROM audit_log WHERE action = 'consent.granted'")] == ["notifications"]


def test_withdrawing_the_opt_in_stops_notifications_at_once(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as first, new_v2_client() as second:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        consent(recruiter, "notifications")
        publish(recruiter, org, backend)
        registered_candidate(first, 1, STRONG, notify=True)
        registered_candidate(second, 2, ["Python"])
        consent(first, "notifications", False)
        open_offer(recruiter, org, PLATFORM)
        run_worker(v2_env)
        assert first.get("/api/v2/me/notifications").json() == {"enabled": False, "unread": 0, "items": []}
        consent(recruiter, "notifications", False)
        assert unsafe(first, "POST", "/api/v2/me/applications", {"job_id": backend}).status_code == 201
        assert items(recruiter) == []
        consent(recruiter, "notifications")
        assert unsafe(second, "POST", "/api/v2/me/applications", {"job_id": backend}).status_code == 201
        [only] = items(recruiter)
        assert (only["kind"], only["job_title"]) == ("application_received", "Backend Developer")
        assert sql(v2_env, "SELECT count(*) FROM notifications") == [(1,)]


def test_application_notifications_follow_the_candidates_visibility(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate, new_v2_client() as colleague:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        consent(recruiter, "notifications")
        publish(recruiter, org, backend)
        registered_candidate(candidate, 1, STRONG)
        application = unsafe(candidate, "POST", "/api/v2/me/applications", {"job_id": backend}).json()
        body = recruiter.get("/api/v2/me/notifications").json()
        assert body["unread"] == 1
        [item] = body["items"]
        assert (item["kind"], item["alias"], item["match_id"], item["job_id"]) == ("application_received", 1, application["id"], backend)
        for marker in ("Registered Person", "registered1@example.com"):
            assert marker not in str(body), marker
        # Hidden, not deleted, while the candidate is not visible; back when they are.
        consent(candidate, "recruiter_visibility", False)
        assert recruiter.get("/api/v2/me/notifications").json() == {"enabled": True, "unread": 0, "items": []}
        assert sql(v2_env, "SELECT count(*) FROM notifications") == [(1,)]
        consent(candidate, "recruiter_visibility")
        assert len(items(recruiter)) == 1
        # Another account never sees it.
        sign_up(colleague, "colleague@example.com", "recruiter")
        consent(colleague, "notifications")
        assert items(colleague) == []
        # Withdrawing the application deletes it.
        assert unsafe(candidate, "DELETE", f"/api/v2/me/applications/{application['id']}").status_code == 204
        assert items(recruiter) == [] and sql(v2_env, "SELECT count(*) FROM notifications") == [(0,)]


def test_profile_added_read_all_export_retention_and_account_deletion(v2_env):
    with new_v2_client() as recruiter, new_v2_client() as candidate:
        org, backend = recruiter_job(recruiter, "recruiter@example.com", "Hiring Org")
        publish(recruiter, org, backend)
        registered_candidate(candidate, 1, STRONG, notify=True)
        platform = open_offer(recruiter, org, PLATFORM)
        run_worker(v2_env)
        entry = next(entry for entry in discovered(recruiter, org, backend))
        added = unsafe(recruiter, "POST", f"/api/v2/orgs/{org}/discovery/{entry['coverage_id']}/add").json()
        notified = items(candidate)
        assert [(item["kind"], item["job_id"]) for item in notified] == [("profile_added", backend), ("offer_published", platform)]
        assert (notified[0]["organization"], notified[0]["job_title"], notified[0]["match_id"]) == ("Hiring Org", "Backend Developer", added["match_id"])
        assert unsafe(candidate, "POST", "/api/v2/me/notifications/read-all").status_code == 204
        assert candidate.get("/api/v2/me/notifications").json()["unread"] == 0

        exported = candidate.get("/api/v2/me/export").json()
        assert sorted(item["kind"] for item in exported["notifications"]) == ["offer_published", "profile_added"]
        assert [item["source"] for item in exported["applications"]] == ["discovery"]

        # Retention: 90 days after creation, then nothing is left.
        engine = create_engine(v2_env)
        with Session(engine) as session:
            assert run_once(session, now=utcnow() + timedelta(days=89))["notifications"] == 0
            assert run_once(session, now=utcnow() + timedelta(days=91))["notifications"] == 2
        engine.dispose()
        assert login(candidate, "registered1@example.com").status_code == 200  # The simulated clock also expired the session.
        assert login(recruiter, "recruiter@example.com").status_code == 200
        assert items(candidate) == []
        assert unsafe(candidate, "DELETE", "/api/v2/me/notifications").status_code == 204

        # Deleting the account deletes its notifications (and everything else).
        open_offer(recruiter, org, PLATFORM.replace("Platform", "Cloud"))
        run_worker(v2_env)
        assert len(items(candidate)) == 1
        assert unsafe(candidate, "DELETE", "/api/v2/me", {"password": PASSWORD}).status_code == 204
        assert sql(v2_env, "SELECT count(*) FROM notifications") == [(0,)]


def test_every_role_can_opt_in_to_notifications_and_only_candidates_to_visibility(v2_env):
    with new_v2_client() as recruiter:
        sign_up(recruiter, "recruiter@example.com", "recruiter")
        consent(recruiter, "notifications")
        purposes = {item["purpose"]: item["granted"] for item in recruiter.get("/api/v2/me/consents").json()["consents"]}
        assert purposes["notifications"] is True and purposes["marketing"] is False
        refused = unsafe(recruiter, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
        assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "forbidden_role")
        consent(recruiter, "notifications", False)
        assert recruiter.get("/api/v2/me/notifications").json()["enabled"] is False
