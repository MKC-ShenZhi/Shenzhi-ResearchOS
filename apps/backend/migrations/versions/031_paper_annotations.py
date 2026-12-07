"""Persist per-user PDF highlights and anchored notes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '031_paper_annotations'
down_revision = '030_merge_billing_message'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'paper_annotations',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('paper_id', sa.Text(), nullable=False),
        sa.Column('page_number', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('selected_text', sa.Text(), nullable=False),
        sa.Column('note_content', sa.Text(), nullable=True),
        sa.Column('color', sa.String(16), server_default='yellow', nullable=False),
        sa.Column('anchor', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('document_fingerprint', sa.String(128), nullable=True),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('page_number > 0', name='ck_paper_annotations_page_positive'),
        sa.CheckConstraint("kind IN ('highlight', 'note')", name='ck_paper_annotations_kind'),
        sa.CheckConstraint("color IN ('yellow', 'green', 'blue', 'pink', 'purple')", name='ck_paper_annotations_color'),
        sa.CheckConstraint('length(btrim(selected_text)) > 0 AND length(selected_text) <= 20000', name='ck_paper_annotations_text'),
        sa.CheckConstraint('note_content IS NULL OR length(note_content) <= 20000', name='ck_paper_annotations_note_length'),
        sa.CheckConstraint('version > 0', name='ck_paper_annotations_version'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('idx_paper_annotations_user_paper_page_created', 'paper_annotations', ['user_id', 'paper_id', 'page_number', sa.text('created_at DESC'), sa.text('id DESC')])
    op.create_index('idx_paper_annotations_user_paper_updated', 'paper_annotations', ['user_id', 'paper_id', sa.text('updated_at DESC'), sa.text('id DESC')])


def downgrade():
    op.drop_index('idx_paper_annotations_user_paper_updated', table_name='paper_annotations')
    op.drop_index('idx_paper_annotations_user_paper_page_created', table_name='paper_annotations')
    op.drop_table('paper_annotations')
