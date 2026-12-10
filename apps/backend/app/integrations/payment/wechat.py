from .client import JavaPaymentProvider


class WechatPayProvider(JavaPaymentProvider):
    channel = 'wechat'
    app_env = 'WECHAT_APP_ID'
    merchant_env = 'WECHAT_MCH_ID'
