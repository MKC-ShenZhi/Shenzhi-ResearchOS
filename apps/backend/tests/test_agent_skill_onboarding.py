"""Backend verification for Skill onboarding: plans decoupling, dependency gate, and /config annotation."""
from __future__ import annotations

import os
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from agent_contracts.canonical import digest
from agent_contracts.v2 import ModelIdentity, SkillIdentity, ToolIdentity
from fastapi.testclient import TestClient

from app.main import app
from app.services.agent_entitlements import plans
from app.services.agent_entitlements.policy import EntitlementPolicy


def _cap_entry(identity):
    raw = identity.model_dump(mode='json')
    return {'identity': raw, 'version': digest(raw)}


def _sample_capabilities():
    d = digest('sample')
    model = ModelIdentity(
        schema_version=1,
        kind='model',
        capability_id='model:deepseek/deepseek-chat',
        provider_id='deepseek',
        registry_model_id='deepseek/deepseek-chat',
        upstream_model='deepseek-chat',
        configuration_release_digest=d,
        dependency_digests=[],
    )
    paper_search = ToolIdentity(
        schema_version=1,
        kind='tool',
        capability_id='tool:paper_search',
        implementation_build_digest=d,
        parameter_schema_digest=d,
        dependency_digests=[],
    )
    render_fig = ToolIdentity(
        schema_version=1,
        kind='tool',
        capability_id='tool:render_scientific_figure',
        implementation_build_digest=d,
        parameter_schema_digest=d,
        dependency_digests=[],
    )
    drawing = SkillIdentity(
        schema_version=1,
        kind='skill',
        capability_id='skill:drawing',
        resource_content_digest=d,
        dependency_digests=[],
    )
    return {
        'implementation_build_digest': d,
        'skill_metadata': {
            'skill:drawing': {
                'owned_tools': ['tool:render_scientific_figure'],
                'dependencies': ['tool:paper_search'],
                'optional_dependencies': [],
            }
        },
        'capabilities': [
            _cap_entry(model),
            _cap_entry(paper_search),
            _cap_entry(render_fig),
            _cap_entry(drawing),
        ],
    }


class SkillOnboardingPlansTests(unittest.TestCase):
    def test_plans_build_without_deep_research_and_defaults_new_skill_to_research(self):
        caps = _sample_capabilities()
        bundle = plans.build(caps, release='20261202')
        by_plan = {p['plan_id']: {c['capability_id'] for c in p['permission_snapshot']['capabilities']} for p in bundle['policies']}
        self.assertNotIn('skill:drawing', by_plan['basic'])
        self.assertNotIn('tool:render_scientific_figure', by_plan['basic'])
        self.assertNotIn('skill:drawing', by_plan['pro'])
        self.assertNotIn('tool:render_scientific_figure', by_plan['pro'])
        self.assertIn('skill:drawing', by_plan['research'])
        self.assertIn('tool:render_scientific_figure', by_plan['research'])

    def test_plans_build_allows_overriding_skill_plans(self):
        caps = _sample_capabilities()
        bundle = plans.build(
            caps,
            release='20261202',
            skill_plans={'drawing': ['pro', 'research']},
        )
        by_plan = {p['plan_id']: {c['capability_id'] for c in p['permission_snapshot']['capabilities']} for p in bundle['policies']}
        self.assertNotIn('skill:drawing', by_plan['basic'])
        self.assertNotIn('tool:render_scientific_figure', by_plan['basic'])
        self.assertIn('skill:drawing', by_plan['pro'])
        self.assertIn('tool:render_scientific_figure', by_plan['pro'])
        self.assertIn('skill:drawing', by_plan['research'])

    def test_plans_dependency_gate_rejects_missing_required_tool(self):
        caps = _sample_capabilities()
        caps['capabilities'] = [c for c in caps['capabilities'] if c['identity']['capability_id'] != 'tool:paper_search']
        with self.assertRaises(ValueError) as raised:
            plans.build(caps, release='20261202')
        self.assertIn('tool:paper_search', str(raised.exception))

    def test_plans_rejects_unknown_skill_in_skill_plans(self):
        caps = _sample_capabilities()
        with self.assertRaises(ValueError) as raised:
            plans.build(caps, release='20261202', skill_plans={'nonexistent-skill': ['pro']})
        self.assertIn('unknown skill identity', str(raised.exception))


