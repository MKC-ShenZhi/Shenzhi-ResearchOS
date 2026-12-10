from .client import JavaPaymentProvider


class AlipayProvider(JavaPaymentProvider):
    channel = 'alipay'
    app_env = 'ALIPAY_APP_ID'
