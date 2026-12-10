"""Internal transport tests and optional isolated Java SDK integration."""
import os
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import urlencode
import httpx
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding
from app.integrations.payment.alipay import AlipayProvider
from app.integrations.payment.wechat import WechatPayProvider
from app.integrations.payment.base import provider
from app.services.agent_entitlements.service import EntitlementError


class JavaTransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'ALIPAY_APP_ID':'test-app',
            'WECHAT_APP_ID':'test-app', 'WECHAT_MCH_ID':'test-merchant',
            'PAYMENT_SERVICE_URL':'http://payment.test', 'PAYMENT_SERVICE_TOKEN':'internal-test'}))
        self.order = SimpleNamespace(order_id='a'*32, amount=123, currency='CNY', plan_id='pro',
            app_id='test-app', merchant_id='test-merchant', payment={}, snapshot={})

    def transport(self, handler):
        real = httpx.AsyncClient
        return patch('app.integrations.payment.client.httpx.AsyncClient',
            side_effect=lambda **kwargs: real(**kwargs, transport=httpx.MockTransport(handler)))

    async def test_both_channels_preserve_raw_notifications_and_filter_headers(self):
        raw = b'{ "signed": "original bytes" }\n'
        async def handle(request):
            self.assertEqual(request.content, raw)
            self.assertEqual(request.headers['wechatpay-signature'], 'test-signature')
            self.assertEqual(request.headers['authorization'], 'Bearer internal-test')
            self.assertNotIn('x-shenzhi-user-id', request.headers)
            self.assertNotIn('cookie', request.headers)
            return httpx.Response(200, json=dict(order_id='a'*32, transaction_id='test', amount=123, currency='CNY',
                merchant_id='test-merchant', app_id='test-app', status='paid'))
        with self.transport(handle):
            for cls in (AlipayProvider, WechatPayProvider):
                fact = await cls().verify_notification(raw, {'wechatpay-signature':'test-signature',
                    'authorization':'untrusted', 'cookie':'untrusted', 'x-shenzhi-user-id':'untrusted'})
                self.assertEqual(fact.amount, 123)

    async def test_uuid_is_unchanged_across_create_retry_query_and_entry_loss(self):
        import json
        attempts = []
        async def handle(request):
            if request.method == 'POST':
                payload = json.loads(request.content)
                self.assertEqual(payload['amount'], 123)
                self.assertEqual(payload['order_id'], self.order.order_id)
                attempts.append(payload)
                if len(attempts) % 2:
                    raise httpx.ReadTimeout('response lost', request=request)
                return httpx.Response(200, json={'kind':'qr', 'code_url':'test://qr'})
            self.assertEqual(request.url.path.split('/')[-1], self.order.order_id)
            self.assertEqual(request.url.query, b'')
            return httpx.Response(200, content=b'null')
        with self.transport(handle):
            for cls in (AlipayProvider, WechatPayProvider):
                with self.assertRaisesRegex(EntitlementError, 'PAYMENT_SERVICE_FAILED'):
                    await cls().create_order(self.order)
                await cls().create_order(self.order)
                self.assertIsNone(await cls().query_order(self.order))
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(attempts[2], attempts[3])

    async def test_query_identity_limit_and_channel_failure(self):
        for status, data, error in ((409, {'error':'PAYMENT_ENTRY_UNAVAILABLE'}, 'PAYMENT_ENTRY_UNAVAILABLE'), (409, {'error':'PAYMENT_QUERY_IDENTITY_UNVERIFIED'}, 'PAYMENT_QUERY_IDENTITY_UNVERIFIED'),
                                    (503, {'error':'CHANNEL_DISABLED'}, 'PAYMENT_SERVICE_FAILED')):
            with self.transport(lambda request: httpx.Response(status, json=data)):
                with self.assertRaisesRegex(EntitlementError, error):
                    await AlipayProvider().query_order(self.order)

    async def test_wechat_merchant_and_both_app_identities_remain_strict(self):
        self.order.merchant_id = 'other'
        with self.transport(lambda request: self.fail('must not contact Payment')):
            with self.assertRaisesRegex(EntitlementError, 'PAYMENT_MERCHANT_CHANGED'):
                await WechatPayProvider().query_order(self.order)
            self.order.app_id = 'wrong-app'
            for cls in (AlipayProvider, WechatPayProvider):
                with self.assertRaisesRegex(EntitlementError, 'PAYMENT_MERCHANT_CHANGED'):
                    await cls().create_order(self.order)
                with self.assertRaisesRegex(EntitlementError, 'PAYMENT_MERCHANT_CHANGED'):
                    await cls().query_order(self.order)

    async def test_production_alipay_has_no_expected_seller_or_special_amount_limit(self):
        with patch.dict(os.environ, {'ENVIRONMENT':'production'}):
            self.order.merchant_id = 'historical-seller'
            self.order.amount = 1990
            with self.transport(lambda request: httpx.Response(200, json={'kind':'qr', 'code_url':'test://qr'})):
                self.assertEqual((await AlipayProvider().create_order(self.order))['kind'], 'qr')

    def test_mock_requires_explicit_development_switches(self):
        for env in ({'ENVIRONMENT':'production', 'BILLING_MOCK_ENABLED':'true'},
                    {'ENVIRONMENT':'development', 'BILLING_MOCK_ENABLED':'false'}):
            with patch.dict(os.environ, {**env, 'BILLING_PAYMENT_MODE':'mock'}), self.assertRaises(EntitlementError):
                provider('wechat')


