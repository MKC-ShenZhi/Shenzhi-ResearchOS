"""Merge payment, unified library and funding acceptance histories."""

revision = '040_merge_acceptance'
down_revision = (
    '038_merge_plan_management',
    '039_folder_appearance',
    '038_knowledge_project_snapshot',
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
