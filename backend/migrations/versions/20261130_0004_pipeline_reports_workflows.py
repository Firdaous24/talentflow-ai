"""Pipeline (configurable stages, explicit moves and their history), PDF evidence
reports rendered by the worker, and LangGraph evidence reviews persisted per match.

Every existing organization receives the four default stages and every existing
match enters its organization's first stage, then `matches.pipeline_stage_id`
becomes NOT NULL. The downgrade drops the new tables and columns; reports, runs
and move history did not exist before this revision.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30 22:38:20.745842
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('pipeline_stages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('key', sa.String(length=16), nullable=True),
    sa.Column('name', sa.String(length=60), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("key IS NULL OR key IN ('new', 'shortlisted', 'interview', 'decision')", name=op.f('ck_pipeline_stages_key')),
    sa.CheckConstraint('key IS NOT NULL OR name IS NOT NULL', name=op.f('ck_pipeline_stages_labelled')),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_pipeline_stages_organization_id_organizations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pipeline_stages')),
    sa.UniqueConstraint('organization_id', 'key', name=op.f('uq_pipeline_stages_organization_id_key'))
    )
    op.create_index(op.f('ix_pipeline_stages_organization_id'), 'pipeline_stages', ['organization_id'], unique=False)
    op.create_table('evidence_reports',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('match_id', sa.Uuid(), nullable=False),
    sa.Column('cv_version_id', sa.Uuid(), nullable=False),
    sa.Column('requested_by', sa.Uuid(), nullable=True),
    sa.Column('locale', sa.String(length=8), nullable=False),
    sa.Column('include_identity', sa.Boolean(), nullable=False),
    sa.Column('match_computed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=16), server_default='queued', nullable=False),
    sa.Column('error_code', sa.String(length=64), nullable=True),
    sa.Column('pdf_enc', sa.LargeBinary(), nullable=True),
    sa.Column('page_count', sa.SmallInteger(), nullable=True),
    sa.Column('attempts', sa.SmallInteger(), server_default='0', nullable=False),
    sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("locale IN ('fr', 'en')", name=op.f('ck_evidence_reports_locale')),
    sa.CheckConstraint("status <> 'ready' OR pdf_enc IS NOT NULL", name=op.f('ck_evidence_reports_ready_has_pdf')),
    sa.CheckConstraint("status IN ('queued', 'rendering', 'ready', 'failed')", name=op.f('ck_evidence_reports_status')),
    sa.ForeignKeyConstraint(['cv_version_id'], ['cv_versions.id'], name=op.f('fk_evidence_reports_cv_version_id_cv_versions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['match_id'], ['matches.id'], name=op.f('fk_evidence_reports_match_id_matches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_evidence_reports_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], name=op.f('fk_evidence_reports_requested_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evidence_reports'))
    )
    op.create_index(op.f('ix_evidence_reports_cv_version_id'), 'evidence_reports', ['cv_version_id'], unique=False)
    op.create_index(op.f('ix_evidence_reports_expires_at'), 'evidence_reports', ['expires_at'], unique=False)
    op.create_index(op.f('ix_evidence_reports_match_id'), 'evidence_reports', ['match_id'], unique=False)
    op.create_index(op.f('ix_evidence_reports_organization_id'), 'evidence_reports', ['organization_id'], unique=False)
    op.create_index('ix_evidence_reports_queue', 'evidence_reports', ['status', 'created_at'], unique=False)
    op.create_table('pipeline_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('match_id', sa.Uuid(), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=True),
    sa.Column('from_stage_id', sa.Uuid(), nullable=True),
    sa.Column('to_stage_id', sa.Uuid(), nullable=True),
    sa.Column('from_key', sa.String(length=16), nullable=True),
    sa.Column('from_name', sa.String(length=60), nullable=True),
    sa.Column('to_key', sa.String(length=16), nullable=True),
    sa.Column('to_name', sa.String(length=60), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_pipeline_events_actor_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['from_stage_id'], ['pipeline_stages.id'], name=op.f('fk_pipeline_events_from_stage_id_pipeline_stages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['match_id'], ['matches.id'], name=op.f('fk_pipeline_events_match_id_matches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_pipeline_events_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['to_stage_id'], ['pipeline_stages.id'], name=op.f('fk_pipeline_events_to_stage_id_pipeline_stages'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pipeline_events'))
    )
    op.create_index(op.f('ix_pipeline_events_match_id'), 'pipeline_events', ['match_id'], unique=False)
    op.create_index(op.f('ix_pipeline_events_organization_id'), 'pipeline_events', ['organization_id'], unique=False)
    op.create_table('workflow_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('match_id', sa.Uuid(), nullable=False),
    sa.Column('cv_version_id', sa.Uuid(), nullable=False),
    sa.Column('started_by', sa.Uuid(), nullable=True),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('current_node', sa.String(length=32), nullable=True),
    sa.Column('snapshot_hash', sa.String(length=64), nullable=False),
    sa.Column('state_enc', sa.LargeBinary(), nullable=True),
    sa.Column('acknowledged_by', sa.Uuid(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('waiting_for_review', 'completed', 'blocked', 'failed', 'cancelled', 'stale')", name=op.f('ck_workflow_runs_status')),
    sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], name=op.f('fk_workflow_runs_acknowledged_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['cv_version_id'], ['cv_versions.id'], name=op.f('fk_workflow_runs_cv_version_id_cv_versions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['match_id'], ['matches.id'], name=op.f('fk_workflow_runs_match_id_matches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_workflow_runs_organization_id_organizations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['started_by'], ['users.id'], name=op.f('fk_workflow_runs_started_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_runs'))
    )
    op.create_index(op.f('ix_workflow_runs_cv_version_id'), 'workflow_runs', ['cv_version_id'], unique=False)
    op.create_index(op.f('ix_workflow_runs_match_id'), 'workflow_runs', ['match_id'], unique=False)
    op.create_index(op.f('ix_workflow_runs_organization_id'), 'workflow_runs', ['organization_id'], unique=False)
    op.add_column('matches', sa.Column('pipeline_stage_id', sa.Uuid(), nullable=True))
    op.add_column('matches', sa.Column('stage_changed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    # Default stages for every organization, then every existing match in the first one.
    op.execute(
        "INSERT INTO pipeline_stages (id, organization_id, key, position) "
        "SELECT gen_random_uuid(), organizations.id, stage.key, stage.position FROM organizations "
        "CROSS JOIN (VALUES ('new', 1), ('shortlisted', 2), ('interview', 3), ('decision', 4)) AS stage(key, position)"
    )
    op.execute(
        "UPDATE matches SET pipeline_stage_id = pipeline_stages.id, stage_changed_at = matches.created_at FROM pipeline_stages "
        "WHERE pipeline_stages.organization_id = matches.organization_id AND pipeline_stages.key = 'new'"
    )
    op.alter_column('matches', 'pipeline_stage_id', existing_type=sa.Uuid(), nullable=False)
    op.create_index(op.f('ix_matches_pipeline_stage_id'), 'matches', ['pipeline_stage_id'], unique=False)
    op.create_foreign_key(op.f('fk_matches_pipeline_stage_id_pipeline_stages'), 'matches', 'pipeline_stages', ['pipeline_stage_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint(op.f('fk_matches_pipeline_stage_id_pipeline_stages'), 'matches', type_='foreignkey')
    op.drop_index(op.f('ix_matches_pipeline_stage_id'), table_name='matches')
    op.drop_column('matches', 'stage_changed_at')
    op.drop_column('matches', 'pipeline_stage_id')
    op.drop_index(op.f('ix_workflow_runs_organization_id'), table_name='workflow_runs')
    op.drop_index(op.f('ix_workflow_runs_match_id'), table_name='workflow_runs')
    op.drop_index(op.f('ix_workflow_runs_cv_version_id'), table_name='workflow_runs')
    op.drop_table('workflow_runs')
    op.drop_index(op.f('ix_pipeline_events_organization_id'), table_name='pipeline_events')
    op.drop_index(op.f('ix_pipeline_events_match_id'), table_name='pipeline_events')
    op.drop_table('pipeline_events')
    op.drop_index('ix_evidence_reports_queue', table_name='evidence_reports')
    op.drop_index(op.f('ix_evidence_reports_organization_id'), table_name='evidence_reports')
    op.drop_index(op.f('ix_evidence_reports_match_id'), table_name='evidence_reports')
    op.drop_index(op.f('ix_evidence_reports_expires_at'), table_name='evidence_reports')
    op.drop_index(op.f('ix_evidence_reports_cv_version_id'), table_name='evidence_reports')
    op.drop_table('evidence_reports')
    op.drop_index(op.f('ix_pipeline_stages_organization_id'), table_name='pipeline_stages')
    op.drop_table('pipeline_stages')