def signed_alipay_body(order_id, amount):
    key = serialization.load_pem_private_key(Path(os.environ['PAYMENT_TEST_PRIVATE_KEY_FILE']).read_bytes(), password=None)
    values = dict(out_trade_no=order_id, trade_no='test-'+order_id, total_amount=f'{amount//100}.{amount%100:02d}',
        app_id='test-app', seller_id='test-merchant', trade_status='TRADE_SUCCESS')
    content = '&'.join(f'{k}={v}' for k,v in sorted(values.items())).encode()
    import base64
    signature = base64.b64encode(key.sign(content, padding.PKCS1v15(), hashes.SHA256())).decode()
    return urlencode({**values, 'sign_type':'RSA2', 'sign':signature})


def signed_wechat_body(order_id, amount):
    import base64
    import json
    import time
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = serialization.load_pem_private_key(Path(os.environ['PAYMENT_TEST_PRIVATE_KEY_FILE']).read_bytes(), password=None)
    value = dict(appid='test-app', mchid='test-merchant', out_trade_no=order_id,
        transaction_id='test-'+order_id, trade_state='SUCCESS', amount=dict(total=amount, currency='CNY'))
    nonce, associated = b'0123456789ab', b'transaction'
    ciphertext = AESGCM(b'0123456789abcdef0123456789abcdef').encrypt(nonce, json.dumps(value).encode(), associated)
    body = json.dumps(dict(id='test-event', event_type='TRANSACTION.SUCCESS', resource_type='encrypt-resource',
        resource=dict(algorithm='AEAD_AES_256_GCM', nonce=nonce.decode(), associated_data=associated.decode(),
                      ciphertext=base64.b64encode(ciphertext).decode()))).encode()
    timestamp = str(int(time.time()))
    content = timestamp.encode()+b'\n'+nonce+b'\n'+body+b'\n'
    signature = base64.b64encode(key.sign(content, padding.PKCS1v15(), hashes.SHA256())).decode()
    return body, {'wechatpay-serial':'PUB_KEY_ID_TEST', 'wechatpay-nonce':nonce.decode(),
        'wechatpay-timestamp':timestamp, 'wechatpay-signature':signature}


@unittest.skipUnless(os.getenv('PAYMENT_TEST_URL'), 'Isolated Java Payment not selected')
class JavaIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'ALIPAY_APP_ID':'test-app',
            'WECHAT_APP_ID':'test-app', 'WECHAT_MCH_ID':'test-merchant',
            'PAYMENT_SERVICE_URL':os.environ['PAYMENT_TEST_URL'], 'PAYMENT_SERVICE_TOKEN':'internal-test'}))

    async def test_real_java_sdk_notification_round_trip(self):
        raw = signed_alipay_body('a'*32, 123).encode()
        fact = await AlipayProvider().verify_notification(raw, {})
        self.assertEqual((fact.amount, fact.status), (123, 'paid'))
        with self.assertRaises(EntitlementError):
            await AlipayProvider().verify_notification(raw.replace(b'1.23', b'1.24'), {})

    async def test_real_java_wechat_decryption_round_trip(self):
        raw, headers = signed_wechat_body('b'*32, 123)
        fact = await WechatPayProvider().verify_notification(raw, headers)
        self.assertEqual((fact.amount, fact.status, fact.order_id), (123, 'paid', 'b'*32))
        with self.assertRaises(EntitlementError):
            await WechatPayProvider().verify_notification(raw+b' ', headers)
