"""Add structured started_at column and index on agent_usage_projections."""
from alembic import op
import sqlalchemy as sa


revision = '031_usage_projection_started_at'
down_revision = '030_merge_billing_message'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('agent_usage_projections', sa.Column('started_at', sa.DateTime(timezone=True), nullable=True))
    if op.get_bind().dialect.name == 'postgresql':
        op.execute(
            "UPDATE agent_usage_projections "
            "SET started_at = (payload->>'started_at')::timestamptz "
            "WHERE started_at IS NULL "
            "AND (payload->>'started_at') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T'"
        )
    op.create_index(
        'ix_agent_usage_projections_started_at',
        'agent_usage_projections',
        ['started_at'],
        unique=False,
    )


def downgrade():
    op.drop_index('ix_agent_usage_projections_started_at', table_name='agent_usage_projections')
    op.drop_column('agent_usage_projections', 'started_at')
