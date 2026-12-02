"""Unit & API tests for read-only Admin Token usage and static cost estimation (Option B1)."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.admin_auth import PATH
from app.main import app
from app.schemas.model_metadata import ModelMetadata, PriceTier
from app.services import agent_usage_cost
from app.services.model_metadata import (
    estimate_call_cost_cny,
    get_model_metadata,
    match_price_tier,
    parse_provider_groups,
)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class _FakeUsageDb:
    def __init__(
        self,
        *,
        projections: list[tuple[str, dict]],
        entitlements: list[tuple[str, str]] | None = None,
        users: list[tuple[str, str | None, str | None]] | None = None,
    ):
        self.projections = projections
        self.entitlements = entitlements or []
        self.users = users or []
        self.executed_sql: list[str] = []

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed_sql.append(sql)
        if 'agent_usage_projections' in sql:
            return _FakeResult(self.projections)
        if 'agent_owner_entitlements' in sql:
            return _FakeResult(self.entitlements)
        if 'FROM "user"' in sql:
            requested = set((params or {}).get('ids') or [])
            return _FakeResult([row for row in self.users if row[0] in requested])
        return _FakeResult([])


class StaticPricingTests(unittest.TestCase):
    def test_parse_provider_groups(self):
        self.assertEqual(
            parse_provider_groups('openlux:Self-Deployed-2, autodl:default, malformed, :empty'),
            {'openlux': 'Self-Deployed-2', 'autodl': 'default'},
        )

    def test_autodl_peak_offpeak_and_input_tier_boundaries(self):
        peak_meta = get_model_metadata('autodl/DeepSeek-V4.1-Flash-1017')
        # 2026-04-20 is Monday: 10:00 Shanghai = 02:00 UTC (peak)
        peak_time = datetime(2026, 4, 20, 2, 0, tzinfo=timezone.utc)
        # 2026-04-20 20:00 Shanghai = 12:00 UTC (off-peak)
        offpeak_time = datetime(2026, 4, 20, 12, 0, tzinfo=timezone.utc)
        # 2026-04-19 is Sunday: 10:00 Shanghai = 02:00 UTC (weekend -> off-peak)
        weekend_time = datetime(2026, 4, 19, 2, 0, tzinfo=timezone.utc)

        peak_member = match_price_tier(peak_meta, started_at=peak_time, prompt_tokens=1000, price_mode='member')
        self.assertIsNotNone(peak_member)
        self.assertIn('高峰', peak_member.label)
        self.assertIn('会员价', peak_member.label)
        self.assertEqual(peak_member.input, 1.0)

        offpeak_std = match_price_tier(peak_meta, started_at=offpeak_time, prompt_tokens=1000, price_mode='standard')
        self.assertIsNotNone(offpeak_std)
        self.assertIn('空闲', offpeak_std.label)
        self.assertIn('标准价', offpeak_std.label)
        self.assertEqual(offpeak_std.input, 1.0)

        weekend_member = match_price_tier(peak_meta, started_at=weekend_time, prompt_tokens=1000, price_mode='member')
        self.assertIsNotNone(weekend_member)
        self.assertIn('空闲', weekend_member.label)
        self.assertEqual(weekend_member.input, 0.5)

        # Real AutoDL input length tier boundaries (0..128K vs >128K)
        qwen_meta = get_model_metadata('autodl/Qwen3.5-397B-A17B')
        self.assertEqual(match_price_tier(qwen_meta, started_at=peak_time, prompt_tokens=0, price_mode='member').input, 0.72)
        self.assertEqual(match_price_tier(qwen_meta, started_at=peak_time, prompt_tokens=128_000, price_mode='member').input, 0.72)
        self.assertEqual(match_price_tier(qwen_meta, started_at=peak_time, prompt_tokens=128_001, price_mode='member').input, 1.8)

    def test_match_price_tier_fails_closed_on_unmatched_constraints(self):
        t = datetime(2026, 4, 20, 2, 0, tzinfo=timezone.utc)  # Mon 10:00 Shanghai (peak)

        # 1. Explicit provider_group not found -> None (never fall back to tiers[0])
        #    Multi-group model without provider_group -> None (fail closed)
        openlux_meta = get_model_metadata('openlux/deepseek-v4.1-flash')
        self.assertIsNone(match_price_tier(openlux_meta, started_at=t, prompt_tokens=100))
        matched_group = match_price_tier(openlux_meta, started_at=t, prompt_tokens=100, provider_group='Self-Deployed-2')
        self.assertIsNotNone(matched_group)
        self.assertEqual(matched_group.label, 'Self-Deployed-2')
        self.assertIsNone(
            match_price_tier(openlux_meta, started_at=t, prompt_tokens=100, provider_group='nonexistent-group')
        )

        # 2. Explicit price_mode suffix missing -> None
        meta_base = {'source_url': 'https://example.invalid/pricing', 'verified_at': '2026-04-20T00:00:00Z'}
        member_only = ModelMetadata(
            **meta_base,
            pricing=[PriceTier(label='基础 · 会员价', currency='CNY', input=1.0, output=2.0)],
        )
        self.assertIsNotNone(match_price_tier(member_only, started_at=t, prompt_tokens=100, price_mode='member'))
        self.assertIsNone(match_price_tier(member_only, started_at=t, prompt_tokens=100, price_mode='standard'))

        # 3. Schedule declared but no tier matches current period -> None
        offpeak_only = ModelMetadata(
            **meta_base,
            pricing=[PriceTier(label='空闲时段', schedule='非高峰', currency='CNY', input=1.0, output=2.0)],
        )
        self.assertIsNone(match_price_tier(offpeak_only, started_at=t, prompt_tokens=100))

        # 4. Input token range exceeded -> None
        bounded = ModelMetadata(
            **meta_base,
            pricing=[PriceTier(label='≤32K', currency='CNY', input_min_tokens=0, input_max_tokens=32000, input=1.0, output=2.0)],
        )
        self.assertIsNone(match_price_tier(bounded, started_at=t, prompt_tokens=32001))

        # 5. Incomplete price tier (missing input or output) -> None; explicit 0/0 -> matched
        missing_out = ModelMetadata(**meta_base, pricing=[PriceTier(label='缺输出价', currency='CNY', input=1.0, output=None)])
        missing_in = ModelMetadata(**meta_base, pricing=[PriceTier(label='缺输入价', currency='CNY', input=None, output=2.0)])
        explicit_free = ModelMetadata(**meta_base, pricing=[PriceTier(label='明确免费', currency='CNY', input=0.0, output=0.0)])
        self.assertIsNone(match_price_tier(missing_out, started_at=t, prompt_tokens=100))
        self.assertIsNone(match_price_tier(missing_in, started_at=t, prompt_tokens=100))
        self.assertEqual(estimate_call_cost_cny(missing_out.pricing[0], prompt_tokens=1000, completion_tokens=1000), 0.0)
        self.assertEqual(estimate_call_cost_cny(missing_in.pricing[0], prompt_tokens=1000, completion_tokens=1000), 0.0)
        matched_free = match_price_tier(explicit_free, started_at=t, prompt_tokens=100)
        self.assertIsNotNone(matched_free)
        self.assertEqual(estimate_call_cost_cny(matched_free, prompt_tokens=1000, completion_tokens=1000), 0.0)

    def test_estimate_call_cost_cny(self):
        cny_tier = PriceTier(label='cny', currency='CNY', input=2.0, output=8.0)
        self.assertAlmostEqual(
            estimate_call_cost_cny(cny_tier, prompt_tokens=500_000, completion_tokens=250_000),
            3.0,
            places=6,
        )
        usd_tier = PriceTier(label='usd', currency='USD', input=1.0, output=2.0)
        self.assertAlmostEqual(
            estimate_call_cost_cny(usd_tier, prompt_tokens=1_000_000, completion_tokens=500_000, usd_to_cny=7.5),
            15.0,
            places=6,
        )
        eur_tier = PriceTier(label='eur', currency='EUR', input=1.0, output=2.0)
        self.assertEqual(estimate_call_cost_cny(eur_tier, prompt_tokens=1_000, completion_tokens=1_000), 0.0)
        self.assertEqual(estimate_call_cost_cny(None, prompt_tokens=1_000, completion_tokens=1_000), 0.0)


class UsageAggregationTests(unittest.IsolatedAsyncioTestCase):
    def _sample_projections(self):
        return [
            # 1. Measured AutoDL peak call (CNY member: input=1.0/M, output=4.0/M -> 1M*1 + 1M*4 = ¥5.0)
            (
                'call-1',
                {
                    'owner_id': 'user:u1',
                    'capability_identity': {'kind': 'model', 'provider_id': 'autodl', 'registry_model_id': 'autodl/DeepSeek-V4.1-Flash-1017'},
                    'provider_id': 'autodl',
                    'purpose': 'main',
                    'started_at': '2026-04-20T02:00:00Z',
                    'usage_status': 'measured',
                    'prompt_tokens': 1_000_000,
                    'completion_tokens': 1_000_000,
                },
            ),
            # 2. Partial OpenLux call (USD, Self-Deployed-2: input=0.15/M, output=0.6/M)
            (
                'call-2',
                {
                    'owner_id': 'user:u2',
                    'capability_identity': {'kind': 'model', 'provider_id': 'openlux', 'registry_model_id': 'openlux/deepseek-v4.1-flash'},
                    'provider_id': 'openlux',
                    'purpose': 'summary',
                    'started_at': '2026-04-20T03:00:00Z',
                    'usage_status': 'partial',
                    'prompt_tokens': 500_000,
                    'completion_tokens': 100_000,
                },
            ),
            # 3. Unknown call on a model that ONLY has unknown calls -> must NOT be marked priced=True or unpriced_calls
            (
                'call-3',
                {
                    'owner_id': 'user:u1',
                    'capability_identity': {'kind': 'model', 'provider_id': 'autodl', 'registry_model_id': 'autodl/Kimi-K2.5'},
                    'provider_id': 'autodl',
                    'purpose': 'main',
                    'started_at': '2026-04-20T04:00:00Z',
                    'usage_status': 'unknown',
                    'prompt_tokens': 999_999,
                    'completion_tokens': 999_999,
                },
            ),
            # 4. Measured call on an unpriced model (dashscope/qwen-plus has pricing=[])
            (
                'call-4',
                {
                    'owner_id': 'user:u2',
                    'capability_identity': {'kind': 'model', 'provider_id': 'dashscope', 'registry_model_id': 'dashscope/qwen-plus'},
                    'provider_id': 'dashscope',
                    'purpose': 'main',
                    'started_at': '2026-04-20T05:00:00Z',
                    'usage_status': 'measured',
                    'prompt_tokens': 100_000,
                    'completion_tokens': 50_000,
                },
            ),
            # 5. Tool call (non-model) -> must be ignored
            (
                'call-tool',
                {
                    'owner_id': 'user:u1',
                    'capability_identity': {'kind': 'tool'},
                    'started_at': '2026-04-20T06:00:00Z',
                    'usage_status': 'measured',
                },
            ),
            # 6. Out-of-window call -> must be ignored
            (
                'call-old',
                {
                    'owner_id': 'user:u1',
                    'capability_identity': {'kind': 'model', 'provider_id': 'autodl', 'registry_model_id': 'autodl/DeepSeek-V4.1-Flash-1017'},
                    'provider_id': 'autodl',
                    'purpose': 'main',
                    'started_at': '2026-03-01T00:00:00Z',
                    'usage_status': 'measured',
                    'prompt_tokens': 1_000_000,
                    'completion_tokens': 1_000_000,
                },
            ),
        ]

    async def test_summary_decouples_unknown_from_priced_and_handles_unpriced(self):
        db = _FakeUsageDb(projections=self._sample_projections())
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        summary = await agent_usage_cost.usage_summary(
            db,
            from_at=start,
            to_at=end,
            usd_to_cny=7.2,
            provider_groups='openlux:Self-Deployed-2',
        )

        self.assertEqual(summary.totals.calls, 4)
        self.assertEqual(summary.totals.partial_calls, 1)
        self.assertEqual(summary.totals.unknown_calls, 1)
        # Only dashscope/qwen-plus is unpriced; unknown autodl/Kimi-K2.5 call is NOT counted in unpriced_calls.
        self.assertEqual(summary.totals.unpriced_calls, 1)
        self.assertEqual(summary.pricing_basis.unpriced_models, ['dashscope/qwen-plus'])

        by_model = {row.model_id: row for row in summary.by_model}
        # AutoDL DeepSeek peak member priced: 1M*1.0 + 1M*4.0 = ¥5.0
        self.assertTrue(by_model['autodl/DeepSeek-V4.1-Flash-1017'].priced)
        self.assertAlmostEqual(by_model['autodl/DeepSeek-V4.1-Flash-1017'].estimated_cost_cny, 5.0, places=4)
        # OpenLux Self-Deployed-2 priced: (0.5*0.15 + 0.1*0.6) * 7.2 = 0.135 * 7.2 = ¥0.972
        self.assertTrue(by_model['openlux/deepseek-v4.1-flash'].priced)
        self.assertEqual(by_model['openlux/deepseek-v4.1-flash'].pricing_tier_used, 'Self-Deployed-2')
        self.assertAlmostEqual(by_model['openlux/deepseek-v4.1-flash'].estimated_cost_cny, 0.972, places=4)
        # Unknown-only AutoDL Kimi model MUST report priced=False and 0 tokens/cost
        kimi_row = by_model['autodl/Kimi-K2.5']
        self.assertFalse(kimi_row.priced)
        self.assertIsNone(kimi_row.pricing_tier_used)
        self.assertEqual(kimi_row.total_tokens, 0)
        self.assertEqual(kimi_row.estimated_cost_cny, 0.0)
        # Unpriced DashScope model reports priced=False with real tokens
        dash_row = by_model['dashscope/qwen-plus']
        self.assertFalse(dash_row.priced)
        self.assertEqual(dash_row.total_tokens, 150_000)
        self.assertEqual(dash_row.estimated_cost_cny, 0.0)

    async def test_summary_unmatched_provider_group_marks_model_unpriced(self):
        db = _FakeUsageDb(projections=self._sample_projections())
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        summary = await agent_usage_cost.usage_summary(
            db,
            from_at=start,
            to_at=end,
            provider_groups='openlux:missing-group',
        )
        by_model = {row.model_id: row for row in summary.by_model}
        self.assertFalse(by_model['openlux/deepseek-v4.1-flash'].priced)
        self.assertEqual(by_model['openlux/deepseek-v4.1-flash'].estimated_cost_cny, 0.0)
        self.assertIn('openlux/deepseek-v4.1-flash', summary.pricing_basis.unpriced_models)
        self.assertEqual(summary.totals.unpriced_calls, 2)

    async def test_summary_multi_group_openlux_without_group_is_unpriced(self):
        db = _FakeUsageDb(projections=self._sample_projections())
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        summary = await agent_usage_cost.usage_summary(db, from_at=start, to_at=end)
        by_model = {row.model_id: row for row in summary.by_model}
        self.assertFalse(by_model['openlux/deepseek-v4.1-flash'].priced)
        self.assertEqual(by_model['openlux/deepseek-v4.1-flash'].estimated_cost_cny, 0.0)
        self.assertIn('openlux/deepseek-v4.1-flash', summary.pricing_basis.unpriced_models)
        self.assertTrue(any('agent_usage_projections.started_at' in sql for sql in db.executed_sql))

    async def test_estimated_calls_counted_in_summary_and_users_without_pricing(self):
        projections = self._sample_projections() + [
            (
                'call-estimated',
                {
                    'owner_id': 'user:u1',
                    'capability_identity': {'kind': 'model', 'provider_id': 'autodl', 'registry_model_id': 'autodl/DeepSeek-V4.1-Flash-1017'},
                    'provider_id': 'autodl',
                    'purpose': 'main',
                    'started_at': '2026-04-20T07:00:00Z',
                    'usage_status': 'estimated',
                    'prompt_tokens': 500_000,
                    'completion_tokens': 500_000,
                },
            )
        ]
        db = _FakeUsageDb(projections=projections)
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        summary = await agent_usage_cost.usage_summary(
            db, from_at=start, to_at=end, provider_groups='openlux:Self-Deployed-2',
        )
        self.assertEqual(summary.totals.calls, 5)
        self.assertEqual(summary.totals.estimated_calls, 1)
        self.assertAlmostEqual(summary.totals.estimated_cost_cny, 5.972, places=4)

        users = await agent_usage_cost.usage_users(
            db, from_at=start, to_at=end, provider_groups='openlux:Self-Deployed-2',
        )
        u1 = next(item for item in users.items if item.owner_id == 'user:u1')
        self.assertEqual(u1.estimated_calls, 1)
        self.assertEqual(u1.unknown_calls, 1)

    async def test_usage_users_search_sort_and_pagination(self):
        db = _FakeUsageDb(
            projections=self._sample_projections(),
            entitlements=[('user:u1', 'research'), ('user:u2', 'pro')],
            users=[('u1', 'alice@example.com', 'Alice'), ('u2', 'bob@example.com', 'Bob')],
        )
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        page = await agent_usage_cost.usage_users(
            db,
            from_at=start,
            to_at=end,
            sort_by='total_tokens',
            order='desc',
            page=1,
            page_size=1,
        )
        self.assertEqual(page.total, 2)
        self.assertEqual(len(page.items), 1)
        self.assertEqual(page.items[0].email, 'alice@example.com')
        self.assertEqual(page.items[0].plan_id, 'research')
        self.assertEqual(page.items[0].unknown_calls, 1)

        filtered = await agent_usage_cost.usage_users(
            db,
            from_at=start,
            to_at=end,
            search='bob',
        )
        self.assertEqual(filtered.total, 1)
        self.assertEqual(filtered.items[0].owner_id, 'user:u2')
        self.assertEqual(filtered.items[0].partial_calls, 1)


class UsageApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {
                'ADMIN_AUTH_MODE': 'local_password',
                'ADMIN_LOCAL_USERNAME': 'admin',
                'ADMIN_LOCAL_PASSWORD': 'test-password',
                'ADMIN_SESSION_SECRET': 's' * 40,
                'ADMIN_AUTH_LOCAL_ONLY': 'true',
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app, client=('127.0.0.1', 1234))
        self.addCleanup(self.client.close)

    def login(self):
        self.assertEqual(
            self.client.post(PATH + '/auth/login', json={'username': 'admin', 'password': 'test-password'}).status_code,
            200,
        )

    def test_auth_validation_headers_and_read_only_enforcement(self):
        self.assertEqual(self.client.get(PATH + '/agent/usage/summary').status_code, 401)
        self.assertEqual(self.client.get(PATH + '/agent/usage/users').status_code, 401)
        self.login()

        # Naive datetime -> 422 TIMEZONE_REQUIRED
        naive = self.client.get(PATH + '/agent/usage/summary?from_at=2026-04-01T00:00:00&to_at=2026-04-02T00:00:00')
        self.assertEqual(naive.status_code, 422)

        # Window > 31 days -> 422 TIME_WINDOW_INVALID
        too_wide = self.client.get(PATH + '/agent/usage/summary?from_at=2026-01-01T00:00:00Z&to_at=2026-03-01T00:00:00Z')
        self.assertEqual(too_wide.status_code, 422)

        # Invalid purpose / sort_by -> 422
        self.assertEqual(self.client.get(PATH + '/agent/usage/summary?purpose=invalid').status_code, 422)
        self.assertEqual(self.client.get(PATH + '/agent/usage/users?sort_by=bad').status_code, 422)

        # Usage endpoints remain strictly GET-only (POST -> 405); refresh requires X-Admin-Request (403 without header).
        self.assertEqual(self.client.post(PATH + '/agent/usage/summary', json={}).status_code, 405)
        self.assertEqual(self.client.post(PATH + '/agent/usage/users', json={}).status_code, 405)
        self.assertEqual(self.client.post(PATH + '/agent/model-metadata/refresh', json={}).status_code, 403)

        fake_db = _FakeUsageDb(projections=[])

        @asynccontextmanager
        async def fake_scope():
            yield fake_db

        with patch('app.api.agent_management.session_scope', fake_scope):
            res_summary = self.client.get(
                PATH + '/agent/usage/summary?from_at=2026-04-19T00:00:00Z&to_at=2026-04-21T00:00:00Z'
            )
            self.assertEqual(res_summary.status_code, 200, res_summary.text)
            self.assertEqual(res_summary.headers['cache-control'], 'no-store')
            self.assertEqual(res_summary.json()['data']['totals']['calls'], 0)

            res_users = self.client.get(
                PATH + '/agent/usage/users?from_at=2026-04-19T00:00:00Z&to_at=2026-04-21T00:00:00Z'
            )
            self.assertEqual(res_users.status_code, 200, res_users.text)
            self.assertEqual(res_users.headers['cache-control'], 'no-store')
            self.assertEqual(res_users.json()['data']['total'], 0)


if __name__ == '__main__':
    unittest.main()
