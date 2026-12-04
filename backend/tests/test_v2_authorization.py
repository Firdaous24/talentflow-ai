"""Generated authorization matrix for every /api/v2 operation (design §4.5).

Each operation published in the OpenAPI schema must be classified below; the
matrix is then generated from that table, so a new route without a policy
fails the suite instead of shipping unprotected.

- anonymous (with a valid CSRF token): 401 on everything but the public routes;
- wrong role: 403 `forbidden_role`;
- another organization, another candidate's resource, another account's notification,
  or an unknown identifier: 404, never 403;
- no CSRF token: 403 `csrf_failed` on every unsafe operation, signed in or not.
"""

import uuid

import pytest
from conftest import new_v2_client
from v2_helpers import csrf as csrf_token
from v2_helpers import sign_up, unsafe

from app.api.v2 import PUBLIC_ROUTES
from app.main import app

POLICY = {
    ("GET", "/api/v2/auth/csrf"): "public",
    ("POST", "/api/v2/auth/register"): "public",
    ("POST", "/api/v2/auth/verify-email"): "public",
    ("POST", "/api/v2/auth/verify-email/resend"): "public",
    ("POST", "/api/v2/auth/login"): "public",
    ("POST", "/api/v2/auth/password/forgot"): "public",
    ("POST", "/api/v2/auth/password/reset"): "public",
    ("POST", "/api/v2/auth/logout"): "authenticated",
    # Phase 11: the recruiter second factor, reachable before it is confirmed for the session.
    ("POST", "/api/v2/auth/mfa/setup"): "recruiter",
    ("POST", "/api/v2/auth/mfa/enable"): "recruiter",
    ("POST", "/api/v2/auth/mfa/verify"): "recruiter",
    ("GET", "/api/v2/auth/me"): "authenticated",
    ("PATCH", "/api/v2/me"): "authenticated",
    ("DELETE", "/api/v2/me"): "authenticated",
    ("GET", "/api/v2/me/consents"): "authenticated",
    ("PUT", "/api/v2/me/consents/{purpose}"): "authenticated",
    ("POST", "/api/v2/orgs"): "recruiter",
    ("GET", "/api/v2/orgs"): "recruiter",
    ("GET", "/api/v2/orgs/{organization_id}"): "recruiter:organization",
    ("GET", "/api/v2/orgs/{organization_id}/members"): "recruiter:organization",
    ("GET", "/api/v2/candidate/overview"): "candidate",
    # Phase 7: candidate space. ":owned" routes address one of the caller's own resources.
    ("POST", "/api/v2/me/cv"): "candidate",
    ("GET", "/api/v2/me/cv/versions"): "candidate",
    ("GET", "/api/v2/me/cv/versions/{version_id}"): "candidate:owned",
    ("GET", "/api/v2/me/cv/versions/{version_id}/original"): "candidate:owned",
    ("PUT", "/api/v2/me/cv/versions/{version_id}/review"): "candidate:owned",
    ("POST", "/api/v2/me/cv/versions/{version_id}/confirm"): "candidate:owned",
    ("GET", "/api/v2/me/cv/diff"): "candidate:owned",
    ("POST", "/api/v2/me/targets"): "candidate",
    ("GET", "/api/v2/me/targets"): "candidate",
    ("GET", "/api/v2/me/targets/{target_id}"): "candidate:owned",
    ("PUT", "/api/v2/me/targets/{target_id}/requirements"): "candidate:owned",
    ("POST", "/api/v2/me/targets/{target_id}/confirm"): "candidate:owned",
    ("DELETE", "/api/v2/me/targets/{target_id}"): "candidate:owned",
    ("GET", "/api/v2/me/targets/{target_id}/coverage"): "candidate:owned",
    ("GET", "/api/v2/me/targets/{target_id}/gaps"): "candidate:owned",
    ("GET", "/api/v2/me/export"): "authenticated",
    # Phase 8: recruiter space. ":organization" routes address the organization itself;
    # ":resource" routes address one of its offers, batches, imported profiles or matches.
    ("POST", "/api/v2/orgs/{organization_id}/jobs"): "recruiter:organization",
    ("GET", "/api/v2/orgs/{organization_id}/jobs"): "recruiter:organization",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}"): "recruiter:resource",
    ("PATCH", "/api/v2/orgs/{organization_id}/jobs/{job_id}"): "recruiter:resource",
    ("DELETE", "/api/v2/orgs/{organization_id}/jobs/{job_id}"): "recruiter:resource",
    ("PUT", "/api/v2/orgs/{organization_id}/jobs/{job_id}/requirements"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/jobs/{job_id}/confirm"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/jobs/{job_id}/imports"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/imports"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/imports/{batch_id}/files"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/review-queue"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/profiles/{profile_id}/confirm"): "recruiter:resource",
    ("DELETE", "/api/v2/orgs/{organization_id}/profiles/{profile_id}"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/profiles/{profile_id}/invitation"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/ranking"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/matches/{match_id}"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/reveal"): "recruiter:resource",
    # Phase 9: pipeline, two-candidate comparison, PDF reports and the persistent LangGraph review.
    ("GET", "/api/v2/orgs/{organization_id}/pipeline-stages"): "recruiter:organization",
    ("POST", "/api/v2/orgs/{organization_id}/pipeline-stages"): "recruiter:organization",
    ("PATCH", "/api/v2/orgs/{organization_id}/pipeline-stages/{stage_id}"): "recruiter:resource",
    ("DELETE", "/api/v2/orgs/{organization_id}/pipeline-stages/{stage_id}"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/pipeline"): "recruiter:resource",
    ("PATCH", "/api/v2/orgs/{organization_id}/matches/{match_id}/stage"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/matches/{match_id}/history"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/compare"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/reports"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/matches/{match_id}/reports"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/reports/{report_id}"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/reports/{report_id}/pdf"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/matches/{match_id}/workflow"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/workflow"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/workflow/resume"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/workflow/cancel"): "recruiter:resource",
    ("GET", "/api/v2/me/public-jobs"): "candidate",
    ("POST", "/api/v2/me/applications"): "candidate",
    ("GET", "/api/v2/me/applications"): "candidate",
    ("DELETE", "/api/v2/me/applications/{application_id}"): "candidate:owned",
    ("POST", "/api/v2/claims/inspect"): "public",
    ("POST", "/api/v2/claims/delete"): "public",
    ("POST", "/api/v2/claims/accept"): "candidate",
    # Phase 10: recommendations, discovery and in-app notifications (":owned": one of the caller's own notifications).
    ("GET", "/api/v2/me/recommendations"): "candidate",
    ("GET", "/api/v2/me/recommendations/{job_id}"): "candidate",
    ("GET", "/api/v2/orgs/{organization_id}/jobs/{job_id}/discovery"): "recruiter:resource",
    ("GET", "/api/v2/orgs/{organization_id}/discovery/{coverage_id}"): "recruiter:resource",
    ("POST", "/api/v2/orgs/{organization_id}/discovery/{coverage_id}/add"): "recruiter:resource",
    ("GET", "/api/v2/me/notifications"): "authenticated",
    ("POST", "/api/v2/me/notifications/read-all"): "authenticated",
    ("DELETE", "/api/v2/me/notifications"): "authenticated",
    ("POST", "/api/v2/me/notifications/{notification_id}/read"): "authenticated:owned",
    ("DELETE", "/api/v2/me/notifications/{notification_id}"): "authenticated:owned",
}
BODIES = {
    ("PATCH", "/api/v2/me"): {"locale": "en"},
    ("DELETE", "/api/v2/me"): {"password": "irrelevant password"},
    ("PUT", "/api/v2/me/consents/{purpose}"): {"granted": True},
    ("POST", "/api/v2/orgs"): {"name": "Matrix Org"},
    ("POST", "/api/v2/me/targets"): {"text": "Backend Developer\nRequired qualifications:\n- Python\n- Docker"},
    ("PUT", "/api/v2/me/cv/versions/{version_id}/review"): {"profile": {}},
    ("POST", "/api/v2/me/cv/versions/{version_id}/confirm"): {"warnings_acknowledged": True},
    ("PUT", "/api/v2/me/targets/{target_id}/requirements"): {"requirements": [{"id": "req-001", "text": "Python", "category": "technical_skill", "classification": "required"}]},
    ("POST", "/api/v2/orgs/{organization_id}/jobs"): {"text": "Backend Developer\nRequired qualifications:\n- Python\n- Docker"},
    ("PATCH", "/api/v2/orgs/{organization_id}/jobs/{job_id}"): {"status": "closed"},
    ("PUT", "/api/v2/orgs/{organization_id}/jobs/{job_id}/requirements"): {"requirements": [{"id": "req-001", "text": "Python", "category": "technical_skill", "classification": "required"}]},
    ("POST", "/api/v2/orgs/{organization_id}/jobs/{job_id}/imports"): {"attestation": True, "file_count": 1},
    ("POST", "/api/v2/orgs/{organization_id}/profiles/{profile_id}/confirm"): {"warnings_acknowledged": True},
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/reveal"): {"reason": "other", "note": "matrix check"},
    ("POST", "/api/v2/orgs/{organization_id}/pipeline-stages"): {"name": "Matrix stage"},
    ("PATCH", "/api/v2/orgs/{organization_id}/pipeline-stages/{stage_id}"): {"name": "Renamed stage"},
    ("PATCH", "/api/v2/orgs/{organization_id}/matches/{match_id}/stage"): {"from_stage_id": "00000000-0000-4000-8000-000000000001", "to_stage_id": "00000000-0000-4000-8000-000000000002"},
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/reports"): {"locale": "fr"},
    ("POST", "/api/v2/orgs/{organization_id}/matches/{match_id}/workflow/resume"): {"acknowledged": True},
    ("POST", "/api/v2/me/applications"): {"job_id": "00000000-0000-4000-8000-000000000000"},
    ("POST", "/api/v2/claims/inspect"): {"token": "A" * 43},
    ("POST", "/api/v2/claims/delete"): {"token": "A" * 43},
    ("POST", "/api/v2/claims/accept"): {"token": "A" * 43},
    ("POST", "/api/v2/auth/register"): {"email": "matrix@example.com", "password": "matrix password 1", "role": "candidate", "accept_terms": True},
    ("POST", "/api/v2/auth/login"): {"email": "matrix@example.com", "password": "x"},
    ("POST", "/api/v2/auth/verify-email"): {"token": "A" * 43},
    ("POST", "/api/v2/auth/verify-email/resend"): {"email": "matrix@example.com"},
    ("POST", "/api/v2/auth/password/forgot"): {"email": "matrix@example.com"},
    ("POST", "/api/v2/auth/password/reset"): {"token": "A" * 43, "password": "matrix password 1"},
    ("POST", "/api/v2/auth/mfa/enable"): {"code": "000000"},
    ("POST", "/api/v2/auth/mfa/verify"): {"code": "000000"},
}
# Reachable by a recruiter whose session still waits for the second factor (phase 11).
BEFORE_SECOND_FACTOR = {
    ("POST", "/api/v2/auth/logout"), ("GET", "/api/v2/auth/me"),
    ("POST", "/api/v2/auth/mfa/setup"), ("POST", "/api/v2/auth/mfa/enable"), ("POST", "/api/v2/auth/mfa/verify"),
}
SAFE = {"GET", "HEAD", "OPTIONS"}


