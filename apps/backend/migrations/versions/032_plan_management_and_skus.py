"""Add billing_plan_profiles, billing_plan_skus, order sku_id, and release rollout columns."""
from datetime import datetime, timezone
import json
from alembic import op
import sqlalchemy as sa


revision = '032_plan_management_and_skus'
down_revision = '031_usage_projection_started_at'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'billing_plan_profiles',
        sa.Column('plan_id', sa.String(length=32), primary_key=True),
        sa.Column('display_name_zh', sa.String(length=64), nullable=False),
        sa.Column('display_name_en', sa.String(length=64), nullable=False),
        sa.Column('description_zh', sa.String(length=255), nullable=False),
        sa.Column('description_en', sa.String(length=255), nullable=False),
        sa.Column('benefits_json', sa.JSON(), nullable=False),
        sa.Column('features_json', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_by', sa.String(length=255), nullable=True),
    )

    op.create_table(
        'billing_plan_skus',
        sa.Column('sku_id', sa.String(length=64), primary_key=True),
        sa.Column('plan_id', sa.String(length=32), nullable=False),
        sa.Column('billing_cycle', sa.String(length=32), nullable=False),
        sa.Column('duration_months', sa.Integer(), nullable=False),
        sa.Column('amount_fen', sa.Integer(), nullable=False),
        sa.Column('original_amount_fen', sa.Integer(), nullable=True),
        sa.Column('currency', sa.String(length=3), nullable=False, server_default='CNY'),
        sa.Column('badge_text', sa.String(length=64), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('is_standard_monthly', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('amount_fen > 0', name='ck_billing_sku_amount_positive'),
        sa.CheckConstraint('duration_months >= 1 AND duration_months <= 12', name='ck_billing_sku_duration'),
    )
    op.create_index('ix_billing_plan_skus_plan_id', 'billing_plan_skus', ['plan_id'], unique=False)

    op.add_column('billing_orders', sa.Column('sku_id', sa.String(length=64), nullable=True))

    op.add_column('agent_plan_releases', sa.Column('auto_rollout', sa.Boolean(), nullable=False, server_default=sa.text('true')))
    op.add_column('agent_plan_releases', sa.Column('published_by', sa.String(length=255), nullable=True))
    op.add_column('agent_plan_releases', sa.Column('release_note', sa.String(length=255), nullable=True))

    now = datetime.now(timezone.utc)
    profiles = sa.table(
        'billing_plan_profiles',
        sa.column('plan_id', sa.String),
        sa.column('display_name_zh', sa.String),
        sa.column('display_name_en', sa.String),
        sa.column('description_zh', sa.String),
        sa.column('description_en', sa.String),
        sa.column('benefits_json', sa.JSON),
        sa.column('features_json', sa.JSON),
        sa.column('updated_at', sa.DateTime(timezone=True)),
        sa.column('updated_by', sa.String),
    )
    op.bulk_insert(profiles, [
        {
            'plan_id': 'basic',
            'display_name_zh': 'Basic 基础版',
            'display_name_en': 'Basic',
            'description_zh': '为日常阅读与轻量探索准备',
            'description_en': 'For everyday reading and exploration',
            'benefits_json': {
                'zh': ['论文检索，发现相关研究', '浏览学者，了解研究方向', '关注会议，掌握截稿时间', '收藏文献，积累研究素材', 'AI 问答，梳理日常研究思路'],
                'en': ['Search papers and discover related work', 'Explore scholars and research interests', 'Follow conferences and track deadlines', 'Save papers and build your reading collection', 'Think through research questions with AI'],
            },
            'features_json': {'knowledge_graph': False, 'auto_research': False, 'private_paper_limit': 50},
            'updated_at': now,
            'updated_by': 'system:migration',
        },
        {
            'plan_id': 'pro',
            'display_name_zh': 'Pro 专业版',
            'display_name_en': 'Pro',
            'description_zh': '让持续研究拥有更充足的空间',
            'description_en': 'More room for your ongoing research',
            'benefits_json': {
                'zh': ['包含基础版全部功能', '更充足的 AI 用量，探索更从容', '借助 AI 研读文献，梳理关键线索', '围绕课题持续追问，反复推敲'],
                'en': ['Everything in Basic', 'More AI usage and room to explore', 'Read papers with AI and connect key ideas', 'Work through your topic in ongoing conversations'],
            },
            'features_json': {'knowledge_graph': True, 'auto_research': False, 'private_paper_limit': 500},
            'updated_at': now,
            'updated_by': 'system:migration',
        },
        {
            'plan_id': 'research',
            'display_name_zh': 'Research 研究版',
            'display_name_en': 'Research',
            'description_zh': '为高频、深入的研究工作而设',
            'description_en': 'For intensive research workflows',
            'benefits_json': {
                'zh': ['包含专业版全部功能', '解锁 Deep Research，深入研究课题', '更高 AI 额度，支持高频研究工作'],
                'en': ['Everything in Pro', 'Explore your topic with Deep Research', 'Higher AI allowance for intensive research'],
            },
            'features_json': {'knowledge_graph': True, 'auto_research': True, 'private_paper_limit': 5000},
            'updated_at': now,
            'updated_by': 'system:migration',
        },
    ])

    skus = sa.table(
        'billing_plan_skus',
        sa.column('sku_id', sa.String),
        sa.column('plan_id', sa.String),
        sa.column('billing_cycle', sa.String),
        sa.column('duration_months', sa.Integer),
        sa.column('amount_fen', sa.Integer),
        sa.column('original_amount_fen', sa.Integer),
        sa.column('currency', sa.String),
        sa.column('badge_text', sa.String),
        sa.column('enabled', sa.Boolean),
        sa.column('is_standard_monthly', sa.Boolean),
        sa.column('sort_order', sa.Integer),
        sa.column('updated_at', sa.DateTime(timezone=True)),
    )
    op.bulk_insert(skus, [
        {
            'sku_id': 'pro_monthly',
            'plan_id': 'pro',
            'billing_cycle': 'monthly',
            'duration_months': 1,
            'amount_fen': 1990,
            'original_amount_fen': None,
            'currency': 'CNY',
            'badge_text': None,
            'enabled': True,
            'is_standard_monthly': True,
            'sort_order': 10,
            'updated_at': now,
        },
        {
            'sku_id': 'research_monthly',
            'plan_id': 'research',
            'billing_cycle': 'monthly',
            'duration_months': 1,
            'amount_fen': 4990,
            'original_amount_fen': None,
            'currency': 'CNY',
            'badge_text': None,
            'enabled': True,
            'is_standard_monthly': True,
            'sort_order': 10,
            'updated_at': now,
        },
    ])


def downgrade():
    op.drop_column('agent_plan_releases', 'release_note')
    op.drop_column('agent_plan_releases', 'published_by')
    op.drop_column('agent_plan_releases', 'auto_rollout')
    op.drop_column('billing_orders', 'sku_id')
    op.drop_index('ix_billing_plan_skus_plan_id', table_name='billing_plan_skus')
    op.drop_table('billing_plan_skus')
    op.drop_table('billing_plan_profiles')
