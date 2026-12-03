"""Translation Task submissions use the same exact-model Grant as Agent chat."""
from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from app.services.agent_entitlements.service import EntitlementError
from app.services.agent_gateway.gateway import AgentGateway


class TranslationModelAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_translation_rejects_missing_or_ungranted_exact_model_before_agent_submit(self):
        for requested_model in (None, 'model/not-granted'):
            with self.subTest(requested_model=requested_model):
                db = SimpleNamespace(scalar=AsyncMock(return_value=None), get=AsyncMock())

                @asynccontextmanager
                async def session_scope():
                    yield db

                grant = SimpleNamespace(capabilities=[SimpleNamespace(
                    capability_id='model:deepseek/deepseek-chat')])
                entitlement = SimpleNamespace(authorize_submission=AsyncMock(
                    return_value=(SimpleNamespace(submission_id='submission-1'), grant)))
                gateway = AgentGateway(base_url='http://agent.invalid', token='gateway-token')
                gateway.request = AsyncMock(side_effect=AssertionError(
                    'unauthorized translation must not reach Agent API'))
                payload = {
                    'owner_id': 'user:reader-1', 'prompt': 'translate this paper excerpt',
                    'idempotency_key': 'translation-1', 'mode': 'fast',
                    'feature': 'paper_translation', 'model': requested_model,
                    'skills': [],
                }

                with patch.dict('os.environ', {'AGENT_V2_ADMISSION': 'authorized'}), \
                     patch('app.services.agent_gateway.gateway.session_scope', session_scope), \
                     patch('app.services.agent_gateway.gateway.entitlement_service', return_value=entitlement):
                    with self.assertRaises(EntitlementError) as raised:
                        await gateway.submit(payload)

                self.assertEqual(raised.exception.reason, 'EXACT_MODEL_REQUIRED')
                gateway.request.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