def published_operations() -> set[tuple[str, str]]:
    return {(method.upper(), path) for path, item in app.openapi()["paths"].items() if path.startswith("/api/v2/") for method in item}


def operations(*kinds: str) -> list[tuple[str, str]]:
    return sorted(key for key, kind in POLICY.items() if kind.split(":")[0] in kinds)


def concrete(path: str, organization_id: object = None, owned: dict | None = None) -> str:
    owned = owned or {}
    url = path.replace("{organization_id}", str(organization_id or uuid.uuid4())).replace("{purpose}", "marketing")
    for name in ("version_id", "target_id", "job_id", "batch_id", "profile_id", "match_id", "application_id", "stage_id", "report_id", "coverage_id", "notification_id"):
        url = url.replace("{" + name + "}", str(owned.get(name) or uuid.uuid4()))
    if path.endswith("/cv/diff"):
        version = owned.get("version_id") or uuid.uuid4()
        url += f"?from={version}&to={version}"
    if path.endswith("/compare"):
        url += f"?a={owned.get('match_id') or uuid.uuid4()}&b={owned.get('other_match_id') or uuid.uuid4()}"
    return url


def call(client, method: str, path: str, organization_id: object = None, csrf: bool = True, owned: dict | None = None):
    url = concrete(path, organization_id, owned)
    body = BODIES.get((method, path))
    if method in SAFE:
        return client.request(method, url)
    if path.endswith("/files"):  # Multipart upload: a real (fictional) PDF reaches the route.
        from conftest import make_pdf

        headers = {"X-CSRF-Token": csrf_token(client)} if csrf else {}
        return client.post(url, files={"file": ("matrix.pdf", make_pdf("Matrix fictional CV"), "application/pdf")}, headers=headers)
    if not csrf:
        return client.request(method, url, json=body)
    return unsafe(client, method, url, body)


