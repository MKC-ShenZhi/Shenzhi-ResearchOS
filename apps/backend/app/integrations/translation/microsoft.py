"""Microsoft Translator Text API 2026-06-06 adapter (standard NMT)."""

import asyncio

import httpx

from app.core.config import PaperTranslationConfig
from app.integrations.translation.provider import ProviderTranslation, TranslationProviderError


MICROSOFT_TRANSLATION_API_VERSION = '2026-06-06'
MICROSOFT_TRANSLATION_URL_PATHS = {
    'global': '/translate',
    'resource': '/translator/text/translate',
}
_LANGUAGE_ALIASES = {
    '中文': 'zh-Hans', '简体中文': 'zh-Hans', '中文（简体）': 'zh-Hans', '中文(简体)': 'zh-Hans',
    'zh': 'zh-Hans', 'zh-cn': 'zh-Hans', 'zh-hans': 'zh-Hans',
    '繁体中文': 'zh-Hant', '中文（繁体）': 'zh-Hant', 'zh-tw': 'zh-Hant', 'zh-hant': 'zh-Hant',
    '英语': 'en', 'english': 'en', '日语': 'ja', '日本語': 'ja',
    '韩语': 'ko', '韩国语': 'ko', 'korean': 'ko', '法语': 'fr', 'french': 'fr',
    '德语': 'de', 'german': 'de', '西班牙语': 'es', 'spanish': 'es',
    '意大利语': 'it', 'italian': 'it', '荷兰语': 'nl', 'dutch': 'nl',
    '葡萄牙语': 'pt', 'portuguese': 'pt', '俄语': 'ru', 'russian': 'ru',
    '泰语': 'th', 'thai': 'th', '阿拉伯语': 'ar', 'arabic': 'ar',
    '越南语': 'vi', 'vietnamese': 'vi',
}
_SUPPORTED_LANGUAGES = frozenset({
    'ar', 'de', 'en', 'es', 'fr', 'it', 'ja', 'ko', 'nl', 'pt', 'ru', 'th', 'vi',
    'zh-Hans', 'zh-Hant',
})


def _microsoft_language_code(language: str) -> str:
    normalized = language.strip()
    code = _LANGUAGE_ALIASES.get(normalized.casefold(), normalized)
    canonical = next((supported for supported in _SUPPORTED_LANGUAGES if supported.casefold() == code.casefold()), None)
    if canonical is None:
        raise TranslationProviderError('UNSUPPORTED_LANGUAGE')
    return canonical


class MicrosoftTranslationProvider:
    def __init__(self, config: PaperTranslationConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client

    def validate_target_language(self, language: str) -> None:
        _microsoft_language_code(language)

    def billable_characters(self, text: str) -> int:
        # Microsoft counts supplementary Unicode characters as two characters.
        return len(text) + sum(ord(character) > 0xFFFF for character in text)

    async def translate(
        self, text: str, source_language: str, target_language: str,
    ) -> ProviderTranslation:
        if not self.config.configured or self.config.provider != 'microsoft':
            raise TranslationProviderError('NOT_CONFIGURED')
        if not text or self.billable_characters(text) > self.config.microsoft_max_request_chars:
            raise TranslationProviderError('TEXT_TOO_LONG')
        target_code = _microsoft_language_code(target_language)
        if self.config.microsoft_endpoint_kind not in MICROSOFT_TRANSLATION_URL_PATHS:
            raise TranslationProviderError('NOT_CONFIGURED')

        url = self.config.microsoft_endpoint.rstrip('/') + MICROSOFT_TRANSLATION_URL_PATHS[
            self.config.microsoft_endpoint_kind
        ]
        body = {
            'inputs': [{
                'text': text,
                'targets': [{'language': target_code, 'deploymentName': 'general'}],
            }],
        }
        headers = {
            'Ocp-Apim-Subscription-Key': self.config.microsoft_api_key,
            'Ocp-Apim-Subscription-Region': self.config.microsoft_region,
            'Content-Type': 'application/json; charset=UTF-8',
        }
        try:
            async with asyncio.timeout(self.config.microsoft_timeout_seconds):
                response = await self.client.post(
                    url,
                    params={'api-version': MICROSOFT_TRANSLATION_API_VERSION},
                    headers=headers,
                    json=body,
                    timeout=self.config.microsoft_timeout_seconds,
                    follow_redirects=False,
                )
            if response.status_code == 401:
                raise TranslationProviderError('MICROSOFT_AUTH_FAILED')
            if response.status_code == 403:
                raise TranslationProviderError('MICROSOFT_ACCESS_OR_QUOTA')
            if response.status_code == 408:
                raise TranslationProviderError('TIMEOUT')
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
        values = payload.get('value')
        if not isinstance(values, list) or not values or not isinstance(values[0], dict):
            raise TranslationProviderError('INVALID_RESPONSE')
        translations = values[0].get('translations')
        if not isinstance(translations, list) or not translations or not isinstance(translations[0], dict):
            raise TranslationProviderError('INVALID_RESPONSE')
        translated_text = translations[0].get('text')
        if not isinstance(translated_text, str) or not translated_text.strip():
            raise TranslationProviderError('INVALID_RESPONSE')

        detected_language = values[0].get('detectedLanguage')
        resolved_source = source_language
        if isinstance(detected_language, dict):
            language = detected_language.get('language')
            if isinstance(language, str) and language.strip():
                resolved_source = language
        return ProviderTranslation(translated_text, resolved_source)
