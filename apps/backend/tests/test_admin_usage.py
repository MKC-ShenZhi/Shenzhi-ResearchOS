"""Unit & API tests for read-only Admin Token usage aggregation."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.admin_auth import PATH
from app.main import app
from app.services import agent_usage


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


class UsageAggregationTests(unittest.IsolatedAsyncioTestCase):
    def _sample_projections(self):
        return [
            # 1. Measured AutoDL call (1M + 1M = 2M)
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
            # 2. Partial OpenLux call (500K + 100K = 600K)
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
            # 3. Unknown call -> counted in calls/unknown_calls, 0 tokens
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
            # 4. Measured DashScope call (100K + 50K = 150K)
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

    async def test_summary_aggregates_tokens_and_handles_unknown(self):
        db = _FakeUsageDb(projections=self._sample_projections())
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        summary = await agent_usage.usage_summary(db, from_at=start, to_at=end)

        self.assertEqual(summary.totals.calls, 4)
        self.assertEqual(summary.totals.partial_calls, 1)
        self.assertEqual(summary.totals.unknown_calls, 1)
        self.assertEqual(summary.totals.prompt_tokens, 1_600_000)
        self.assertEqual(summary.totals.completion_tokens, 1_150_000)
        self.assertEqual(summary.totals.total_tokens, 2_750_000)
        self.assertTrue(any('agent_usage_projections.started_at' in sql for sql in db.executed_sql))

        by_model = {row.model_id: row for row in summary.by_model}
        self.assertEqual(by_model['autodl/DeepSeek-V4.1-Flash-1017'].total_tokens, 2_000_000)
        self.assertEqual(by_model['openlux/deepseek-v4.1-flash'].total_tokens, 600_000)
        self.assertEqual(by_model['dashscope/qwen-plus'].total_tokens, 150_000)
        # Unknown-only model reports 0 tokens and 1 call
        self.assertEqual(by_model['autodl/Kimi-K2.5'].calls, 1)
        self.assertEqual(by_model['autodl/Kimi-K2.5'].total_tokens, 0)

    async def test_estimated_calls_counted_in_summary_and_users_without_tokens(self):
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

        summary = await agent_usage.usage_summary(db, from_at=start, to_at=end)
        self.assertEqual(summary.totals.calls, 5)
        self.assertEqual(summary.totals.estimated_calls, 1)
        self.assertEqual(summary.totals.total_tokens, 2_750_000)

        users = await agent_usage.usage_users(db, from_at=start, to_at=end)
        u1 = next(item for item in users.items if item.owner_id == 'user:u1')
        self.assertEqual(u1.estimated_calls, 1)
        self.assertEqual(u1.unknown_calls, 1)
        self.assertEqual(u1.total_tokens, 2_000_000)

    async def test_usage_users_search_sort_and_pagination(self):
        db = _FakeUsageDb(
            projections=self._sample_projections(),
            entitlements=[('user:u1', 'research'), ('user:u2', 'pro')],
            users=[('u1', 'alice@example.com', 'Alice'), ('u2', 'bob@example.com', 'Bob')],
        )
        start = datetime(2026, 4, 19, 0, 0, tzinfo=timezone.utc)
        end = datetime(2026, 4, 21, 0, 0, tzinfo=timezone.utc)

        page = await agent_usage.usage_users(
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

        by_calls = await agent_usage.usage_users(
            db,
            from_at=start,
            to_at=end,
            sort_by='calls',
            order='desc',
        )
        self.assertEqual(by_calls.items[0].calls, 2)

        filtered = await agent_usage.usage_users(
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

        # Invalid purpose / sort_by (including removed estimated_cost_cny) -> 422
        self.assertEqual(self.client.get(PATH + '/agent/usage/summary?purpose=invalid').status_code, 422)
        self.assertEqual(self.client.get(PATH + '/agent/usage/users?sort_by=bad').status_code, 422)
        self.assertEqual(self.client.get(PATH + '/agent/usage/users?sort_by=estimated_cost_cny').status_code, 422)

        # Usage endpoints remain strictly GET-only (POST -> 405).
        self.assertEqual(self.client.post(PATH + '/agent/usage/summary', json={}).status_code, 405)
        self.assertEqual(self.client.post(PATH + '/agent/usage/users', json={}).status_code, 405)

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
            summary_data = res_summary.json()['data']
            self.assertEqual(summary_data['totals']['calls'], 0)
            self.assertNotIn('pricing_basis', summary_data)
            self.assertNotIn('estimated_cost_cny', summary_data['totals'])

            res_users = self.client.get(
                PATH + '/agent/usage/users?from_at=2026-04-19T00:00:00Z&to_at=2026-04-21T00:00:00Z'
            )
            self.assertEqual(res_users.status_code, 200, res_users.text)
            self.assertEqual(res_users.headers['cache-control'], 'no-store')
            users_data = res_users.json()['data']
            self.assertEqual(users_data['total'], 0)
            self.assertNotIn('pricing_basis', users_data)


if __name__ == '__main__':
    unittest.main()
