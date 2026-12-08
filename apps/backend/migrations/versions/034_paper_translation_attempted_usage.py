"""Track provider-attempted translation characters for conservative billing."""

from alembic import op
import sqlalchemy as sa


revision = '034_translation_attempt_usage'
down_revision = '033_paper_translation_rate_limit'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'paper_translation_usage',
        sa.Column('attempted_characters', sa.Integer(), nullable=False, server_default='0'),
    )
    op.add_column(
        'paper_translation_usage',
        sa.Column('succeeded_characters', sa.Integer(), nullable=False, server_default='0'),
    )
    op.drop_constraint('ck_paper_translation_usage_status', 'paper_translation_usage', type_='check')
    op.create_check_constraint(
        'ck_paper_translation_usage_status',
        'paper_translation_usage',
        "status IN ('reserved', 'succeeded', 'attempted', 'failed')",
    )
    op.create_check_constraint(
        'ck_paper_translation_usage_attempted_characters',
        'paper_translation_usage',
        'attempted_characters >= 0 AND attempted_characters <= characters AND succeeded_characters >= 0 AND succeeded_characters <= attempted_characters',
    )


def downgrade():
    # Older code cannot represent a partial/unknown provider outcome. Keep those
    # rows quota-conservative by counting the original reservation as succeeded.
    op.execute("UPDATE paper_translation_usage SET status = 'succeeded' WHERE status = 'attempted'")
    op.drop_constraint(
        'ck_paper_translation_usage_attempted_characters',
        'paper_translation_usage',
        type_='check',
    )
    op.drop_constraint('ck_paper_translation_usage_status', 'paper_translation_usage', type_='check')
    op.create_check_constraint(
        'ck_paper_translation_usage_status',
        'paper_translation_usage',
        "status IN ('reserved', 'succeeded', 'failed')",
    )
    op.drop_column('paper_translation_usage', 'succeeded_characters')
    op.drop_column('paper_translation_usage', 'attempted_characters')
