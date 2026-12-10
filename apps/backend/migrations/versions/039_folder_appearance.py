"""Store optional preset identifiers for custom collection folder appearance."""
from alembic import op
import sqlalchemy as sa

revision = '039_folder_appearance'
down_revision = '038_unified_library'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing folders retain NULL and use the frontend's neutral defaults.
    op.add_column('collection_folders', sa.Column('icon_key', sa.Text(), nullable=True))
    op.add_column('collection_folders', sa.Column('color_key', sa.Text(), nullable=True))
    op.create_check_constraint('ck_collection_folders_system_appearance', 'collection_folders',
                               'NOT is_default OR (icon_key IS NULL AND color_key IS NULL)')


def downgrade() -> None:
    op.drop_constraint('ck_collection_folders_system_appearance', 'collection_folders', type_='check')
    op.drop_column('collection_folders', 'color_key')
    op.drop_column('collection_folders', 'icon_key')
