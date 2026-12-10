"""Billing catalog defaults and DB bootstrap helpers."""
from sqlalchemy import select
from app.models.billing import BillingPlanProfileRow, BillingPlanSkuRow
from app.services.agent_entitlements.plans import PLANS
from app.services.agent_entitlements.service import now_utc

CATALOG = {
    plan_id: dict(plan_id=plan_id, name=name, daily_tokens=tokens, amount=amount,
                  currency='CNY', duration_months=1, purchasable=plan_id != 'basic', test_price=True)
    for (plan_id, (name, tokens)), amount in zip(PLANS.items(), (0, 1990, 4990))
}

DEFAULT_PROFILES = {
    'basic': {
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
    },
    'pro': {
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
    },
    'research': {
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
    },
}

DEFAULT_SKUS = [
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
    },
]


async def ensure_default_catalog(db) -> None:
    """Idempotently seed default profiles and SKUs when tables are empty (e.g. fresh test DB)."""
    existing_profiles = (await db.scalars(select(BillingPlanProfileRow.plan_id))).all()
    now = now_utc()
    if not existing_profiles:
        for profile in DEFAULT_PROFILES.values():
            db.add(BillingPlanProfileRow(**profile, updated_at=now, updated_by='system:seed'))
    existing_skus = (await db.scalars(select(BillingPlanSkuRow.sku_id))).all()
    if not existing_skus:
        for sku in DEFAULT_SKUS:
            db.add(BillingPlanSkuRow(**sku, updated_at=now))
    if not existing_profiles or not existing_skus:
        await db.flush()

