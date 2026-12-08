"""Persist provider monthly usage and character-rate reservations."""

from alembic import op
import sqlalchemy as sa


revision = '035_translation_provider_usage'
down_revision = '034_translation_attempt_usage'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'paper_translation_provider_usage',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('billing_month', sa.Date(), nullable=False),
        sa.Column('characters', sa.Integer(), nullable=False),
        sa.Column('attempted_characters', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('succeeded_characters', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.CheckConstraint('characters > 0', name='ck_paper_translation_provider_usage_characters_positive'),
        sa.CheckConstraint(
            'attempted_characters >= 0 AND attempted_characters <= characters AND '
            'succeeded_characters >= 0 AND succeeded_characters <= attempted_characters',
            name='ck_paper_translation_provider_usage_attempted_characters',
        ),
        sa.CheckConstraint(
            "status IN ('reserved', 'succeeded', 'attempted', 'failed')",
            name='ck_paper_translation_provider_usage_status',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'idx_paper_translation_provider_usage_month',
        'paper_translation_provider_usage',
        ['provider', 'billing_month'],
    )
    op.create_table(
        'paper_translation_provider_rate_usage',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('characters', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('characters > 0', name='ck_paper_translation_provider_rate_characters_positive'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'idx_paper_translation_provider_rate_created',
        'paper_translation_provider_rate_usage',
        ['provider', 'created_at'],
    )


def downgrade():
    op.drop_index('idx_paper_translation_provider_rate_created', table_name='paper_translation_provider_rate_usage')
    op.drop_table('paper_translation_provider_rate_usage')
    op.drop_index('idx_paper_translation_provider_usage_month', table_name='paper_translation_provider_usage')
    op.drop_table('paper_translation_provider_usage')