class AgentConfigSkillPermissionTests(unittest.TestCase):
    def test_config_annotates_skill_labels_and_user_plan_availability(self):
        caps = _sample_capabilities()
        bundle = plans.build(caps, release='20261202')
        basic_policy = EntitlementPolicy.model_validate(
            next(p for p in bundle['policies'] if p['plan_id'] == 'basic')
        )

        class _FakeDb:
            async def get(self, model_cls, key):
                name = getattr(model_cls, '__name__', '')
                if name == 'OwnerEntitlementRow':
                    return SimpleNamespace(
                        owner_id='user:u-basic',
                        enabled=True,
                        plan_id='basic',
                        expires_at=None,
                        policy_revision=basic_policy.policy_revision,
                    )
                if name == 'EntitlementPolicyRow':
                    return SimpleNamespace(
                        approved=True,
                        test_only=False,
                        payload=basic_policy.model_dump(mode='json'),
                    )
                return None

        @asynccontextmanager
        async def fake_scope():
            yield _FakeDb()

        gateway_mock = SimpleNamespace(
            config=AsyncMock(return_value={
                'models': [],
                'default_model': None,
                'skills': [
                    {'name': 'drawing', 'label': '科研绘图', 'description': '科研绘图描述'},
                ],
            })
        )

        with patch.dict(os.environ, {
            'BACKEND_BFF_SECRET': 'bff-secret',
            'AGENT_V2_ADMISSION': 'authorized',
            'CHAT_DATABASE_URL': 'postgresql+asyncpg://test/db',
        }), patch('app.api.agent.submission_gateway', return_value=gateway_mock), \
                patch('app.core.database.session_scope', fake_scope):
            client = TestClient(app)
            resp = client.get(
                '/api/v2/agent/config',
                headers={
                    'x-shenzhi-bff-secret': 'bff-secret',
                    'x-shenzhi-user-id': 'u-basic',
                },
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            skills = resp.json()['data']['skills']
            self.assertEqual(len(skills), 1)
            self.assertEqual(skills[0]['label'], '科研绘图')
            self.assertFalse(skills[0]['available'])
            self.assertEqual(skills[0]['unavailable_reason'], '当前套餐暂未开放该能力')

    def test_config_fails_closed_when_user_has_no_effective_policy(self):
        class _EmptyDb:
            async def get(self, _model_cls, _key):
                return None

        @asynccontextmanager
        async def fake_scope():
            yield _EmptyDb()

        gateway_mock = SimpleNamespace(
            config=AsyncMock(return_value={
                'models': [],
                'default_model': None,
                'skills': [
                    {'name': 'drawing', 'label': '科研绘图', 'description': '科研绘图描述'},
                ],
            })
        )

        with patch.dict(os.environ, {
            'BACKEND_BFF_SECRET': 'bff-secret',
            'AGENT_V2_ADMISSION': 'authorized',
            'CHAT_DATABASE_URL': 'postgresql+asyncpg://test/db',
        }), patch('app.api.agent.submission_gateway', return_value=gateway_mock), \
                patch('app.core.database.session_scope', fake_scope):
            client = TestClient(app)
            resp = client.get(
                '/api/v2/agent/config',
                headers={
                    'x-shenzhi-bff-secret': 'bff-secret',
                    'x-shenzhi-user-id': 'u-none',
                },
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            skills = resp.json()['data']['skills']
            self.assertFalse(skills[0]['available'])
            self.assertEqual(skills[0]['unavailable_reason'], '当前账号套餐尚未生效')

    def test_config_requires_published_skill_capability_version(self):
        caps = _sample_capabilities()
        bundle = plans.build(caps, release='20261202')
        research_policy = EntitlementPolicy.model_validate(
            next(p for p in bundle['policies'] if p['plan_id'] == 'research')
        )

        class _ResearchDb:
            async def get(self, model_cls, _key):
                name = getattr(model_cls, '__name__', '')
                if name == 'OwnerEntitlementRow':
                    return SimpleNamespace(
                        owner_id='user:u-res',
                        enabled=True,
                        plan_id='research',
                        expires_at=None,
                        policy_revision=research_policy.policy_revision,
                    )
                if name == 'EntitlementPolicyRow':
                    return SimpleNamespace(
                        approved=True,
                        test_only=False,
                        payload=research_policy.model_dump(mode='json'),
                    )
                return None

        @asynccontextmanager
        async def fake_scope():
            yield _ResearchDb()

        published = next(cap.capability_version for cap in research_policy.permission_snapshot.capabilities
                         if cap.capability_id == 'skill:drawing')
        gateway_mock = SimpleNamespace(config=AsyncMock())

        with patch.dict(os.environ, {
            'BACKEND_BFF_SECRET': 'bff-secret',
            'AGENT_V2_ADMISSION': 'authorized',
            'CHAT_DATABASE_URL': 'postgresql+asyncpg://test/db',
        }), patch('app.api.agent.submission_gateway', return_value=gateway_mock), \
                patch('app.core.database.session_scope', fake_scope):
            client = TestClient(app)
            for version_fields, expected_reason in (
                ({}, '能力版本缺失，请重新生成并发布套餐包'),
                ({'capability_version': None}, '能力版本缺失，请重新生成并发布套餐包'),
                ({'capability_version': ''}, '能力版本缺失，请重新生成并发布套餐包'),
                ({'capability_version': 'sha256:' + 'f' * 64}, '能力版本尚未发布，请重新生成并发布套餐包'),
                ({'capability_version': published}, None),
            ):
                with self.subTest(version_fields=version_fields):
                    gateway_mock.config.return_value = {
                        'models': [],
                        'default_model': None,
                        'skills': [{'name': 'drawing', 'label': '科研绘图',
                                    'description': '科研绘图描述', **version_fields}],
                    }
                    resp = client.get(
                        '/api/v2/agent/config',
                        headers={
                            'x-shenzhi-bff-secret': 'bff-secret',
                            'x-shenzhi-user-id': 'u-res',
                        },
                    )
                    self.assertEqual(resp.status_code, 200, resp.text)
                    skill = resp.json()['data']['skills'][0]
                    self.assertEqual(skill['available'], expected_reason is None)
                    self.assertEqual(skill['unavailable_reason'], expected_reason)


class AdminPublishSkillPlansTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_publish_accepts_custom_skill_plans_bundle(self):
        from app.schemas.admin_plans import PublishPlans
        from app.services.agent_entitlements import admin as plan_admin
        from app.services.agent_entitlements.service import EntitlementError

        caps = _sample_capabilities()
        bundle = plans.build(
            caps,
            release='20261204',
            skill_plans={'drawing': ['basic', 'pro', 'research']},
        )
        body = PublishPlans.model_validate({
            'operation_id': 'op-skill-plans-1',
            'reason': 'publish custom skill plans',
            'approval_ref': 'APPROVAL-1',
            'policies': bundle['policies'],
            'capabilities': bundle['capabilities'],
        })
        runtime = {
            'models': [{'value': 'deepseek/deepseek-chat', 'enabled': True}],
            'skills': [{'name': 'drawing'}],
        }

        class _FakePublishDb:
            def __init__(self):
                self.added = []

            async def get(self, _model_cls, _key):
                return None

            def add(self, row):
                self.added.append(row)

            async def flush(self):
                return None

        db = _FakePublishDb()
        with patch.object(plan_admin, 'admin_lock', AsyncMock()), \
                patch.object(plan_admin, 'replay', AsyncMock(return_value=None)):
            res = await plan_admin.publish(db, body, 'local-admin:shenzhi', runtime)

        self.assertEqual(res['revisions']['basic'], 'basic-v1-20261204')
        self.assertEqual(res['revisions']['pro'], 'pro-v1-20261204')
        self.assertEqual(res['revisions']['research'], 'research-v1-20261204')

        # Tampering with daily token limit must still be rejected with FORMAL_POLICY_CONFLICT.
        tampered_bundle = plans.build(
            caps,
            release='20261204',
            skill_plans={'drawing': ['basic', 'pro', 'research']},
        )
        tampered_bundle['policies'][0]['rules'][0]['limit_units'] = 9999999
        tampered_body = PublishPlans.model_validate({
            'operation_id': 'op-skill-plans-2',
            'reason': 'tampered limit',
            'approval_ref': 'APPROVAL-2',
            'policies': tampered_bundle['policies'],
            'capabilities': tampered_bundle['capabilities'],
        })
        with patch.object(plan_admin, 'admin_lock', AsyncMock()), \
                patch.object(plan_admin, 'replay', AsyncMock(return_value=None)):
            with self.assertRaises(EntitlementError) as raised:
                await plan_admin.publish(_FakePublishDb(), tampered_body, 'local-admin:shenzhi', runtime)
        self.assertEqual(raised.exception.reason, 'FORMAL_POLICY_CONFLICT')

        # Tampering with owned_tools without skill authorization must also fail.
        tool_only_bundle = plans.build(
            caps,
            release='20261204',
            skill_plans={'drawing': ['research']},
        )
        render_cap = next(
            c for c in tool_only_bundle['policies'][2]['permission_snapshot']['capabilities']
            if c['capability_id'] == 'tool:render_scientific_figure'
        )
        tool_only_bundle['policies'][0]['permission_snapshot']['capabilities'].append(render_cap)
        tool_only_body = PublishPlans.model_validate({
            'operation_id': 'op-skill-plans-3',
            'reason': 'tampered owned tool',
            'approval_ref': 'APPROVAL-3',
            'policies': tool_only_bundle['policies'],
            'capabilities': tool_only_bundle['capabilities'],
        })
        with patch.object(plan_admin, 'admin_lock', AsyncMock()), \
                patch.object(plan_admin, 'replay', AsyncMock(return_value=None)):
            with self.assertRaises(EntitlementError) as raised:
                await plan_admin.publish(_FakePublishDb(), tool_only_body, 'local-admin:shenzhi', runtime)
        self.assertEqual(raised.exception.reason, 'FORMAL_POLICY_CONFLICT')