def test_every_published_operation_has_an_explicit_policy():
    assert published_operations() == set(POLICY)
    assert {key for key, kind in POLICY.items() if kind == "public"} == PUBLIC_ROUTES


@pytest.mark.parametrize(("method", "path"), operations("authenticated", "recruiter", "candidate"))
def test_anonymous_callers_get_401(v2_client, method, path):
    response = call(v2_client, method, path)
    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "not_authenticated"


@pytest.mark.parametrize(("method", "path"), sorted(key for key in POLICY if key[0] not in SAFE))
@pytest.mark.parametrize("signed_in", [False, True])
def test_unsafe_operations_without_csrf_get_403(v2_client, method, path, signed_in):
    if signed_in:
        sign_up(v2_client, "csrf-matrix@example.com", "recruiter")
    response = call(v2_client, method, path, csrf=False)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


@pytest.mark.parametrize(("method", "path"), sorted(key for key, kind in POLICY.items() if kind != "public" and key not in BEFORE_SECOND_FACTOR))
def test_recruiter_sessions_without_the_second_factor_get_403(v2_client, method, path):
    from v2_helpers import login

    sign_up(v2_client, "pending@example.com", "recruiter")
    assert unsafe(v2_client, "POST", "/api/v2/auth/logout").status_code == 204
    assert login(v2_client, "pending@example.com", second_factor=False).json()["account"]["mfa"] == {"required": True, "enabled": True, "verified": False}
    response = call(v2_client, method, path)
    assert (response.status_code, response.json()["detail"]["code"]) == (403, "mfa_required"), response.text


