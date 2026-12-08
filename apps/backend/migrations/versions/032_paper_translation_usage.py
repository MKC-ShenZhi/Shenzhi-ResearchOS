"""Persist paper translation quota reservations across Backend instances."""

from alembic import op
import sqlalchemy as sa


revision = '032_paper_translation_usage'
down_revision = '031_paper_annotations'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'paper_translation_usage',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('characters', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('characters > 0', name='ck_paper_translation_usage_characters_positive'),
        sa.CheckConstraint("status IN ('reserved', 'succeeded', 'failed')", name='ck_paper_translation_usage_status'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'idx_paper_translation_usage_user_created',
        'paper_translation_usage',
        ['user_id', 'created_at'],
    )


def downgrade():
    op.drop_index('idx_paper_translation_usage_user_created', table_name='paper_translation_usage')
    op.drop_table('paper_translation_usage')
