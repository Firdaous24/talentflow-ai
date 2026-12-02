"""Row-level security (phase 11, design §6): PostgreSQL enforces the tenant isolation.

The application keeps connecting with the migration role, then switches each new connection
to `talentflow_app` (`SET ROLE`, app/db/rls.py): a role without login, without BYPASSRLS and
owning no table, so every policy below applies to every query the application runs.
Each transaction carries its context in three transaction-local settings (`set_config(...,
true)`, never left on a pooled connection):
- `app.user_id`: the signed-in account (set once its session is checked);
- `app.org_id`: the organization of the route. It only narrows: access to an organization's
  rows always requires a membership, which the policies check themselves;
- `app.scope = 'system'`: the worker and the few explicit cross-tenant steps.
Without context, every protected table looks empty.

Authentication tables (users, sessions, e-mail tokens, consents, recovery codes) and the
audit log are read before any context exists and hold no organization data: they are not
protected by policies. The application role may only read and append to the audit log; the
12-month purge goes through `audit_log_purge()` (design §5.5).

The downgrade drops the policies, functions and privileges; the role itself is a cluster
object that other databases may use, so it is kept (without any privilege here).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "talentflow_app"


def org(column: str) -> str:
    """Membership is the access right, checked by the database itself; `app.org_id` only narrows
    to the route's organization, so a forged value never opens another organization."""
    return f"({column} IN (SELECT rls_member_orgs()) AND (rls_org() IS NULL OR {column} = rls_org()))"


OWN_PROFILE = "candidate_profile_id IN (SELECT rls_own_profiles())"
ORG_JOB = f"job_offer_id IN (SELECT id FROM job_offers WHERE {org('organization_id')})"
WRITABLE_PROFILE = f"({OWN_PROFILE} OR candidate_profile_id IN (SELECT id FROM candidate_profiles WHERE {org('organization_id')}))"
# table: (USING: the rows a context may read, WITH CHECK: the rows it may write)
POLICIES = {
    "organizations": (f"{org('id')} OR id IN (SELECT organization_id FROM job_offers)", org("id")),
    "memberships": (f"user_id = rls_user() OR {org('organization_id')}", org("organization_id")),
    "job_offers": (
        f"{org('organization_id')} OR owner_user_id = rls_user()"
        " OR (rls_user() IS NOT NULL AND status = 'open' AND visibility = 'public') OR id IN (SELECT job_offer_id FROM matches)"
        # An offer someone was notified about stays readable to them (its title), even once private.
        " OR id IN (SELECT job_offer_id FROM notifications)",
        f"{org('organization_id')} OR owner_user_id = rls_user()",
    ),
    "candidate_profiles": (
        f"user_id = rls_user() OR {org('organization_id')}"
        " OR id IN (SELECT candidate_profile_id FROM matches) OR id IN (SELECT candidate_profile_id FROM offer_coverages)",
        f"user_id = rls_user() OR {org('organization_id')}",
    ),
    "cv_versions": ("candidate_profile_id IN (SELECT id FROM candidate_profiles)", WRITABLE_PROFILE),
    "cv_data_keys": ("cv_version_id IN (SELECT id FROM cv_versions)", f"cv_version_id IN (SELECT id FROM cv_versions WHERE {WRITABLE_PROFILE})"),
    "import_batches": (org("organization_id"),) * 2,
    "import_items": (org("organization_id"),) * 2,
    "matches": (f"{org('organization_id')} OR {OWN_PROFILE}",) * 2,
    "pipeline_stages": (org("organization_id"),) * 2,
    "pipeline_events": (org("organization_id"),) * 2,
    "evidence_reports": (org("organization_id"),) * 2,
    "workflow_runs": (org("organization_id"),) * 2,
    "offer_coverages": (f"{OWN_PROFILE} OR {ORG_JOB}",) * 2,
    "discovery_opt_outs": (f"{OWN_PROFILE} OR {ORG_JOB}",) * 2,
    "notifications": ("user_id = rls_user()",) * 2,
}
FUNCTIONS = [
    ("rls_system()", "boolean", "sql STABLE", "SELECT coalesce(current_setting('app.scope', true), '') = 'system'"),
    ("rls_user()", "uuid", "sql STABLE", "SELECT nullif(current_setting('app.user_id', true), '')::uuid"),
    ("rls_org()", "uuid", "sql STABLE", "SELECT nullif(current_setting('app.org_id', true), '')::uuid"),
    # Definers (the tables' owner): they read one table without its policies, so that no policy refers back to itself.
    ("rls_member_orgs()", "SETOF uuid", "sql STABLE SECURITY DEFINER SET search_path = public, pg_temp", "SELECT organization_id FROM memberships WHERE user_id = rls_user()"),
    ("rls_own_profiles()", "SETOF uuid", "sql STABLE SECURITY DEFINER SET search_path = public, pg_temp", "SELECT id FROM candidate_profiles WHERE user_id = rls_user()"),
    ("audit_log_purge()", "bigint", "sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp",
     "WITH gone AS (DELETE FROM audit_log WHERE at < now() - interval '12 months' RETURNING 1) SELECT count(*) FROM gone"),
]


def upgrade() -> None:
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
            END IF;
            -- A non-superuser migration role must be able to switch to it.
            IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
                EXECUTE format('GRANT {ROLE} TO %I', current_user);
            END IF;
        END $$
    """)
    for signature, returns, language, body in FUNCTIONS:
        op.execute(f"CREATE FUNCTION {signature} RETURNS {returns} LANGUAGE {language} AS $fn$ {body} $fn$")
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {ROLE}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {ROLE}")
    op.execute(f"REVOKE ALL ON alembic_version FROM {ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {ROLE}")
    for table, (using, check) in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} TO {ROLE} USING (rls_system() OR {using}) WITH CHECK (rls_system() OR {check})")


def downgrade() -> None:
    for table in reversed(POLICIES):
        op.execute(f"DROP POLICY tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {ROLE}")
    for signature, *_ in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION {signature}")
