"""Helpers for /api/v2 tests: a Clerk user, its session token, onboarding (ADR 0001).

Each test client carries one identity at a time, as `Authorization: Bearer <session token>`;
tokens are signed with the test key of `clerk_fake`, never by Clerk.
"""

import clerk_fake
from fastapi.testclient import TestClient


def authenticate(client: TestClient, subject: str, *, second_factor: bool = False, **claims) -> None:
    """Act as this Clerk user from now on (a second factor verified in the session, or not)."""
    token = clerk_fake.session_token(subject, second_factor=0 if second_factor else -1, **claims)
    client.headers["Authorization"] = f"Bearer {token}"


def logout(client: TestClient) -> None:
    client.headers.pop("Authorization", None)


def unsafe(client: TestClient, method: str, path: str, json: dict | None = None):
    """A state-changing request (no CSRF token since ADR 0001: the credential is a bearer token)."""
    return client.request(method, path, json=json)


def onboard(client: TestClient, role: str = "candidate", **extra):
    return client.post("/api/v2/onboarding", json={"role": role, "locale": "fr", "accept_terms": True, **extra})


def sign_up(client: TestClient, email: str, role: str = "candidate", second_factor: bool = True) -> dict:
    """A new Clerk user with a verified address, signed in, who finished onboarding. Recruiters
    have an authenticator app enrolled and verified in the session unless `second_factor` is False."""
    recruiter_mfa = second_factor and role == "recruiter"
    subject = clerk_fake.CLERK.add(email, totp=recruiter_mfa)
    authenticate(client, subject, second_factor=recruiter_mfa)
    response = onboard(client, role)
    assert response.status_code == 201, response.text
    return response.json()


def login(client: TestClient, email: str, second_factor: bool = True):
    """Sign in again as an existing Clerk user; returns the account response."""
    subject = clerk_fake.CLERK.by_email(email)
    authenticate(client, subject, second_factor=second_factor)
    return client.get("/api/v2/me/account")


def upload_cv(client: TestClient, pdf: bytes, keep_original: bool = False):
    return client.post(
        "/api/v2/me/cv", files={"file": ("fictional-cv.pdf", pdf, "application/pdf")},
        data={"keep_original": "true" if keep_original else "false"},
    )


JOB_TEXT = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n"


def fictional_cv(number: int, skills: list[str]) -> str:
    """A fictional CV with identity, contact, place and dates that must never leak before a reveal."""
    return (
        f"Name: Imported Person {number}\nEmail: imported{number}@example.com\nPhone: +212 600 000 {number:03d}\n"
        f"Technical Skills\n{', '.join(skills)}\nEducation\nDegree: BSc\nInstitution: Fictional College {number}\n"
        "Field of study: Computer Science\nStart date: 2019\nEnd date: 2022\nLanguages\nEnglish: Fluent"
    )


def recruiter_job(client: TestClient, email: str, organization: str = "Hiring Org", confirm: bool = True) -> tuple[str, str]:
    """A signed-in recruiter with an organization and an offer whose criteria are confirmed."""
    sign_up(client, email, "recruiter")
    org = unsafe(client, "POST", "/api/v2/orgs", {"name": organization}).json()["id"]
    job = unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs", {"text": JOB_TEXT})
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    if confirm:
        assert unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs/{job_id}/confirm").status_code == 200
    return org, job_id


def import_files(client: TestClient, org: str, job: str, pdfs: list[bytes]) -> tuple[str, list]:
    batch = unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs/{job}/imports", {"attestation": True, "file_count": len(pdfs)})
    assert batch.status_code == 201, batch.text
    batch_id = batch.json()["id"]
    responses = [
        client.post(f"/api/v2/orgs/{org}/imports/{batch_id}/files", files={"file": (f"cv-{index}.pdf", pdf, "application/pdf")})
        for index, pdf in enumerate(pdfs)
    ]
    return batch_id, responses


def run_worker(database_url: str) -> dict[str, int]:
    """Drain the queue as the worker would, until nothing is left to parse, compute or render."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.storage.crypto import master_key
    from app.worker import drain

    engine = create_engine(database_url)
    total = {"files": 0, "matches": 0, "coverages": 0, "reports": 0}
    try:
        with Session(engine) as session:
            while True:
                done = drain(session, master_key(), max_files=50)
                total = {key: total[key] + done[key] for key in total}
                if not any(done.values()):
                    return total
    finally:
        engine.dispose()


# --- Phase 10: registered candidates, public offers -----------------------------


def registered_cv(number: int, skills: list[str]) -> str:
    """A registered candidate's fictional CV; identity, contact, place and dates must never reach a recruiter."""
    return (
        f"Name: Registered Person {number}\nEmail: registered{number}@example.com\nPhone: +212 611 000 {number:03d}\n"
        f"Technical Skills\n{', '.join(skills)}\nEducation\nDegree: BSc\nInstitution: Fictional College {number}\n"
        "Field of study: Computer Science\nStart date: 2019\nEnd date: 2022\nLanguages\nEnglish: Fluent"
    )


def consent(client: TestClient, purpose: str, granted: bool = True) -> None:
    response = unsafe(client, "PUT", f"/api/v2/me/consents/{purpose}", {"granted": granted})
    assert response.status_code == 200, response.text


def registered_candidate(client: TestClient, number: int, skills: list[str], visible: bool = True, notify: bool = False, confirm: bool = True) -> dict:
    """Sign up, upload a fictional CV, confirm it, then the chosen consents. Returns the version."""
    from conftest import make_pdf

    sign_up(client, f"registered{number}@example.com", "candidate")
    version = upload_cv(client, make_pdf(registered_cv(number, skills))).json()
    if confirm:
        confirmed = unsafe(client, "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
        assert confirmed.status_code == 200, confirmed.text
    if visible:
        consent(client, "recruiter_visibility")
    if notify:
        consent(client, "notifications")
    return version


def publish(client: TestClient, org: str, job: str, public: bool = True) -> None:
    response = unsafe(client, "PATCH", f"/api/v2/orgs/{org}/jobs/{job}", {"status": "open", "visibility": "public" if public else "private"})
    assert response.status_code == 200, response.text


def open_offer(client: TestClient, org: str, text: str, public: bool = True) -> str:
    """Another offer of the organization: analyzed, criteria confirmed, then opened (and published)."""
    job = unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs", {"text": text})
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    assert unsafe(client, "POST", f"/api/v2/orgs/{org}/jobs/{job_id}/confirm").status_code == 200
    publish(client, org, job_id, public)
    return job_id
