"""Row-level security (phase 11, migration 0007): PostgreSQL itself keeps organizations and
candidates apart. The application runs as `talentflow_app`; without context it sees nothing,
a forged organization never opens another one, and every table is classified."""

import uuid

import pytest
from conftest import SYNTHETIC_CVS, make_pdf, new_v2_client
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from v2_helpers import JOB_TEXT, fictional_cv, import_files, recruiter_job, run_worker, sign_up, unsafe, upload_cv

from app.db import rls
from app.db.session import get_engine

PROTECTED = {
    "organizations", "memberships", "job_offers", "candidate_profiles", "cv_versions", "cv_data_keys", "import_batches", "import_items",
    "matches", "pipeline_stages", "pipeline_events", "evidence_reports", "workflow_runs", "offer_coverages", "discovery_opt_outs", "notifications",
}
# Read before any context exists (the account), or append-only and pseudonymous: no organization data.
UNPROTECTED = {"users", "consents", "audit_log", "alembic_version"}
# Identity bookkeeping (ADR 0001): no organization data either, and only the worker and the
# webhook (system scope) may read or write it.
SYSTEM_ONLY = {"webhook_events", "clerk_deletions"}


def owner(url: str) -> Session:
    """The migration role (superuser in tests): sees every row, as the policies do not apply to it."""
    return Session(create_engine(url))


def application(**context) -> Session:
    """A session of the application engine (role `talentflow_app`) with the given context."""
    session = Session(get_engine())
    if context:
        session.info["rls"] = context
    return session


def counts(session: Session, tables=PROTECTED) -> dict[str, int]:
    return {table: session.scalar(text(f"SELECT count(*) FROM {table}")) for table in sorted(tables)}


