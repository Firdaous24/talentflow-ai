"""Alembic migrations: reversible, in sync with the models, and the audit log stays append-only."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import V2_TABLES, alembic_config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.models import Base


@pytest.fixture
def engine(migrated_database):
    engine = create_engine(migrated_database)
    yield engine
    engine.dispose()


def tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_upgrade_downgrade_upgrade_is_clean(engine, migrated_database):
    config = alembic_config()
    assert set(V2_TABLES) <= tables(engine)
    command.downgrade(config, "base")
    assert tables(engine) <= {"alembic_version"}
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM pg_proc WHERE proname = 'audit_log_append_only'")) == 0
    command.upgrade(config, "head")
    assert set(V2_TABLES) <= tables(engine)


def test_existing_organizations_and_matches_enter_the_default_pipeline(engine):
    """Revision 0004 gives every organization the default stages and puts existing matches in the first one."""
    config = alembic_config()
    command.downgrade(config, "0003")
    try:
        with engine.begin() as connection:
            org = connection.scalar(text("INSERT INTO organizations (id, name) VALUES (gen_random_uuid(), 'Legacy Org') RETURNING id"))
            profile = connection.scalar(text("INSERT INTO candidate_profiles (id, origin, organization_id, expires_at) VALUES (gen_random_uuid(), 'imported', :org, now() + interval '90 days') RETURNING id"), {"org": org})
            version = connection.scalar(text("INSERT INTO cv_versions (id, candidate_profile_id, number, page_count, extracted_text_enc, parsed_enc) VALUES (gen_random_uuid(), :profile, 1, 1, '\\x00', '\\x00') RETURNING id"), {"profile": profile})
            job = connection.scalar(text("INSERT INTO job_offers (id, organization_id, source_text, analysis) VALUES (gen_random_uuid(), :org, 'Fictional post', '{}') RETURNING id"), {"org": org})
            connection.execute(
                text("INSERT INTO matches (id, organization_id, job_offer_id, candidate_profile_id, cv_version_id, source, alias_number, status, created_at) VALUES (gen_random_uuid(), :org, :job, :profile, :version, 'import', 1, 'pending', now() - interval '3 days')"),
                {"org": org, "job": job, "profile": profile, "version": version},
            )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            stages = connection.execute(text("SELECT key, position FROM pipeline_stages WHERE organization_id = :org ORDER BY position"), {"org": org}).all()
            assert [tuple(row) for row in stages] == [("new", 1), ("shortlisted", 2), ("interview", 3), ("decision", 4)]
            placed = connection.execute(text("SELECT pipeline_stages.key, matches.stage_changed_at = matches.created_at FROM matches JOIN pipeline_stages ON pipeline_stages.id = matches.pipeline_stage_id")).all()
            assert [tuple(row) for row in placed] == [("new", True)]
            assert connection.scalar(text("SELECT count(*) FROM pipeline_events")) == 0  # Entering the pipeline is not a move.
        command.downgrade(config, "0003")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM matches")) == 1
            assert "pipeline_stages" not in tables(engine)
    finally:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE organizations CASCADE"))


def test_public_offers_get_a_publication_date_and_downgrade_removes_phase_10_rows(engine):
    """Revision 0005 dates offers already open and public; going back to 0004 removes what the
    older schema cannot hold (discovery matches, notification consents), then refuses them."""
    config = alembic_config()
    command.downgrade(config, "0004")
    try:
        with engine.begin() as connection:
            org = connection.scalar(text("INSERT INTO organizations (id, name) VALUES (gen_random_uuid(), 'Legacy Org') RETURNING id"))
            for visibility in ("public", "private"):
                connection.execute(
                    text("INSERT INTO job_offers (id, organization_id, source_text, analysis, status, visibility, updated_at) VALUES (gen_random_uuid(), :org, 'Fictional post', '{}', 'open', :visibility, now() - interval '2 days')"),
                    {"org": org, "visibility": visibility},
                )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            dated = connection.execute(text("SELECT visibility, published_at = updated_at, published_at IS NULL FROM job_offers ORDER BY visibility")).all()
            assert [tuple(row) for row in dated] == [("private", None, True), ("public", True, False)]
            user = connection.scalar(text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), 'legacy@example.com', 'x', 'candidate') RETURNING id"))
            connection.execute(text("INSERT INTO consents (id, user_id, purpose, policy_version) VALUES (gen_random_uuid(), :user, 'notifications', 'v'), (gen_random_uuid(), :user, 'processing', 'v')"), {"user": user})
            profile = connection.scalar(text("INSERT INTO candidate_profiles (id, user_id, origin) VALUES (gen_random_uuid(), :user, 'self') RETURNING id"), {"user": user})
            version = connection.scalar(text("INSERT INTO cv_versions (id, candidate_profile_id, number, page_count, extracted_text_enc, parsed_enc) VALUES (gen_random_uuid(), :profile, 1, 1, '\\x00', '\\x00') RETURNING id"), {"profile": profile})
            stage = connection.scalar(text("INSERT INTO pipeline_stages (id, organization_id, key, position) VALUES (gen_random_uuid(), :org, 'new', 1) RETURNING id"), {"org": org})
            job = connection.scalar(text("SELECT id FROM job_offers WHERE visibility = 'public'"))
            connection.execute(
                text("INSERT INTO matches (id, organization_id, job_offer_id, candidate_profile_id, cv_version_id, source, alias_number, status, pipeline_stage_id) VALUES (gen_random_uuid(), :org, :job, :profile, :version, 'discovery', 1, 'pending', :stage)"),
                {"org": org, "job": job, "profile": profile, "version": version, "stage": stage},
            )
        command.downgrade(config, "0004")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM matches")) == 0
            assert connection.scalars(text("SELECT purpose FROM consents")).all() == ["processing"]
        assert not {"offer_coverages", "discovery_opt_outs", "notifications"} & tables(engine)
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(text("INSERT INTO consents (id, user_id, purpose, policy_version) VALUES (gen_random_uuid(), :user, 'notifications', 'v')"), {"user": user})
    finally:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE organizations, users CASCADE"))


def test_models_and_migrations_do_not_drift(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_audit_log_is_append_only_except_for_expired_entries(engine):
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE audit_log RESTART IDENTITY"))
        connection.execute(text("INSERT INTO audit_log (action, at) VALUES ('recent', now()), ('expired', now() - interval '13 months')"))
    for statement in ("UPDATE audit_log SET action = 'changed'", "DELETE FROM audit_log WHERE action = 'recent'"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as connection:
            connection.execute(text(statement))
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM audit_log WHERE action = 'expired'"))
        assert connection.scalars(text("SELECT action FROM audit_log")).all() == ["recent"]


def test_constraints_reject_unknown_roles_and_duplicate_active_consents(engine):
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users CASCADE"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), 'x@example.com', 'h', 'superuser')"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), 'Upper@Example.com', 'h', 'candidate')"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        user = connection.scalar(text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), 'c@example.com', 'h', 'candidate') RETURNING id"))
        for _ in range(2):
            connection.execute(text("INSERT INTO consents (id, user_id, purpose, policy_version) VALUES (gen_random_uuid(), :user, 'marketing', 'v1')"), {"user": user})
