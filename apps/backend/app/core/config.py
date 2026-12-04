"""Server-only provider settings. Keys never appear in the public config."""
import math
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


DEFAULT_OPENREVIEW_API_BASE_URL = 'https://api2.openreview.net'
DEFAULT_MICROSOFT_TRANSLATION_ENDPOINT = 'https://api.cognitive.microsofttranslator.com'
MICROSOFT_TRANSLATION_GEOGRAPHIC_ENDPOINTS = frozenset({
    'api-nam.cognitive.microsofttranslator.com',
    'api-eur.cognitive.microsofttranslator.com',
    'api-apc.cognitive.microsofttranslator.com',
})


@dataclass(frozen=True)
class PaperResourceConfig:
    timeout_seconds: float
    max_size_bytes: int
    openreview_api_base_url: str
    openreview_username: str
    openreview_password: str


@dataclass(frozen=True)
class PaperTranslationConfig:
    enabled: bool
    provider: str
    app_id: str
    api_key: str = field(repr=False)
    model_type: str = 'nmt'
    timeout_seconds: float = 8.0
    max_request_chars: int = 6000
    use_terminology: bool = False
    total_timeout_seconds: float = 90.0
    qps: float = 1.0
    max_queue_seconds: float = 2.0
    hourly_request_limit: int = 10
    daily_character_limit: int = 30_000
    youdao_app_key: str = field(default='', repr=False)
    youdao_app_secret: str = field(default='', repr=False)
    youdao_timeout_seconds: float = 15.0
    youdao_max_request_chars: int = 5000
    youdao_qps: float = 1.0
    youdao_domain: str = 'general'
    youdao_vocab_id: str = field(default='', repr=False)
    baidu_monthly_character_limit: int = 0
    youdao_monthly_character_limit: int = 0
    microsoft_api_key: str = field(default='', repr=False)
    microsoft_region: str = ''
    microsoft_endpoint: str = DEFAULT_MICROSOFT_TRANSLATION_ENDPOINT
    microsoft_endpoint_kind: str = 'global'
    microsoft_timeout_seconds: float = 20.0
    microsoft_max_request_chars: int = 6000
    microsoft_qps: float = 1.0
    microsoft_monthly_character_limit: int = 1_900_000
    microsoft_characters_per_minute: int = 30_000

    @property
    def configured(self) -> bool:
        if not self.enabled:
            return False
        if self.provider == 'baidu':
            return bool(self.app_id and self.api_key) and self.model_type in {'llm', 'nmt'}
        if self.provider == 'youdao':
            return bool(self.youdao_app_key and self.youdao_app_secret)
        if self.provider == 'microsoft':
            return bool(
                self.microsoft_api_key
                and self.microsoft_region
                and self.microsoft_monthly_character_limit > 0
                and self.microsoft_characters_per_minute > 0
                and self.microsoft_endpoint_kind in {'global', 'resource'}
            )
        return False

    @property
    def supported_provider(self) -> bool:
        return self.provider in {'baidu', 'youdao', 'microsoft'}

    @property
    def active_max_request_chars(self) -> int:
        if self.provider == 'youdao':
            return self.youdao_max_request_chars
        if self.provider == 'microsoft':
            return self.microsoft_max_request_chars
        return self.max_request_chars

    @property
    def active_timeout_seconds(self) -> float:
        if self.provider == 'youdao':
            return self.youdao_timeout_seconds
        if self.provider == 'microsoft':
            return self.microsoft_timeout_seconds
        return self.timeout_seconds

    @property
    def active_qps(self) -> float:
        if self.provider == 'youdao':
            return self.youdao_qps
        if self.provider == 'microsoft':
            return self.microsoft_qps
        return self.qps

    @property
    def active_monthly_character_limit(self) -> int:
        if self.provider == 'baidu':
            return self.baidu_monthly_character_limit
        if self.provider == 'youdao':
            return self.youdao_monthly_character_limit
        return self.microsoft_monthly_character_limit

    @property
    def active_characters_per_minute(self) -> int:
        return self.microsoft_characters_per_minute if self.provider == 'microsoft' else 0

    @property
    def active_max_queue_seconds(self) -> float:
        return self.max_queue_seconds


