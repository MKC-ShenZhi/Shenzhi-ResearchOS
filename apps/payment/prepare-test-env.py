"""Generate throwaway SDK fixtures, never import merchant configuration.

Run with Backend's uv environment. Output is ignored .cache/payment-java-tests.
"""
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[2]
directory = ROOT / '.cache' / 'payment-java-tests'
directory.mkdir(parents=True, exist_ok=True)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(directory / 'private.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
(directory / 'public.pem').write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
    serialization.PublicFormat.SubjectPublicKeyInfo))
(directory / 'payment.env').write_text('''PAYMENT_SERVICE_TOKEN=internal-test
ALIPAY_ENABLED=true
ALIPAY_APP_ID=test-app
ALIPAY_SANDBOX=true
ALIPAY_PRIVATE_KEY_FILE=/test-keys/private.pem
ALIPAY_PUBLIC_KEY_FILE=/test-keys/public.pem
ALIPAY_NOTIFY_URL=https://web.example.test/api/payment-notifications/alipay
WECHAT_ENABLED=true
WECHAT_APP_ID=test-app
WECHAT_MCH_ID=test-merchant
WECHAT_CERT_SERIAL=test-serial
WECHAT_API_V3_KEY=0123456789abcdef0123456789abcdef
WECHAT_PRIVATE_KEY_FILE=/test-keys/private.pem
WECHAT_PUBLIC_KEY_FILE=/test-keys/public.pem
WECHAT_PUBLIC_KEY_ID=PUB_KEY_ID_TEST
WECHAT_NOTIFY_URL=https://web.example.test/api/payment-notifications/wechat
''', encoding='utf-8')
print('Throwaway fixtures ready in .cache/payment-java-tests; never use them for merchant transactions.')
