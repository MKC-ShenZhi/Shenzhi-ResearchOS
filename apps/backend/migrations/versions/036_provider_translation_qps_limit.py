"""Keep translation request pacing isolated by provider."""

from alembic import op
import sqlalchemy as sa


revision = '036_provider_translation_qps'
down_revision = '035_translation_provider_usage'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'paper_translation_provider_qps_limit',
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('next_allowed_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('provider'),
    )
    op.execute(sa.text("""
        INSERT INTO paper_translation_provider_qps_limit (provider, next_allowed_at)
        SELECT provider, next_allowed_at
        FROM (
            SELECT providers.provider, paper_translation_rate_limit.next_allowed_at
            FROM unnest(ARRAY['baidu', 'youdao', 'microsoft']::varchar[]) AS providers(provider)
            CROSS JOIN paper_translation_rate_limit
            WHERE paper_translation_rate_limit.id = 1
        ) AS provider_slots
    """))


def downgrade():
    op.drop_table('paper_translation_provider_qps_limit')
