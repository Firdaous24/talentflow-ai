"""Arabic locale, mandatory second factor for recruiters, inactivity notice (phase 11).

- `users.locale` accepts `ar` (Arabic interface and e-mails); evidence reports keep `fr`/`en`;
- TOTP second factor: sealed secret, activation date, last accepted time step (no replay),
  per-session verification and single-use recovery codes (keyed hashes only);
- `users.inactivity_notice_at`: the 30-day notice before an inactive candidate account is
  deleted (design §5.4).

The downgrade drops the new columns and table and turns Arabic accounts back to French,
which the older schema can hold.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02 03:06:26.116468
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f('ck_users_locale'), 'users', type_='check')
    op.create_check_constraint(op.f('ck_users_locale'), 'users', "locale IN ('fr', 'en', 'ar')")
    op.create_table('mfa_recovery_codes',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('code_hash', sa.LargeBinary(length=32), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_mfa_recovery_codes_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_mfa_recovery_codes')),
    sa.UniqueConstraint('code_hash', name=op.f('uq_mfa_recovery_codes_code_hash'))
    )
    op.create_index(op.f('ix_mfa_recovery_codes_user_id'), 'mfa_recovery_codes', ['user_id'], unique=False)
    op.add_column('sessions', sa.Column('mfa_verified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('mfa_secret_enc', sa.LargeBinary(), nullable=True))
    op.add_column('users', sa.Column('mfa_enabled_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('mfa_last_step', sa.BigInteger(), nullable=True))
    op.add_column('users', sa.Column('inactivity_notice_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'inactivity_notice_at')
    op.drop_column('users', 'mfa_last_step')
    op.drop_column('users', 'mfa_enabled_at')
    op.drop_column('users', 'mfa_secret_enc')
    op.drop_column('sessions', 'mfa_verified_at')
    op.drop_index(op.f('ix_mfa_recovery_codes_user_id'), table_name='mfa_recovery_codes')
    op.drop_table('mfa_recovery_codes')
    op.execute("UPDATE users SET locale = 'fr' WHERE locale = 'ar'")
    op.drop_constraint(op.f('ck_users_locale'), 'users', type_='check')
    op.create_check_constraint(op.f('ck_users_locale'), 'users', "locale IN ('fr', 'en')")
