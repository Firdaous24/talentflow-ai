"""Discovery, recommendations and in-app notifications (phase 10).

- `offer_coverages`: the coverage of open, public offers by registered candidates'
  confirmed CVs, shared by the candidate's recommendations and the organization's
  discovery (comparisons sealed with the CV version's key, counts in clear);
- `discovery_opt_outs`: offers a candidate left, never proposed to them again;
- `notifications`: in-app only, created under the `notifications` consent;
- `job_offers.published_at`; `matches.source` accepts `discovery`; `consents.purpose`
  accepts `notifications`.

Offers already open and public are treated as published at their last update. The
downgrade drops the new tables and column, and removes what the older schema cannot
hold: matches added through discovery and `notifications` consents.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01 01:36:49.849501
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_PURPOSES = "purpose IN ('processing', 'recruiter_visibility', 'model_assistance', 'marketing')"
NEW_PURPOSES = "purpose IN ('processing', 'recruiter_visibility', 'model_assistance', 'marketing', 'notifications')"
OLD_SOURCES = "source IN ('import', 'application')"
NEW_SOURCES = "source IN ('import', 'application', 'discovery')"


def upgrade() -> None:
    op.drop_constraint(op.f('ck_consents_purpose'), 'consents', type_='check')
    op.create_check_constraint(op.f('ck_consents_purpose'), 'consents', NEW_PURPOSES)
    op.drop_constraint(op.f('ck_matches_source'), 'matches', type_='check')
    op.create_check_constraint(op.f('ck_matches_source'), 'matches', NEW_SOURCES)
    op.add_column('job_offers', sa.Column('published_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE job_offers SET published_at = updated_at WHERE organization_id IS NOT NULL AND status = 'open' AND visibility = 'public'")

    op.create_table('discovery_opt_outs',
    sa.Column('candidate_profile_id', sa.Uuid(), nullable=False),
    sa.Column('job_offer_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['candidate_profile_id'], ['candidate_profiles.id'], name=op.f('fk_discovery_opt_outs_candidate_profile_id_candidate_profiles'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_offer_id'], ['job_offers.id'], name=op.f('fk_discovery_opt_outs_job_offer_id_job_offers'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('candidate_profile_id', 'job_offer_id', name=op.f('pk_discovery_opt_outs'))
    )
    op.create_index(op.f('ix_discovery_opt_outs_job_offer_id'), 'discovery_opt_outs', ['job_offer_id'], unique=False)
    op.create_table('offer_coverages',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('job_offer_id', sa.Uuid(), nullable=False),
    sa.Column('candidate_profile_id', sa.Uuid(), nullable=False),
    sa.Column('cv_version_id', sa.Uuid(), nullable=False),
    sa.Column('criteria_confirmed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=16), server_default='pending', nullable=False),
    sa.Column('comparison_enc', sa.LargeBinary(), nullable=True),
    sa.Column('required_documented', sa.Integer(), nullable=True),
    sa.Column('required_total', sa.Integer(), nullable=True),
    sa.Column('preferred_documented', sa.Integer(), nullable=True),
    sa.Column('preferred_total', sa.Integer(), nullable=True),
    sa.Column('needs_review_count', sa.Integer(), nullable=True),
    sa.Column('computed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('announced', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('alias_number', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status = 'pending' OR (comparison_enc IS NOT NULL AND required_total IS NOT NULL)", name=op.f('ck_offer_coverages_current_has_counts')),
    sa.CheckConstraint("status IN ('pending', 'current')", name=op.f('ck_offer_coverages_status')),
    sa.ForeignKeyConstraint(['candidate_profile_id'], ['candidate_profiles.id'], name=op.f('fk_offer_coverages_candidate_profile_id_candidate_profiles'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['cv_version_id'], ['cv_versions.id'], name=op.f('fk_offer_coverages_cv_version_id_cv_versions'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_offer_id'], ['job_offers.id'], name=op.f('fk_offer_coverages_job_offer_id_job_offers'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_offer_coverages')),
    sa.UniqueConstraint('job_offer_id', 'alias_number', name=op.f('uq_offer_coverages_job_offer_id_alias_number')),
    sa.UniqueConstraint('job_offer_id', 'candidate_profile_id', name=op.f('uq_offer_coverages_job_offer_id_candidate_profile_id'))
    )
    op.create_index(op.f('ix_offer_coverages_candidate_profile_id'), 'offer_coverages', ['candidate_profile_id'], unique=False)
    op.create_index(op.f('ix_offer_coverages_cv_version_id'), 'offer_coverages', ['cv_version_id'], unique=False)
    op.create_index(op.f('ix_offer_coverages_job_offer_id'), 'offer_coverages', ['job_offer_id'], unique=False)
    op.create_index('ix_offer_coverages_queue', 'offer_coverages', ['status', 'created_at'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('job_offer_id', sa.Uuid(), nullable=True),
    sa.Column('match_id', sa.Uuid(), nullable=True),
    sa.Column('dedupe_key', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind IN ('offer_published', 'profile_added', 'application_received')", name=op.f('ck_notifications_kind')),
    sa.ForeignKeyConstraint(['job_offer_id'], ['job_offers.id'], name=op.f('fk_notifications_job_offer_id_job_offers'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['match_id'], ['matches.id'], name=op.f('fk_notifications_match_id_matches'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notifications_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications')),
    sa.UniqueConstraint('user_id', 'dedupe_key', name=op.f('uq_notifications_user_id_dedupe_key'))
    )
    op.create_index(op.f('ix_notifications_created_at'), 'notifications', ['created_at'], unique=False)
    op.create_index(op.f('ix_notifications_job_offer_id'), 'notifications', ['job_offer_id'], unique=False)
    op.create_index(op.f('ix_notifications_match_id'), 'notifications', ['match_id'], unique=False)
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_notifications_user_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_match_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_job_offer_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_created_at'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('ix_offer_coverages_queue', table_name='offer_coverages')
    op.drop_index(op.f('ix_offer_coverages_job_offer_id'), table_name='offer_coverages')
    op.drop_index(op.f('ix_offer_coverages_cv_version_id'), table_name='offer_coverages')
    op.drop_index(op.f('ix_offer_coverages_candidate_profile_id'), table_name='offer_coverages')
    op.drop_table('offer_coverages')
    op.drop_index(op.f('ix_discovery_opt_outs_job_offer_id'), table_name='discovery_opt_outs')
    op.drop_table('discovery_opt_outs')
    op.drop_column('job_offers', 'published_at')
    # The older schema cannot hold these rows: matches added through discovery, notification consents.
    op.execute("DELETE FROM matches WHERE source = 'discovery'")
    op.drop_constraint(op.f('ck_matches_source'), 'matches', type_='check')
    op.create_check_constraint(op.f('ck_matches_source'), 'matches', OLD_SOURCES)
    op.execute("DELETE FROM consents WHERE purpose = 'notifications'")
    op.drop_constraint(op.f('ck_consents_purpose'), 'consents', type_='check')
    op.create_check_constraint(op.f('ck_consents_purpose'), 'consents', OLD_PURPOSES)
