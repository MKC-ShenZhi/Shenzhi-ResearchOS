"""Persist the verified knowledge project directory."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = '038_knowledge_project_snapshot'
down_revision = '037_merge_usage_translation'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'knowledge_project_snapshot',
        sa.Column('source_key', sa.String(64), primary_key=True),
        sa.Column('payload', JSONB(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table('knowledge_project_snapshot')
