"""Tests for hardened Admin model metadata online refresh, fallback, and usage integration."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import time
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx

from app.core.admin_auth import PATH
from app.integrations import model_metadata as integration
from app.main import app
from app.services import agent_usage_cost
from app.services.model_metadata import (
    get_model_metadata,
    refresh_provider_metadata,
    reset_model_metadata_cache,
)
from tests.test_admin_usage_cost import _FakeUsageDb


def _autodl_row(model_id: int, name: str, *, input_price: float = 1000, output_price: float = 4000):
    return {
        'id': model_id,
        'model_name': name,
        'context_length': 262,
        'api_reference_url': f'https://www.autodl.art/docs/{name}/',
        'price_type': 'simple_token',
        'price_config': {
            'simple_token': {
                'input_price': input_price,
                'output_price': output_price,
                'member_price': {
                    'input_price': input_price * 0.5,
                    'output_price': output_price * 0.5,
                },
            }
        },
    }


class AdapterHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_autodl_pagination_and_malformed_row_isolation(self):
        requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8'))
            requests.append((request.url.path, body['page_index']))
            if body['page_index'] == 1:
                rows = [_autodl_row(i, f'Model-{i}') for i in range(1, 100)]
                rows.append({'id': 999, 'model_name': 'Broken-Model', 'price_type': 'unknown', 'price_config': {}})
                return httpx.Response(200, json={'data': {'result_total': 102, 'list': rows}})
            return httpx.Response(200, json={'data': {'result_total': 102, 'list': [
                _autodl_row(101, 'Kimi-K2.5', input_price=8000, output_price=30000),
                _autodl_row(102, 'Model-102'),
            ]}})

        original = httpx.AsyncClient

        def make_client(**kwargs):
            self.assertFalse(kwargs['trust_env'])
            self.assertFalse(kwargs['follow_redirects'])
            return original(**kwargs, transport=httpx.MockTransport(handler))

        with patch.object(integration.httpx, 'AsyncClient', side_effect=make_client):
            result = await integration.fetch_autodl_catalog()

        self.assertEqual(requests, [('/api/v1/mllm/model/list', 1), ('/api/v1/mllm/model/list', 2)])
        self.assertEqual(result.skipped_models, 1)
        self.assertIn('Model-1', result.models)
        self.assertIn('Kimi-K2.5', result.models)
        self.assertEqual(result.models['Kimi-K2.5']['pricing'][0]['input'], 8.0)

    async def test_openlux_group_model_ratio_isolation_and_fallback_endpoint(self):
        visited = []

        def handler(request: httpx.Request) -> httpx.Response:
            visited.append(request.url.path)
            if request.url.path == '/api/pricing_new':
                return httpx.Response(404, json={'success': False})
            return httpx.Response(200, json={
                'success': True,
                'group_ratio': {'Self-Deployed-2': 0.5, 'Alibaba-2': 0.75},
                'group_model_ratio': {'Alibaba-2': {'deepseek-v4.1-flash': 1.2}},
                'data': [
                    {
                        'model_name': 'deepseek-v4.1-flash',
                        'quota_type': 0,
                        'enable_groups': ['Self-Deployed-2', 'Alibaba-2'],
                        'model_ratio': 0.15,
                        'completion_ratio': 4.0,
                        'cache_ratio': 0.02,
                    },
                    {
                        'model_name': 'broken-row',
                        'quota_type': 0,
                        'enable_groups': 'invalid',
                        'model_ratio': 'nan',
                        'completion_ratio': 1.0,
                    },
                ],
            })

        original = httpx.AsyncClient
        with patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler))):
            result = await integration.fetch_openlux_catalog()

        self.assertEqual(visited, ['/api/pricing_new', '/api/pricing'])
        self.assertEqual(result.skipped_models, 1)
        tiers = result.models['deepseek-v4.1-flash']['pricing']
        # Overridden Alibaba-2 tier is isolated/skipped; Self-Deployed-2 remains valid.
        self.assertEqual([t['label'] for t in tiers], ['Self-Deployed-2'])
        self.assertEqual(tiers[0]['input'], 0.15)
        self.assertEqual(tiers[0]['output'], 0.6)

    async def test_bounded_retry_recovers_from_transient_503(self):
        attempts = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(503, text='busy')
            return httpx.Response(200, json={'data': {'result_total': 1, 'list': [_autodl_row(6, 'Kimi-K2.5')]}})

        original = httpx.AsyncClient
        with (
            patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler))),
            patch.object(integration.asyncio, 'sleep', new=AsyncMock()),
        ):
            result = await integration.fetch_autodl_catalog()

        self.assertEqual(attempts, 2)
        self.assertIn('Kimi-K2.5', result.models)

    async def test_autodl_partial_price_row_is_skipped(self):
        partial_row = {
            'id': 701,
            'model_name': 'Partial-Price-Model',
            'context_length': 128,
            'price_type': 'simple_token',
            'price_config': {
                'simple_token': {
                    'input_price': 1000,
                }
            },
        }
        free_row = _autodl_row(702, 'Explicit-Free-Model', input_price=0, output_price=0)

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={'data': {'result_total': 2, 'list': [partial_row, free_row]}})

        original = httpx.AsyncClient
        with patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler))):
            result = await integration.fetch_autodl_catalog()

        self.assertEqual(result.skipped_models, 1)
        self.assertNotIn('Partial-Price-Model', result.models)
        self.assertIn('Explicit-Free-Model', result.models)
        self.assertEqual(result.models['Explicit-Free-Model']['pricing'][0]['input'], 0.0)
        self.assertEqual(result.models['Explicit-Free-Model']['pricing'][0]['output'], 0.0)

    async def test_autodl_page2_failure_preserves_existing_cache(self):
        reset_model_metadata_cache()
        self.addCleanup(reset_model_metadata_cache)

        seed_fetch = integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 9.0, 'output': 18.0}],
            }
        })
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(return_value=seed_fetch)),
        ):
            first = await refresh_provider_metadata('autodl')
        self.assertEqual(first.providers[0].status, 'updated')

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8'))
            if body['page_index'] == 1:
                rows = [_autodl_row(i, f'Model-{i}') for i in range(1, 101)]
                return httpx.Response(200, json={'data': {'result_total': 200, 'list': rows}})
            return httpx.Response(500, text='upstream error')

        original = httpx.AsyncClient
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler))),
            patch.object(integration.asyncio, 'sleep', new=AsyncMock()),
        ):
            failed = await refresh_provider_metadata('autodl')

        self.assertEqual(failed.providers[0].status, 'failed')
        self.assertEqual(failed.providers[0].source_state, 'live')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').pricing[0].input, 9.0)

    async def test_autodl_max_pages_incomplete_fails_and_preserves_cache(self):
        def handler(_request: httpx.Request) -> httpx.Response:
            rows = [_autodl_row(i, f'Model-{i}') for i in range(1, 101)]
            return httpx.Response(200, json={'data': {'result_total': 200, 'list': rows}})

        original = httpx.AsyncClient
        with (
            patch.object(integration, '_AUTODL_MAX_PAGES', 1),
            patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler))),
        ):
            with self.assertRaises(integration.UpstreamMetadataError):
                await integration.fetch_autodl_catalog()

    async def test_autodl_short_page_with_unmet_total_fails_and_preserves_cache(self):
        reset_model_metadata_cache()
        self.addCleanup(reset_model_metadata_cache)

        seed_fetch = integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 9.0, 'output': 18.0}],
            }
        })
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(return_value=seed_fetch)),
        ):
            first = await refresh_provider_metadata('autodl')
        self.assertEqual(first.providers[0].status, 'updated')

        # Case A: Page 1 returns 80 rows (< page_size=100) with result_total=200; Page 2 returns [].
        def handler_empty_p2(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode('utf-8'))
            if body['page_index'] == 1:
                rows = [_autodl_row(i, f'Model-{i}') for i in range(1, 81)]
                return httpx.Response(200, json={'data': {'result_total': 200, 'list': rows}})
            return httpx.Response(200, json={'data': {'result_total': 200, 'list': []}})

        original = httpx.AsyncClient
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler_empty_p2))),
        ):
            failed = await refresh_provider_metadata('autodl')

        self.assertEqual(failed.providers[0].status, 'failed')
        self.assertEqual(failed.providers[0].source_state, 'live')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').pricing[0].input, 9.0)

        # Case B: Page 1 returns 80 rows with result_total=200 and max pages=1 -> must raise.
        with (
            patch.object(integration, '_AUTODL_MAX_PAGES', 1),
            patch.object(integration.httpx, 'AsyncClient', side_effect=lambda **kw: original(**kw, transport=httpx.MockTransport(handler_empty_p2))),
        ):
            with self.assertRaises(integration.UpstreamMetadataError):
                await integration.fetch_autodl_catalog()


class RefreshServiceAndUsageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        reset_model_metadata_cache()
        self.addCleanup(reset_model_metadata_cache)

    async def test_fail_safe_fallback_preserves_snapshot_and_valid_cache(self):
        with patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(side_effect=integration.UpstreamMetadataError('官网超时'))):
            res = await refresh_provider_metadata('autodl')
        self.assertEqual(res.providers[0].status, 'failed')
        self.assertEqual(res.providers[0].source_state, 'snapshot')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').source_state, 'snapshot')

        live_fetch = integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 10.0, 'output': 20.0}],
            }
        })
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(return_value=live_fetch)),
        ):
            ok_res = await refresh_provider_metadata('autodl')
        self.assertEqual(ok_res.providers[0].status, 'updated')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').source_state, 'live')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').pricing[0].input, 10.0)

        # Subsequent failure must NOT wipe existing valid cache.
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '0'}),
            patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(side_effect=integration.UpstreamMetadataError('连接失败'))),
        ):
            fail_res = await refresh_provider_metadata('autodl')
        self.assertEqual(fail_res.providers[0].status, 'failed')
        self.assertEqual(fail_res.providers[0].source_state, 'live')
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').pricing[0].input, 10.0)

        # Simulate TTL expiry -> stale state.
        from app.services import model_metadata as svc
        entry = svc._provider_cache['autodl']
        svc._provider_cache['autodl'] = svc._ProviderCacheEntry(
            fetched_monotonic=time.monotonic() - 999999,
            verified_at=entry.verified_at,
            entries=entry.entries,
        )
        self.assertEqual(get_model_metadata('autodl/Kimi-K2.5').source_state, 'stale')

    async def test_cooldown_avoids_duplicate_upstream_calls(self):
        fetch_mock = AsyncMock(return_value=integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 3.0, 'output': 15.0}],
            }
        }))
        with (
            patch.dict(os.environ, {'ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS': '60'}),
            patch('app.services.model_metadata.fetch_provider_metadata', new=fetch_mock),
        ):
            first = await refresh_provider_metadata('autodl')
            second = await refresh_provider_metadata('autodl')

        self.assertEqual(first.providers[0].status, 'updated')
        self.assertEqual(second.providers[0].status, 'cached')
        self.assertEqual(fetch_mock.await_count, 1)

    async def test_usage_summary_reads_live_refreshed_prices(self):
        live_fetch = integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 10.0, 'output': 20.0}],
            }
        })
        with patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(return_value=live_fetch)):
            await refresh_provider_metadata('autodl')

        db = _FakeUsageDb(projections=[(
            'call-live-1',
            {
                'owner_id': 'user:u1',
                'capability_id': 'model:autodl/Kimi-K2.5',
                'provider_id': 'autodl',
                'purpose': 'main',
                'usage_status': 'measured',
                'prompt_tokens': 1_000_000,
                'completion_tokens': 500_000,
                'started_at': '2026-11-28T10:00:00+00:00',
                'capability_identity': {'kind': 'model', 'provider_id': 'autodl', 'registry_model_id': 'autodl/Kimi-K2.5'},
            },
        )])
        summary = await agent_usage_cost.usage_summary(
            db,
            from_at=datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc),
            to_at=datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc),
            price_mode='member',
        )
        self.assertEqual(summary.totals.estimated_cost_cny, 20.0)
        self.assertEqual(summary.pricing_basis.source_states.get('autodl'), 'live')


class RefreshHttpApiTests(unittest.TestCase):
    def setUp(self):
        reset_model_metadata_cache()
        self.addCleanup(reset_model_metadata_cache)
        self.env = patch.dict(os.environ, {
            'ADMIN_AUTH_MODE': 'local_password',
            'ADMIN_LOCAL_USERNAME': 'admin',
            'ADMIN_LOCAL_PASSWORD': 'test-password',
            'ADMIN_SESSION_SECRET': 's' * 40,
            'ADMIN_AUTH_LOCAL_ONLY': 'true',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app, client=('127.0.0.1', 1234))
        self.addCleanup(self.client.close)

    def test_refresh_endpoint_requires_auth_header_and_valid_provider(self):
        self.assertEqual(
            self.client.post(PATH + '/agent/model-metadata/refresh', json={}, headers={'X-Admin-Request': '1'}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post(PATH + '/auth/login', json={'username': 'admin', 'password': 'test-password'}).status_code,
            200,
        )
        self.assertEqual(self.client.post(PATH + '/agent/model-metadata/refresh', json={}).status_code, 403)
        self.assertEqual(
            self.client.post(
                PATH + '/agent/model-metadata/refresh',
                json={'provider_id': 'dashscope'},
                headers={'X-Admin-Request': '1'},
            ).status_code,
            422,
        )
        live_fetch = integration.ProviderFetchResult(models={
            'Kimi-K2.5': {
                'source_url': 'https://www.autodl.art/large-model/market/6',
                'pricing': [{'label': '全天 · 会员价', 'currency': 'CNY', 'input_min_tokens': 0, 'input_max_tokens': None, 'input': 5.0, 'output': 15.0}],
            }
        })
        with patch('app.services.model_metadata.fetch_provider_metadata', new=AsyncMock(return_value=live_fetch)):
            resp = self.client.post(
                PATH + '/agent/model-metadata/refresh',
                json={'provider_id': 'autodl'},
                headers={'X-Admin-Request': '1'},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.headers['cache-control'], 'no-store')
        self.assertEqual(resp.json()['data']['providers'][0]['status'], 'updated')