@pytest.fixture
def actors(v2_env):
    """Two recruiters in separate organizations and one candidate, each with their own cookies."""
    clients = {name: new_v2_client().__enter__() for name in ("recruiter_a", "recruiter_b", "candidate")}
    sign_up(clients["recruiter_a"], "a@example.com", "recruiter")
    sign_up(clients["recruiter_b"], "b@example.com", "recruiter")
    sign_up(clients["candidate"], "c@example.com", "candidate")
    org_a = unsafe(clients["recruiter_a"], "POST", "/api/v2/orgs", {"name": "Org A"}).json()
    org_b = unsafe(clients["recruiter_b"], "POST", "/api/v2/orgs", {"name": "Org B"}).json()
    yield clients, org_a, org_b
    for client in clients.values():
        client.__exit__(None, None, None)


@pytest.mark.parametrize(("method", "path"), operations("recruiter"))
def test_candidates_cannot_use_recruiter_routes(actors, method, path):
    clients, org_a, _ = actors
    response = call(clients["candidate"], method, path, org_a["id"])
    assert (response.status_code, response.json()["detail"]["code"]) == (403, "forbidden_role")


@pytest.mark.parametrize(("method", "path"), operations("candidate"))
def test_recruiters_cannot_use_candidate_routes(actors, method, path):
    clients, _, _ = actors
    response = call(clients["recruiter_a"], method, path)
    assert (response.status_code, response.json()["detail"]["code"]) == (403, "forbidden_role")