def _positive_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value > 0 else default


def _nonnegative_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return max(0, value)


def normalize_microsoft_translation_endpoint(value: str) -> tuple[str, str]:
    """Accept only official Microsoft endpoints or a resource-owned Azure hostname."""
    try:
        parsed = urlsplit(value.strip())
        hostname = (parsed.hostname or '').lower()
        port = parsed.port
    except (AttributeError, TypeError, ValueError):
        return '', ''
    if (
        parsed.scheme.lower() != 'https'
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ('', '/')
        or parsed.query
        or parsed.fragment
    ):
        return '', ''
    if hostname == 'api.cognitive.microsofttranslator.com':
        return DEFAULT_MICROSOFT_TRANSLATION_ENDPOINT, 'global'
    if hostname in MICROSOFT_TRANSLATION_GEOGRAPHIC_ENDPOINTS:
        return f'https://{hostname}', 'global'
    suffix = '.cognitiveservices.azure.com'
    resource_name = hostname[:-len(suffix)] if hostname.endswith(suffix) else ''
    if resource_name and re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?', resource_name):
        return f'https://{hostname}', 'resource'
    return '', ''


def normalize_openreview_api_base_url(value: str) -> str:
    """Return a trusted OpenReview HTTPS origin or the safe default."""
    try:
        candidate = value.strip()
        parsed = urlsplit(candidate)
        hostname = (parsed.hostname or '').lower()
        port = parsed.port
    except (AttributeError, TypeError, ValueError):
        return DEFAULT_OPENREVIEW_API_BASE_URL

    trusted_hostname = (
        hostname == 'openreview.net'
        or hostname.endswith('.openreview.net')
    )
    if (
        parsed.scheme.lower() != 'https'
        or not trusted_hostname
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ('', '/')
        or parsed.query
        or parsed.fragment
    ):
        return DEFAULT_OPENREVIEW_API_BASE_URL
    return f'https://{hostname}'


def paper_resource_config() -> PaperResourceConfig:
    timeout = _positive_float('PAPER_RESOURCE_TIMEOUT', 30.0)
    max_size_mb = _positive_float('PAPER_MAX_SIZE_MB', 150.0)
    openreview_api_base_url = normalize_openreview_api_base_url(
        os.getenv(
            'OPENREVIEW_API_BASE_URL',
            DEFAULT_OPENREVIEW_API_BASE_URL,
        )
    )
    return PaperResourceConfig(
        timeout_seconds=timeout,
        max_size_bytes=int(max_size_mb * 1024 * 1024),
        openreview_api_base_url=openreview_api_base_url,
        openreview_username=os.getenv('OPENREVIEW_USERNAME', '').strip(),
        openreview_password=os.getenv('OPENREVIEW_PASSWORD', ''),
    )


