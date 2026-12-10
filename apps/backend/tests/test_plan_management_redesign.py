"""Tests for visual plan publishing, Skill limits, lazy rollout, multi-cycle SKUs, and pool_balance."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from agent_contracts.canonical import digest
from agent_contracts.v2 import ModelIdentity, SkillIdentity, ToolIdentity
from app.models.agent_entitlements import EntitlementPolicyRow, OwnerEntitlementRow, PlanReleaseRow, WindowCounterRow
from app.models.billing import BillingPlanProfileRow, BillingPlanSkuRow
from app.schemas.admin_plans import SkillLimitConfig, VisualPlanConfig, VisualPublishPlans, VisualPublishPreview
from app.schemas.billing import AdminBillingCatalogUpdate, AdminBillingProfile, AdminBillingSku
from app.services.agent_entitlements.admin import pool_balance, preview_visual_publish, publish_visual
from app.services.agent_entitlements.lifecycle import reconcile_owner
from app.services.agent_entitlements.plans import build
from app.services.agent_entitlements.policy import EntitlementRule
from app.services.agent_entitlements.service import EntitlementError
from app.services.billing import service as billing_service


def _sample_export():
    m1 = ModelIdentity(schema_version=1, kind='model', capability_id='model:openlux/deepseek-v4.1-flash',
                       provider_id='openlux', registry_model_id='openlux/deepseek-v4.1-flash',
                       upstream_model='deepseek-v4.1-flash', configuration_release_digest='sha256:' + '1' * 64,
                       dependency_digests=[])
    m2 = ModelIdentity(schema_version=1, kind='model', capability_id='model:openlux/kimi-k2.6',
                       provider_id='openlux', registry_model_id='openlux/kimi-k2.6',
                       upstream_model='kimi-k2.6', configuration_release_digest='sha256:' + '2' * 64,
                       dependency_digests=[])
    t1 = ToolIdentity(schema_version=1, kind='tool', capability_id='tool:paper_search',
                      implementation_build_digest='sha256:' + '3' * 64,
                      parameter_schema_digest='sha256:' + '4' * 64, dependency_digests=[])
    s1 = SkillIdentity(schema_version=1, kind='skill', capability_id='skill:deep-research',
                       resource_content_digest='sha256:' + '5' * 64, dependency_digests=[])
    caps = [
        {'identity': m1.model_dump(mode='json'), 'version': digest(m1.model_dump(mode='json'))},
        {'identity': m2.model_dump(mode='json'), 'version': digest(m2.model_dump(mode='json'))},
        {'identity': t1.model_dump(mode='json'), 'version': digest(t1.model_dump(mode='json'))},
        {'identity': s1.model_dump(mode='json'), 'version': digest(s1.model_dump(mode='json'))},
    ]
    return {
        'schema_version': 1,
        'capabilities': caps,
        'skill_metadata': {'skill:deep-research': {'owned_tools': [], 'dependencies': ['tool:paper_search']}},
        'models': [
            {'capability_id': m1.capability_id, 'model_id': 'openlux/deepseek-v4.1-flash', 'label': 'DeepSeek Flash', 'provider_id': 'openlux', 'enabled': True, 'version': caps[0]['version']},
            {'capability_id': m2.capability_id, 'model_id': 'openlux/kimi-k2.6', 'label': 'Kimi', 'provider_id': 'openlux', 'enabled': True, 'version': caps[1]['version']},
        ],
        'tools': [
            {'capability_id': t1.capability_id, 'name': 'paper_search', 'layer': 'shared', 'description': 'Search', 'version': caps[2]['version']},
        ],
        'skills': [
            {'capability_id': s1.capability_id, 'name': 'deep-research', 'label': 'Deep Research', 'description': 'DR', 'owned_tools': [], 'dependencies': ['tool:paper_search'], 'version': caps[3]['version']},
        ],
    }


class _FakeDb:
    """Minimal async session mock for unit testing policy/billing services."""
    def __init__(self):
        self.bind = MagicMock()
        self.bind.dialect.name = 'sqlite'
        self.policies: dict[str, EntitlementPolicyRow] = {}
        self.releases: dict[str, PlanReleaseRow] = {}
        self.owners: dict[str, OwnerEntitlementRow] = {}
        self.windows: dict[str, WindowCounterRow] = {}
        self.profiles: dict[str, BillingPlanProfileRow] = {}
        self.skus: dict[str, BillingPlanSkuRow] = {}
        self.added: list = []

    def add(self, obj):
        self.added.append(obj)
        if isinstance(obj, EntitlementPolicyRow):
            self.policies[obj.policy_revision] = obj
        elif isinstance(obj, PlanReleaseRow):
            self.releases[obj.plan_id] = obj
        elif isinstance(obj, OwnerEntitlementRow):
            self.owners[obj.owner_id] = obj
        elif isinstance(obj, WindowCounterRow):
            self.windows[obj.window_id] = obj
        elif isinstance(obj, BillingPlanProfileRow):
            self.profiles[obj.plan_id] = obj
        elif isinstance(obj, BillingPlanSkuRow):
            self.skus[obj.sku_id] = obj

    async def delete(self, obj):
        if isinstance(obj, BillingPlanSkuRow):
            self.skus.pop(obj.sku_id, None)

    async def flush(self):
        return None

    async def get(self, cls, key):
        if cls is EntitlementPolicyRow:
            return self.policies.get(key)
        if cls is PlanReleaseRow:
            return self.releases.get(key)
        if cls is OwnerEntitlementRow:
            return self.owners.get(key)
        if cls is WindowCounterRow:
            return self.windows.get(key)
        if cls is BillingPlanProfileRow:
            return self.profiles.get(key)
        if cls is BillingPlanSkuRow:
            return self.skus.get(key)
        return None

    async def scalar(self, stmt):
        text_sql = str(stmt)
        if 'agent_owner_entitlements' in text_sql:
            return next(iter(self.owners.values()), None)
        return None

    async def scalars(self, stmt):
        text_sql = str(stmt)
        res = MagicMock()
        if 'agent_entitlement_windows' in text_sql:
            res.all.return_value = list(self.windows.values())
        elif 'agent_owner_entitlements' in text_sql:
            res.all.return_value = list(self.owners.values())
        elif 'billing_plan_profiles' in text_sql:
            res.all.return_value = list(self.profiles.values())
        elif 'billing_plan_skus' in text_sql:
            res.all.return_value = list(self.skus.values())
        else:
            res.all.return_value = []
        return res


class PlanManagementRedesignTests(unittest.IsolatedAsyncioTestCase):
    def test_monthly_natural_window_and_skill_limit_rule(self):
        rule = EntitlementRule(
            schema_version=1,
            rule_id='skill-limit:deep-research',
            metric='attempted_units',
            unit='activation',
            capability_id='skill:deep-research',
            purpose='skill_activation',
            limit_units=10,
            reservation_units=1,
            call_upper_bound=1,
            accounting_basis='trusted_start',
            window_type='natural',
            natural_period='month',
            duration_seconds=None,
            timezone='Asia/Shanghai',
            anchor=None,
            quota_pool='skill-limit-month:deep-research',
        )
        now = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        w = rule.window('user:u1', 'research-v1-r1', now)
        self.assertEqual(w.start.day, 1)
        self.assertEqual(w.start.month, 12)
        self.assertEqual(w.end.month, 1)
        self.assertEqual(w.end.year, 2027)

        export = _sample_export()
        budgets = {
            'model:openlux/deepseek-v4.1-flash': {
                'schema_version': 1, 'input_basis': 'risk_assessed_utf8_v1',
                'input_overhead_tokens': 1024, 'input_bytes_per_token': 2,
                'context_window_tokens': 4096, 'max_output_tokens': 4096,
                'output_limit_semantics': 'completion_including_reasoning',
            }
        }
        bundle = build(
            export, release='test-r1', model_budgets=budgets, risk_profile='test-risk',
            skill_plans={'skill:deep-research': ['research']},
            daily_limits={'basic': 150000, 'pro': 800000, 'research': 2500000},
            model_plans={
                'basic': ['model:openlux/deepseek-v4.1-flash'],
                'pro': ['model:openlux/deepseek-v4.1-flash', 'model:openlux/kimi-k2.6'],
                'research': ['model:openlux/deepseek-v4.1-flash', 'model:openlux/kimi-k2.6'],
            },
            skill_limits={'research': {'skill:deep-research': {'period': 'month', 'limit': 10}}},
        )
        by_plan = {p['plan_id']: p for p in bundle['policies']}
        basic_caps = {c['capability_id'] for c in by_plan['basic']['permission_snapshot']['capabilities']}
        self.assertNotIn('model:openlux/kimi-k2.6', basic_caps)
        res_rules = {r['rule_id']: r for r in by_plan['research']['rules']}
        self.assertEqual(res_rules['daily-tokens']['limit_units'], 2500000)
        self.assertEqual(res_rules['skill-limit:deep-research']['natural_period'], 'month')
        self.assertEqual(res_rules['skill-limit:deep-research']['limit_units'], 10)

    async def test_visual_publish_diff_pool_balance_and_lazy_rollout(self):
        export = _sample_export()
        db = _FakeDb()
        body1 = VisualPublishPlans(
            operation_id='op-visual-001',
            reason='initial visual publish',
            release='r1',
            plans={
                'basic': VisualPlanConfig(daily_tokens=200000, models=['model:openlux/deepseek-v4.1-flash'], skills=[]),
                'pro': VisualPlanConfig(daily_tokens=1000000, models=['model:openlux/deepseek-v4.1-flash'], skills=[]),
                'research': VisualPlanConfig(
                    daily_tokens=3000000,
                    models=['model:openlux/deepseek-v4.1-flash', 'model:openlux/kimi-k2.6'],
                    skills=['skill:deep-research'],
                    skill_limits={'skill:deep-research': SkillLimitConfig(period='month', limit=10)},
                ),
            },
            auto_rollout=True,
        )
        res1 = await publish_visual(db, body1, 'local-admin:ops', export)
        self.assertEqual(res1['revisions']['pro'], 'pro-v1-r1')

        exp = datetime.now(timezone.utc) + timedelta(days=30)
        db.add(OwnerEntitlementRow(
            owner_id='user:u1', policy_revision='pro-v1-r1', plan_id='pro',
            enabled=True, expires_at=exp, source='billing',
        ))

        preview_body = VisualPublishPreview(
            release='r2',
            plans={
                'basic': VisualPlanConfig(daily_tokens=200000, models=['model:openlux/deepseek-v4.1-flash'], skills=[]),
                'pro': VisualPlanConfig(daily_tokens=1200000, models=['model:openlux/deepseek-v4.1-flash', 'model:openlux/kimi-k2.6'], skills=[]),
                'research': VisualPlanConfig(
                    daily_tokens=3000000,
                    models=['model:openlux/deepseek-v4.1-flash', 'model:openlux/kimi-k2.6'],
                    skills=['skill:deep-research'],
                    skill_limits={'skill:deep-research': SkillLimitConfig(period='month', limit=15)},
                ),
            },
        )
        diff_res = await preview_visual_publish(db, preview_body, export)
        pro_diff = next(d for d in diff_res['diffs'] if d['plan_id'] == 'pro')
        self.assertEqual(pro_diff['added_models'], ['model:openlux/kimi-k2.6'])
        self.assertEqual(pro_diff['daily_tokens_after'], 1200000)

        body2 = VisualPublishPlans(
            operation_id='op-visual-002',
            reason='add kimi to pro',
            release='r2',
            plans=preview_body.plans,
            auto_rollout=True,
        )
        await publish_visual(db, body2, 'local-admin:ops', export)

        # Simulate active grant blocking -> graceful ROLLOUT_PENDING_DRAIN without raising
        with patch('app.services.agent_entitlements.assignment.assign_policy',
                   new=AsyncMock(side_effect=EntitlementError('ACTIVE_GRANTS_REQUIRE_DRAIN', 409))):
            owner, pending = await reconcile_owner(db, 'user:u1')
            self.assertEqual(pending, 'ROLLOUT_PENDING_DRAIN')
            self.assertEqual(owner.policy_revision, 'pro-v1-r1')

        # Once active grant drains -> seamless upgrade preserving expiry & source
        with patch.object(db, 'scalar', new=AsyncMock(side_effect=[db.owners['user:u1'], None])):
            owner, pending = await reconcile_owner(db, 'user:u1')
            self.assertIsNone(pending)
            self.assertEqual(owner.policy_revision, 'pro-v1-r2')
            self.assertEqual(owner.source, 'billing')
            self.assertEqual(owner.expires_at, exp)

        # pool_balance isolation between daily-tokens and skill-limit
        now = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        r_tokens = EntitlementRule(
            schema_version=1, rule_id='daily-tokens', metric='tokens', unit='token',
            capability_id=None, purpose='all', limit_units=100, reservation_units=0,
            call_upper_bound=0, accounting_basis='trusted_start', window_type='natural',
            natural_period='day', duration_seconds=None, timezone='Asia/Shanghai', anchor=None,
            quota_pool='formal-daily-tokens-v1',
        )
        r_skill = EntitlementRule(
            schema_version=1, rule_id='skill-limit:deep-research', metric='attempted_units', unit='activation',
            capability_id='skill:deep-research', purpose='skill_activation', limit_units=10,
            reservation_units=1, call_upper_bound=1, accounting_basis='trusted_start', window_type='natural',
            natural_period='month', duration_seconds=None, timezone='Asia/Shanghai', anchor=None,
            quota_pool='skill-limit-month:deep-research',
        )
        w_tok = r_tokens.window('user:u1', 'pro-v1-r2', now)
        w_sk = r_skill.window('user:u1', 'pro-v1-r2', now)
        db.add(WindowCounterRow(window_id=w_tok.window_id, owner_id='user:u1', rule_id='daily-tokens',
                                window_ref=w_tok.model_dump(mode='json'), limit_units=100, used=40, held=5))
        db.add(WindowCounterRow(window_id=w_sk.window_id, owner_id='user:u1', rule_id='skill-limit:deep-research',
                                window_ref=w_sk.model_dump(mode='json'), limit_units=10, used=2, held=1))
        self.assertEqual(await pool_balance(db, 'user:u1', 'daily-tokens', w_tok), (40, 5))
        self.assertEqual(await pool_balance(db, 'user:u1', 'skill-limit:deep-research', w_sk), (2, 1))

    async def test_admin_catalog_update_and_multi_cycle_skus(self):
        db = _FakeDb()
        catalog = await billing_service.get_admin_catalog(db)
        self.assertEqual(len(catalog['profiles']), 3)
        self.assertEqual(len(catalog['skus']), 2)

        update_body = AdminBillingCatalogUpdate(
            operation_id='op-catalog-001',
            reason='add yearly pro sku and adjust monthly price',
            profiles=[AdminBillingProfile(**{
                'plan_id': p['plan_id'],
                'display_name_zh': p['display_name_zh'],
                'display_name_en': p['display_name_en'],
                'description_zh': p['description_zh'],
                'description_en': p['description_en'],
                'benefits_json': p['benefits_json'],
                'features_json': {**p['features_json'], 'auto_research': p['plan_id'] == 'research'},
            }) for p in catalog['profiles']],
            skus=[
                AdminBillingSku(sku_id='pro_monthly', plan_id='pro', billing_cycle='monthly', duration_months=1, amount_fen=2500, is_standard_monthly=True),
                AdminBillingSku(sku_id='pro_yearly', plan_id='pro', billing_cycle='yearly', duration_months=12, amount_fen=19900, original_amount_fen=30000, badge_text='省33%', is_standard_monthly=False),
                AdminBillingSku(sku_id='research_monthly', plan_id='research', billing_cycle='monthly', duration_months=1, amount_fen=5500, is_standard_monthly=True),
            ],
        )
        updated = await billing_service.update_admin_catalog(db, update_body, 'local-admin:ops')
        self.assertEqual(len(updated['skus']), 3)
        self.assertEqual(db.skus['pro_yearly'].amount_fen, 19900)
        self.assertEqual(db.skus['pro_monthly'].amount_fen, 2500)

        # Reject non-monthly SKU marked as is_standard_monthly
        bad_std = update_body.model_copy(deep=True)
        bad_std.operation_id = 'op-catalog-002'
        bad_std.skus[0].is_standard_monthly = False
        bad_std.skus[1].is_standard_monthly = True
        with self.assertRaises(EntitlementError) as ctx1:
            await billing_service.update_admin_catalog(db, bad_std, 'local-admin:ops')
        self.assertEqual(ctx1.exception.reason, 'STANDARD_MONTHLY_SKU_INVALID_PRO')

        # Reject original_amount_fen lower than amount_fen
        bad_orig = update_body.model_copy(deep=True)
        bad_orig.operation_id = 'op-catalog-003'
        bad_orig.skus[1].original_amount_fen = 1000
        with self.assertRaises(EntitlementError) as ctx2:
            await billing_service.update_admin_catalog(db, bad_orig, 'local-admin:ops')
        self.assertEqual(ctx2.exception.reason, 'ORIGINAL_AMOUNT_INVALID')