@pytest.mark.parametrize(("method", "path"), sorted(key for key, kind in POLICY.items() if kind == "recruiter:organization"))
def test_organizations_are_isolated_with_404(actors, method, path):
    clients, org_a, org_b = actors
    own = call(clients["recruiter_a"], method, path, org_a["id"])
    assert own.status_code in {200, 201}, own.text
    foreign = call(clients["recruiter_a"], method, path, org_b["id"])
    unknown = call(clients["recruiter_a"], method, path, uuid.uuid4())
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()  # Existence is not revealed.
    assert "Org B" not in foreign.text and "b@example.com" not in foreign.text


def test_organization_lists_only_show_own_memberships(actors):
    clients, org_a, org_b = actors
    assert [item["id"] for item in clients["recruiter_a"].get("/api/v2/orgs").json()] == [org_a["id"]]
    assert [item["id"] for item in clients["recruiter_b"].get("/api/v2/orgs").json()] == [org_b["id"]]
    members = clients["recruiter_a"].get(f"/api/v2/orgs/{org_a['id']}/members").json()
    assert [(item["email"], item["org_role"]) for item in members] == [("a@example.com", "owner")]


def test_account_routes_only_ever_return_the_callers_own_data(actors):
    clients, _, _ = actors
    for name, email in [("recruiter_a", "a@example.com"), ("recruiter_b", "b@example.com"), ("candidate", "c@example.com")]:
        assert clients[name].get("/api/v2/auth/me").json()["email"] == email
        assert email in clients[name].get("/api/v2/auth/me").text
    assert "a@example.com" not in clients["candidate"].get("/api/v2/me/consents").text


def test_malformed_identifiers_are_rejected_without_leaking(actors):
    clients, _, _ = actors
    response = clients["recruiter_a"].get("/api/v2/orgs/not-a-uuid")
    assert response.status_code == 422
    assert "not-a-uuid" not in response.text


