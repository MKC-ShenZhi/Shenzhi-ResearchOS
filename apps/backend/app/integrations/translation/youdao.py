"""Youdao text translation adapter using the v3 SHA-256 signature."""

import hashlib
import asyncio
import time
import uuid

import httpx

from app.core.config import PaperTranslationConfig
from app.integrations.translation.provider import ProviderTranslation, TranslationProviderError


YOUDAO_TRANSLATION_URL = 'https://openapi.youdao.com/api'
_LANGUAGE_ALIASES = {
    'zh': 'zh-CHS', 'zh-cn': 'zh-CHS', 'zh-hans': 'zh-CHS',
    '中文': 'zh-CHS', '简体中文': 'zh-CHS', '中文（简体）': 'zh-CHS', '中文(简体)': 'zh-CHS',
    'zh-tw': 'zh-CHT', 'zh-hant': 'zh-CHT', '繁体中文': 'zh-CHT', '中文（繁体）': 'zh-CHT',
    '英语': 'en', 'english': 'en', '日语': 'ja', '日本語': 'ja',
    '韩语': 'ko', '韩国语': 'ko', 'korean': 'ko', '法语': 'fr', 'french': 'fr',
    '德语': 'de', 'german': 'de', '西班牙语': 'es', 'spanish': 'es',
    '意大利语': 'it', 'italian': 'it', '荷兰语': 'nl', 'dutch': 'nl',
    '葡萄牙语': 'pt', 'portuguese': 'pt', '俄语': 'ru', 'russian': 'ru',
    '泰语': 'th', 'thai': 'th', '阿拉伯语': 'ar', 'arabic': 'ar',
    '印度尼西亚语': 'id', 'indonesian': 'id', '越南语': 'vi', 'vietnamese': 'vi',
}
_SUPPORTED_LANGUAGES = frozenset({
    'ar', 'de', 'en', 'es', 'fr', 'id', 'it', 'ja', 'ko', 'nl', 'pt', 'ru', 'th', 'vi',
    'zh-CHS', 'zh-CHT', 'auto',
})


def _youdao_language_code(language: str, *, allow_auto: bool = False) -> str:
    normalized = language.strip()
    code = _LANGUAGE_ALIASES.get(normalized.casefold(), normalized)
    if code.casefold() == 'auto':
        if allow_auto:
            return 'auto'
        raise TranslationProviderError('UNSUPPORTED_LANGUAGE')
    canonical = next((supported for supported in _SUPPORTED_LANGUAGES if supported.casefold() == code.casefold()), None)
    if canonical is None:
        raise TranslationProviderError('UNSUPPORTED_LANGUAGE')
    return canonical


def _youdao_input(text: str) -> str:
    """Build Youdao's v3 signature input using Unicode code points."""
    return text if len(text) <= 20 else text[:10] + str(len(text)) + text[-10:]


def _youdao_sign(app_key: str, app_secret: str, text: str, salt: str, curtime: str) -> str:
    raw = app_key + _youdao_input(text) + salt + curtime + app_secret
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


class YoudaoTranslationProvider:
    def __init__(self, config: PaperTranslationConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client

    def validate_target_language(self, language: str) -> None:
        _youdao_language_code(language)

    def billable_characters(self, text: str) -> int:
        return len(text)

    async def translate(
        self, text: str, source_language: str, target_language: str,
    ) -> ProviderTranslation:
        if not self.config.configured or self.config.provider != 'youdao':
            raise TranslationProviderError('NOT_CONFIGURED')
        if not text or len(text) > self.config.youdao_max_request_chars:
            raise TranslationProviderError('TEXT_TOO_LONG')

        source_code = _youdao_language_code(source_language, allow_auto=True)
        target_code = _youdao_language_code(target_language)
        salt = str(uuid.uuid4())
        curtime = str(int(time.time()))
        form = {
            'q': text,
            'from': source_code,
            'to': target_code,
            'appKey': self.config.youdao_app_key,
            'salt': salt,
            'curtime': curtime,
            'signType': 'v3',
            'sign': _youdao_sign(
                self.config.youdao_app_key, self.config.youdao_app_secret, text, salt, curtime,
            ),
        }
        if self.config.youdao_domain != 'general':
            form['domain'] = self.config.youdao_domain
        if self.config.youdao_vocab_id:
            form['vocabId'] = self.config.youdao_vocab_id
        try:
            async with asyncio.timeout(self.config.youdao_timeout_seconds):
                response = await self.client.post(
                    YOUDAO_TRANSLATION_URL,
                    data=form,
                    timeout=self.config.youdao_timeout_seconds,
                    follow_redirects=False,
                )
            if response.status_code == 429:
                raise TranslationProviderError('UPSTREAM_RATE_LIMIT')
            response.raise_for_status()
            payload = response.json()
        except TranslationProviderError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise TranslationProviderError('TIMEOUT') from None
        except httpx.HTTPError:
            raise TranslationProviderError('UPSTREAM_HTTP') from None
        except ValueError:
            raise TranslationProviderError('INVALID_RESPONSE') from None

        if not isinstance(payload, dict):
            raise TranslationProviderError('INVALID_RESPONSE')
        error_code = str(payload.get('errorCode', ''))
        if error_code != '0':
            mapped = {
                '102': 'UNSUPPORTED_LANGUAGE',
                '103': 'TEXT_TOO_LONG',
                '108': 'YOUDAO_AUTH_FAILED',
                '110': 'YOUDAO_SERVICE_NOT_ENABLED',
                '111': 'YOUDAO_AUTH_FAILED',
                '112': 'YOUDAO_REQUEST_CONFIG',
                '203': 'YOUDAO_IP_NOT_ALLOWED',
                '205': 'YOUDAO_REQUEST_CONFIG',
                '202': 'YOUDAO_SIGNATURE_INVALID',
                '206': 'YOUDAO_TIMESTAMP_INVALID',
                '207': 'YOUDAO_REPLAYED_REQUEST',
                '301': 'UPSTREAM_ERROR',
                '302': 'UPSTREAM_ERROR',
                '303': 'UPSTREAM_ERROR',
                '304': 'TIMEOUT',
                '401': 'YOUDAO_QUOTA_EXCEEDED',
                '405': 'YOUDAO_AUTH_FAILED',
                '411': 'UPSTREAM_RATE_LIMIT',
                '412': 'UPSTREAM_RATE_LIMIT',
                '500': 'UPSTREAM_ERROR',
                '1411': 'UPSTREAM_RATE_LIMIT',
                '2411': 'UPSTREAM_RATE_LIMIT',
            }.get(error_code, f'YOUDAO_{error_code}' if error_code.isdigit() else 'UPSTREAM_ERROR')
            raise TranslationProviderError(mapped)

        translations = payload.get('translation')
        if not isinstance(translations, list) or not translations or any(
            not isinstance(item, str) or not item.strip() for item in translations
        ):
            raise TranslationProviderError('INVALID_RESPONSE')
        detected_language = payload.get('l')
        resolved_source = source_language
        if isinstance(detected_language, str) and '-' in detected_language:
            resolved_source = detected_language.split('-', 1)[0]
        return ProviderTranslation('\n'.join(translations), resolved_source)
