"""Authenticated internal transport; only Java Payment holds channel credentials."""
import os
import httpx
from app.services.agent_entitlements.service import require, EntitlementError
from .base import PaymentFact


class JavaPaymentProvider:
    channel: str
    app_env: str
    merchant_env: str | None = None

    def __init__(self):
        self.app_id = os.getenv(self.app_env, '')
        self.merchant_id = os.getenv(self.merchant_env, '') if self.merchant_env else ''
        self.origin = os.getenv('PAYMENT_SERVICE_URL', '').rstrip('/')
        self.token = os.getenv('PAYMENT_SERVICE_TOKEN', '')
        require(not self.merchant_env or bool(self.merchant_id), self.channel.upper() + '_NOT_CONFIGURED', 503)
        require(all((self.app_id, self.origin, self.token)), self.channel.upper() + '_NOT_CONFIGURED', 503)

    async def call(self, method, path, *, body=None, raw=None, headers=None):
        try:
            async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
                response = await client.request(method, self.origin + '/internal/' + self.channel + path,
                    json=body, content=raw, headers={**(headers or {}), 'Authorization': 'Bearer ' + self.token})
                if response.status_code == 409 and response.json().get('error') == 'PAYMENT_QUERY_IDENTITY_UNVERIFIED':
                    raise EntitlementError('PAYMENT_QUERY_IDENTITY_UNVERIFIED', 409)
                if response.status_code == 409 and response.json().get('error') == 'PAYMENT_ENTRY_UNAVAILABLE':
                    raise EntitlementError('PAYMENT_ENTRY_UNAVAILABLE', 409)
                if response.status_code == 400 and path == '/verify-notification':
                    raise EntitlementError('PAYMENT_SIGNATURE_INVALID', 400)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError):
            raise EntitlementError('PAYMENT_SERVICE_FAILED', 502) from None

    async def create_order(self, order):
        require(order.app_id == self.app_id and (not self.merchant_env or order.merchant_id == self.merchant_id), 'PAYMENT_MERCHANT_CHANGED')
        return await self.call('POST', '/orders', body={
            'order_id': order.order_id, 'amount': order.amount, 'currency': order.currency,
            'app_id': order.app_id, 'merchant_id': order.merchant_id,
            'description': 'ShenZhi ' + order.plan_id})

    async def query_order(self, order):
        require(order.app_id == self.app_id and (not self.merchant_env or order.merchant_id == self.merchant_id), 'PAYMENT_MERCHANT_CHANGED')
        data = await self.call('GET', '/orders/' + order.order_id)
        return PaymentFact(**data) if data else None

    async def verify_notification(self, body, headers):
        signed_headers = {k: v for k, v in headers.items() if k.lower() in (
            'wechatpay-serial', 'wechatpay-signature', 'wechatpay-timestamp', 'wechatpay-nonce', 'wechatpay-signature-type')}
        data = await self.call('POST', '/verify-notification', raw=body,
            headers={**signed_headers, 'Content-Type': 'application/json' if self.channel == 'wechat'
                     else 'application/x-www-form-urlencoded'})
        return PaymentFact(**data)