@pytest.fixture
def tenants(v2_env):
    """Org A: a public offer, an import, two matches (a report, a review, a stage move), a
    registered applicant and a discoverable candidate who withdrew; org B: its own offer."""
    clients = {name: new_v2_client().__enter__() for name in ("a", "b", "applicant")}
    org_a, job = recruiter_job(clients["a"], "owner-a@example.com", "Org A")
    org_b, job_b = recruiter_job(clients["b"], "owner-b@example.com", "Org B")
    unsafe(clients["a"], "PUT", "/api/v2/me/consents/notifications", {"granted": True})
    import_files(clients["a"], org_a, job, [make_pdf(fictional_cv(1, ["Python"])), make_pdf(fictional_cv(2, ["Docker"]))])
    run_worker(v2_env)
    first, _ = clients["a"].get(f"/api/v2/orgs/{org_a}/jobs/{job}/review-queue").json()
    match = unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/profiles/{first['profile_id']}/confirm", {"warnings_acknowledged": True}).json()
    run_worker(v2_env)
    unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/matches/{match['match_id']}/reports", {"locale": "fr"})
    assert unsafe(clients["a"], "POST", f"/api/v2/orgs/{org_a}/matches/{match['match_id']}/workflow").status_code == 201
    stages = clients["a"].get(f"/api/v2/orgs/{org_a}/pipeline-stages").json()
    moved = {"from_stage_id": stages[0]["id"], "to_stage_id": stages[1]["id"]}
    assert unsafe(clients["a"], "PATCH", f"/api/v2/orgs/{org_a}/matches/{match['match_id']}/stage", moved).status_code == 200
    assert unsafe(clients["a"], "PATCH", f"/api/v2/orgs/{org_a}/jobs/{job}", {"status": "open", "visibility": "public"}).status_code == 200
    sign_up(clients["applicant"], "applicant@example.com", "candidate")
    version = upload_cv(clients["applicant"], make_pdf(SYNTHETIC_CVS[0]["text"])).json()
    unsafe(clients["applicant"], "POST", f"/api/v2/me/cv/versions/{version['id']}/confirm", {"warnings_acknowledged": True})
    unsafe(clients["applicant"], "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
    unsafe(clients["applicant"], "POST", "/api/v2/me/targets", {"text": JOB_TEXT})
    applied = unsafe(clients["applicant"], "POST", "/api/v2/me/applications", {"job_id": job}).json()
    with new_v2_client() as withdrawn:
        sign_up(withdrawn, "withdrawn@example.com", "candidate")
        other = upload_cv(withdrawn, make_pdf(SYNTHETIC_CVS[1]["text"])).json()
        unsafe(withdrawn, "POST", f"/api/v2/me/cv/versions/{other['id']}/confirm", {"warnings_acknowledged": True})
        unsafe(withdrawn, "PUT", "/api/v2/me/consents/recruiter_visibility", {"granted": True})
        left = unsafe(withdrawn, "POST", "/api/v2/me/applications", {"job_id": job}).json()
        assert unsafe(withdrawn, "DELETE", f"/api/v2/me/applications/{left['id']}").status_code == 204  # A discovery opt-out.
    run_worker(v2_env)
    ids = {"org_a": org_a, "org_b": org_b, "job": job, "job_b": job_b, "application": applied["id"]}
    yield clients, ids
    for client in clients.values():
        client.__exit__(None, None, None)


def user_id(url: str, email: str) -> uuid.UUID:
    with owner(url) as session:
        return session.scalar(text("SELECT id FROM users WHERE email = :email"), {"email": email})


def test_every_table_is_classified_for_row_level_security(v2_env):
    with owner(v2_env) as session:
        rows = session.execute(text("SELECT relname, relrowsecurity FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")).all()
        policies = {row.tablename for row in session.execute(text("SELECT tablename FROM pg_policies WHERE policyname = 'tenant_isolation'"))}
    assert {row.relname for row in rows} == PROTECTED | UNPROTECTED | SYSTEM_ONLY  # A new table must be classified here.
    assert {row.relname for row in rows if row.relrowsecurity} == PROTECTED | SYSTEM_ONLY
    assert policies == PROTECTED


def test_identity_bookkeeping_is_reachable_in_system_scope_only(v2_env):
    with owner(v2_env) as session:
        session.execute(text("INSERT INTO webhook_events (id) VALUES ('msg_fictional')"))
        session.execute(text("INSERT INTO clerk_deletions (clerk_user_id) VALUES ('user_fictional0001')"))
        session.commit()
    for context in ({}, {"user_id": uuid.uuid4()}):
        with application(**context) as session:
            assert counts(session, SYSTEM_ONLY) == dict.fromkeys(sorted(SYSTEM_ONLY), 0)
            with pytest.raises(ProgrammingError, match="row-level security"):
                session.execute(text("INSERT INTO clerk_deletions (clerk_user_id) VALUES ('user_intruder0001')"))
            session.rollback()
    with application(system=True) as session:
        assert counts(session, SYSTEM_ONLY) == dict.fromkeys(sorted(SYSTEM_ONLY), 1)


def test_the_application_runs_as_a_restricted_role(v2_env):
    with application() as session:
        assert session.scalar(text("SELECT current_user")) == rls.APP_ROLE
        role = session.execute(text("SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = current_user")).one()
        assert tuple(role) == (False, False, False)
        assert session.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user")) == 0
        # Append-only audit log (design §5.5): read and append, never change or delete.
        assert session.scalar(text("SELECT has_table_privilege('audit_log', 'UPDATE') OR has_table_privilege('audit_log', 'DELETE')")) is False


def test_a_query_without_context_sees_nothing(tenants, v2_env):
    with owner(v2_env) as session:
        seeded = counts(session)
    assert all(seeded.values()), seeded  # Every protected table holds rows of both sides.
    with application() as session:
        assert counts(session) == dict.fromkeys(sorted(PROTECTED), 0)
    # A forged organization alone, without the member's account, opens nothing either.
    with application(org_id=tenants[1]["org_a"]) as session:
        assert counts(session) == dict.fromkeys(sorted(PROTECTED), 0)
    with application(system=True) as session:  # The worker's scope sees everything.
        assert counts(session) == seeded


def test_a_recruiter_sees_only_their_organization(tenants, v2_env):
    _, ids = tenants
    member_b = user_id(v2_env, "owner-b@example.com")
    with application(user_id=member_b) as session:
        organizations = set(session.scalars(text("SELECT id::text FROM organizations")).all())
        assert ids["org_b"] in organizations and ids["org_a"] in organizations  # Org A only through its public offer.
        assert session.scalar(text("SELECT count(*) FROM job_offers WHERE organization_id = :org AND visibility = 'private'"), {"org": ids["org_a"]}) == 0
        for table in ("matches", "import_batches", "import_items", "pipeline_events", "evidence_reports", "workflow_runs", "memberships", "notifications"):
            assert session.scalar(text(f"SELECT count(*) FROM {table} WHERE {'user_id' if table == 'notifications' else 'organization_id'} <> ALL(SELECT id FROM users WHERE email = 'owner-b@example.com' UNION SELECT CAST(:org AS uuid))"), {"org": ids["org_b"]}) == 0, table
        assert session.scalar(text("SELECT count(*) FROM cv_versions")) == 0  # No candidate of org A, imported or registered.
    # Narrowed to org B while being a member of B only: forging org A changes nothing.
    with application(user_id=member_b, org_id=uuid.UUID(ids["org_a"])) as session:
        assert session.scalar(text("SELECT count(*) FROM matches")) == 0
        assert session.scalar(text("SELECT count(*) FROM pipeline_stages")) == 0


def test_a_candidate_sees_only_their_own_rows_and_public_offers(tenants, v2_env):
    _, ids = tenants
    applicant = user_id(v2_env, "applicant@example.com")
    with application(user_id=applicant) as session:
        assert session.scalar(text("SELECT count(*) FROM candidate_profiles WHERE user_id IS DISTINCT FROM :me"), {"me": applicant}) == 0
        assert [str(value) for value in session.scalars(text("SELECT id FROM matches")).all()] == [ids["application"]]
        assert session.scalar(text("SELECT count(*) FROM job_offers WHERE organization_id = :org"), {"org": ids["org_b"]}) == 0  # Not public.
        assert session.scalar(text("SELECT count(*) FROM job_offers WHERE organization_id = :org"), {"org": ids["org_a"]}) == 1
        for table in ("import_batches", "import_items", "pipeline_stages", "pipeline_events", "evidence_reports", "workflow_runs", "memberships", "discovery_opt_outs"):
            assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


def test_writes_outside_the_context_are_refused(tenants, v2_env):
    _, ids = tenants
    member_b = user_id(v2_env, "owner-b@example.com")
    with application(user_id=member_b) as session:
        with pytest.raises(ProgrammingError, match="row-level security"):
            session.execute(text(
                "INSERT INTO pipeline_stages (id, organization_id, key, position) VALUES (gen_random_uuid(), :org, 'intruder', 9)",
            ), {"org": ids["org_a"]})
        session.rollback()
        with pytest.raises(ProgrammingError, match="row-level security"):
            session.execute(text("INSERT INTO memberships (user_id, organization_id, org_role) VALUES (:me, :org, 'owner')"), {"me": member_b, "org": ids["org_a"]})
        session.rollback()
        # Another organization's public offer is readable, never writable.
        with pytest.raises(ProgrammingError, match="row-level security"):
            session.execute(text("UPDATE job_offers SET title = 'changed' WHERE id = :job"), {"job": ids["job"]})
        session.rollback()
        # Its matches are not even visible: nothing to delete.
        assert session.execute(text("DELETE FROM matches WHERE organization_id = :org"), {"org": ids["org_a"]}).rowcount == 0
        session.rollback()
    with owner(v2_env) as session:
        assert session.scalar(text("SELECT title FROM job_offers WHERE id = :job"), {"job": ids["job"]}) == "Backend Developer"


def test_the_context_never_outlives_its_transaction(tenants, v2_env):
    member_b = user_id(v2_env, "owner-b@example.com")
    engine = create_engine(v2_env, poolclass=StaticPool)  # One connection, reused by every transaction.
    rls.attach(engine)
    with Session(engine) as session:
        session.info["rls"] = {"user_id": member_b}
        pid = session.scalar(text("SELECT pg_backend_pid()"))
        assert session.scalar(text("SELECT count(*) FROM memberships")) == 1
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM memberships")) == 1  # Re-applied when the next transaction begins.
        session.info.pop("rls")
        session.commit()
        # Same connection, a new transaction without context: nothing was left behind.
        assert session.scalar(text("SELECT pg_backend_pid()")) == pid
        assert session.scalar(text("SELECT current_setting('app.user_id', true)")) in {None, ""}
        assert session.scalar(text("SELECT count(*) FROM memberships")) == 0
    engine.dispose()
