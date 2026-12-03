"""Server-only provider settings. Keys never appear in the public config."""
import math
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


DEFAULT_OPENREVIEW_API_BASE_URL = 'https://api2.openreview.net'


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

    @property
    def configured(self) -> bool:
        return (
            self.enabled
            and self.provider == 'baidu'
            and bool(self.app_id)
            and bool(self.api_key)
            and self.model_type in {'llm', 'nmt'}
        )


def _positive_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value > 0 else default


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
        daily_character_limit=max(1, min(int(_positive_float('PAPER_TRANSLATION_DAILY_CHARACTER_LIMIT', 30_000)), 30_000)),
    )


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_FILE_CHARS = 30_000
MAX_ATTACHMENT_CHARS = 60_000
MAX_FILES = 5
UPLOAD_ACCEPT = ['.pdf', '.txt', '.md', '.markdown']