def paper_translation_config() -> PaperTranslationConfig:
    model_type = os.getenv('BAIDU_TRANSLATION_MODEL_TYPE', 'nmt').strip().lower()
    domain = os.getenv('YOUDAO_TRANSLATION_DOMAIN', 'general').strip().lower()
    microsoft_endpoint, microsoft_endpoint_kind = normalize_microsoft_translation_endpoint(
        os.getenv('MICROSOFT_TRANSLATION_ENDPOINT', DEFAULT_MICROSOFT_TRANSLATION_ENDPOINT)
    )
    return PaperTranslationConfig(
        enabled=os.getenv('PAPER_TRANSLATION_ENABLED', 'false').strip().lower() == 'true',
        provider=os.getenv('PAPER_TRANSLATION_PROVIDER', 'baidu').strip().lower(),
        app_id=os.getenv('BAIDU_TRANSLATION_APP_ID', '').strip(),
        api_key=os.getenv('BAIDU_TRANSLATION_API_KEY', '').strip(),
        model_type=model_type,
        timeout_seconds=min(_positive_float('BAIDU_TRANSLATION_TIMEOUT_SECONDS', 8.0), 8.0),
        max_request_chars=max(1, min(int(_positive_float('BAIDU_TRANSLATION_MAX_REQUEST_CHARS', 6000)), 6000)),
        use_terminology=os.getenv('BAIDU_TRANSLATION_USE_TERMINOLOGY', 'false').strip().lower() == 'true',
        total_timeout_seconds=min(_positive_float('PAPER_TRANSLATION_TOTAL_TIMEOUT_SECONDS', 90.0), 90.0),
        qps=min(_positive_float('BAIDU_TRANSLATION_QPS', 1.0), 20.0),
        max_queue_seconds=min(_positive_float('PAPER_TRANSLATION_MAX_QUEUE_SECONDS', 2.0), 30.0),
        hourly_request_limit=max(1, min(int(_positive_float('PAPER_TRANSLATION_HOURLY_REQUEST_LIMIT', 10)), 1000)),
        daily_character_limit=max(1, min(int(_positive_float('PAPER_TRANSLATION_DAILY_CHARACTER_LIMIT', 30_000)), 90_000)),
        youdao_app_key=os.getenv('YOUDAO_TRANSLATION_APP_KEY', '').strip(),
        youdao_app_secret=os.getenv('YOUDAO_TRANSLATION_APP_SECRET', '').strip(),
        youdao_timeout_seconds=min(_positive_float('YOUDAO_TRANSLATION_TIMEOUT_SECONDS', 15.0), 30.0),
        youdao_max_request_chars=max(1, min(int(_positive_float('YOUDAO_TRANSLATION_MAX_REQUEST_CHARS', 5000)), 6000)),
        youdao_qps=min(_positive_float('YOUDAO_TRANSLATION_QPS', 1.0), 20.0),
        youdao_domain=(
            domain if domain in {'general', 'computers', 'medicine', 'finance', 'game'} else 'general'
        ),
        youdao_vocab_id=os.getenv('YOUDAO_TRANSLATION_VOCAB_ID', '').strip(),
        baidu_monthly_character_limit=_nonnegative_int('BAIDU_TRANSLATION_MONTHLY_CHAR_LIMIT', 0),
        youdao_monthly_character_limit=_nonnegative_int('YOUDAO_TRANSLATION_MONTHLY_CHAR_LIMIT', 0),
        microsoft_api_key=os.getenv('MICROSOFT_TRANSLATION_API_KEY', '').strip(),
        microsoft_region=os.getenv('MICROSOFT_TRANSLATION_REGION', '').strip(),
        microsoft_endpoint=microsoft_endpoint,
        microsoft_endpoint_kind=microsoft_endpoint_kind,
        microsoft_timeout_seconds=min(_positive_float('MICROSOFT_TRANSLATION_TIMEOUT_SECONDS', 20.0), 30.0),
        microsoft_max_request_chars=max(
            1,
            min(_nonnegative_int('MICROSOFT_TRANSLATION_MAX_REQUEST_CHARS', 6000) or 6000, 6000),
        ),
        microsoft_qps=min(_positive_float('MICROSOFT_TRANSLATION_QPS', 1.0), 20.0),
        microsoft_monthly_character_limit=_nonnegative_int('MICROSOFT_TRANSLATION_MONTHLY_CHAR_LIMIT', 1_900_000),
        microsoft_characters_per_minute=_nonnegative_int('MICROSOFT_TRANSLATION_CHARS_PER_MINUTE', 30_000),
    )


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_FILE_CHARS = 30_000
MAX_ATTACHMENT_CHARS = 60_000
MAX_FILES = 5
UPLOAD_ACCEPT = ['.pdf', '.txt', '.md', '.markdown']
