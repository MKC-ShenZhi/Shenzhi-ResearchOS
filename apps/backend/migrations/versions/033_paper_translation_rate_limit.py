"""Share Baidu translation request pacing across Backend instances."""

from alembic import op
import sqlalchemy as sa


revision = '033_paper_translation_rate_limit'
down_revision = '032_paper_translation_usage'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'paper_translation_rate_limit',
        sa.Column('id', sa.SmallInteger(), nullable=False),
        sa.Column('next_allowed_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('id = 1', name='ck_paper_translation_rate_limit_singleton'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.execute(sa.text("INSERT INTO paper_translation_rate_limit (id, next_allowed_at) VALUES (1, now())"))


def downgrade():
    op.drop_table('paper_translation_rate_limit')