@pytest.fixture
def candidates(v2_env):
    """Two candidates; the first has a CV version (with an original PDF) and a job post."""
    from conftest import SYNTHETIC_CVS, make_pdf
    from v2_helpers import upload_cv

    clients = {name: new_v2_client().__enter__() for name in ("owner", "other")}
    sign_up(clients["owner"], "owner@example.com", "candidate")
    sign_up(clients["other"], "other@example.com", "candidate")
    version = upload_cv(clients["owner"], make_pdf(SYNTHETIC_CVS[0]["text"])).json()
    target = unsafe(clients["owner"], "POST", "/api/v2/me/targets", BODIES[("POST", "/api/v2/me/targets")]).json()
    # An application to a public offer, so that application routes are checked on a real resource.
    from v2_helpers import recruiter_job

    with new_v2_client() as recruiter:
        org, job = recruiter_job(recruiter, "publisher@example.com", "Publisher Org")
        unsafe(recruiter, "PATCH", f"/api/v2/orgs/{org}/jobs/{job}", {"status": "open", "visibility": "public"})
    unsafe(clients["owner"], "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
    unsafe(clients["owner"], "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    application = unsafe(clients["owner"], "POST", "/api/v2/me/applications", {"job_id": job}).json()
    yield clients, {"version_id": version["id"], "target_id": target["id"], "application_id": application["id"]}
    for client in clients.values():
        client.__exit__(None, None, None)


@pytest.mark.parametrize(("method", "path"), sorted(key for key, kind in POLICY.items() if kind == "candidate:owned"))
def test_candidates_are_isolated_with_404(candidates, method, path):
    clients, owned = candidates
    foreign = call(clients["other"], method, path, owned=owned)
    unknown = call(clients["other"], method, path)
    assert foreign.status_code == unknown.status_code == 404, foreign.text
    assert foreign.json() == unknown.json()  # Existence is not revealed.
    assert "Avery" not in foreign.text and "Backend Developer" not in foreign.text
    if method in SAFE and not path.endswith("/original"):
        assert call(clients["owner"], method, path, owned=owned).status_code in {200, 409}


def test_recruiters_never_reach_candidate_content(candidates):
    """No recruiter route exposes a candidate's identity, even with the visibility opt-in (design §2.3);
    discovery (phase 10) shows qualifications only, anonymous, and only for the organization's public offers."""
    clients, owned = candidates
    assert unsafe(clients["owner"], "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True}).status_code == 200
    with new_v2_client() as recruiter:
        sign_up(recruiter, "recruiter@example.com", "recruiter")
        organization = unsafe(recruiter, "POST", "/api/v2/orgs", {"name": "Hiring Org"}).json()
        for method, path in sorted(key for key, kind in POLICY.items() if key[0] in SAFE and kind.split(":")[0] in {"recruiter", "candidate", "authenticated"}):
            response = call(recruiter, method, path, organization["id"], owned=owned)
            assert "Avery" not in response.text and "owner@example.com" not in response.text, (method, path)
            if POLICY[(method, path)].startswith("candidate"):
                assert response.status_code == 403


@pytest.fixture
def organizations(v2_env):
    """Org A with an open, public offer, a batch, two ranked matches (one with a ready report
    and a review in progress), an imported profile still to review and a registered candidate
    to discover; org B with its own offer."""
    from conftest import SYNTHETIC_CVS, make_pdf
    from v2_helpers import fictional_cv, import_files, recruiter_job, run_worker, upload_cv

    clients = {name: new_v2_client().__enter__() for name in ("a", "b", "candidate")}
    org_a, job = recruiter_job(clients["a"], "owner-a@example.com", "Org A")
    org_b, _ = recruiter_job(clients["b"], "owner-b@example.com", "Org B")
    pdfs = [make_pdf(fictional_cv(1, ["Python"])), make_pdf(fictional_cv(2, ["Docker"])), make_pdf(fictional_cv(3, ["Python", "Docker"]))]
    batch, _ = import_files(clients["a"], org_a, job, pdfs)
    run_worker(v2_env)
    first, second, third = clients["a"].get(f"/api/v2/orgs/{org_a}/jobs/{job}/review-queue").json()
    match = unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/profiles/{first['profile_id']}/confirm", {"warnings_acknowledged": True}).json()
    other = unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/profiles/{third['profile_id']}/confirm", {"warnings_acknowledged": True}).json()
    run_worker(v2_env)
    report = unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/matches/{match['match_id']}/reports", {"locale": "fr"}).json()
    run_worker(v2_env)
    assert unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/matches/{match['match_id']}/workflow").status_code == 201
    stage = clients["a"].get(f"/api/v2/orgs/{org_a}/pipeline-stages").json()[-1]
    # Phase 10: a registered candidate who opted in, discovered for org A's public offer.
    assert unsafe(clients["a"], "PATCH", f"/api/v2/orgs/{org_a}/jobs/{job}", {"status": "open", "visibility": "public"}).status_code == 200
    sign_up(clients["candidate"], "discoverable@example.com", "candidate")
    version = upload_cv(clients["candidate"], make_pdf(SYNTHETIC_CVS[0]["text"])).json()
    unsafe(clients["candidate"], "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
    unsafe(clients["candidate"], "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    run_worker(v2_env)
    [group] = clients["a"].get(f"/api/v2/orgs/{org_a}/jobs/{job}/discovery").json()["groups"]
    owned = {
        "job_id": job, "batch_id": batch, "profile_id": second["profile_id"], "match_id": match["match_id"], "other_match_id": other["match_id"],
        "stage_id": stage["id"], "report_id": report["id"], "coverage_id": group["entries"][0]["coverage_id"],
    }
    yield clients, org_a, org_b, owned
    for client in clients.values():
        client.__exit__(None, None, None)


@pytest.mark.parametrize(("method", "path"), sorted(key for key, kind in POLICY.items() if kind == "recruiter:resource"))
def test_organization_resources_are_isolated_with_404(organizations, method, path):
    """Org B never reaches org A's offers, batches, profiles or matches, whichever organization id it uses."""
    clients, org_a, org_b, owned = organizations
    through_foreign_org = call(clients["b"], method, path, org_a, owned=owned)
    through_own_org = call(clients["b"], method, path, org_b, owned=owned)
    unknown = call(clients["b"], method, path, org_b)
    assert through_foreign_org.status_code == through_own_org.status_code == unknown.status_code == 404, (through_foreign_org.text, through_own_org.text, unknown.text)
    assert {response.json()["detail"]["code"] for response in (through_foreign_org, through_own_org, unknown)} == {"not_found"}
    assert through_own_org.json() == unknown.json()  # Existence is not revealed.
    for response in (through_foreign_org, through_own_org):
        assert "Imported Person" not in response.text and "Org A" not in response.text
    if method in SAFE:
        assert call(clients["a"], method, path, org_a, owned=owned).status_code == 200


@pytest.fixture
def notified(v2_env):
    """A recruiter who opted in to notifications and received one (an application to their
    public offer), and another account."""
    from conftest import SYNTHETIC_CVS, make_pdf
    from v2_helpers import recruiter_job, upload_cv

    clients = {name: new_v2_client().__enter__() for name in ("owner", "other", "candidate")}
    org, job = recruiter_job(clients["owner"], "notified@example.com", "Notified Org")
    unsafe(clients["owner"], "PUT", "/api/v2/me/consents/notifications", {"granted": True})
    unsafe(clients["owner"], "PATCH", f"/api/v2/orgs/{org}/jobs/{job}", {"status": "open", "visibility": "public"})
    sign_up(clients["other"], "other-notified@example.com", "recruiter")
    unsafe(clients["other"], "PUT", "/api/v2/me/consents/notifications", {"granted": True})
    sign_up(clients["candidate"], "applicant-notified@example.com", "candidate")
    version = upload_cv(clients["candidate"], make_pdf(SYNTHETIC_CVS[0]["text"])).json()
    unsafe(clients["candidate"], "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
    unsafe(clients["candidate"], "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    assert unsafe(clients["candidate"], "POST", "/api/v2/me/applications", {"job_id": job}).status_code == 201
    [item] = clients["owner"].get("/api/v2/me/notifications").json()["items"]
    yield clients, {"notification_id": item["id"]}
    for client in clients.values():
        client.__exit__(None, None, None)


@pytest.mark.parametrize(("method", "path"), sorted(key for key, kind in POLICY.items() if kind == "authenticated:owned"))
def test_notifications_are_isolated_with_404(notified, method, path):
    """Another account never reads, marks or deletes someone's notification; existence is not revealed."""
    clients, owned = notified
    foreign = call(clients["other"], method, path, owned=owned)
    unknown = call(clients["other"], method, path)
    assert foreign.status_code == unknown.status_code == 404, foreign.text
    assert foreign.json() == unknown.json()
    assert clients["other"].get("/api/v2/me/notifications").json()["items"] == []
    assert call(clients["owner"], method, path, owned=owned).status_code == 204
