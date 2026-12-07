"""Baidu Open Platform AI text translation adapter."""

import asyncio

import httpx

from app.core.config import PaperTranslationConfig
from app.integrations.translation.provider import (
    ProviderTranslation,
    TranslationProviderError,
)


BAIDU_TRANSLATION_URL = 'https://fanyi-api.baidu.com/ait/api/aiTextTranslate'
ACADEMIC_REFERENCE = (
    '采用准确、严谨的科研论文语言进行翻译，保持专业术语一致，忠实于原文；'
    '不要总结、扩写或添加解释。尽量保留数学公式、变量、引用编号和段落结构。'
)


TARGET_LANGUAGE_CODES = {
    '中文（简体）': 'zh',
    '中文(简体)': 'zh',
    '简体中文': 'zh',
    '中文': 'zh',
    '英语': 'en',
    'en': 'en',
    'english': 'en',
    '日语': 'jp',
    'jp': 'jp',
    '日本語': 'jp',
    '韩语': 'kor',
    '한국어': 'kor',
    'korean': 'kor',
    '法语': 'fra',
    'fra': 'fra',
    'french': 'fra',
    '西班牙语': 'spa',
    'spa': 'spa',
    'spanish': 'spa',
    '泰语': 'th',
    'thai': 'th',
    '阿拉伯语': 'ara',
    'arabic': 'ara',
    '俄语': 'ru',
    'russian': 'ru',
    '葡萄牙语': 'pt',
    'portuguese': 'pt',
    '德语': 'de',
    'german': 'de',
    '意大利语': 'it',
    'italian': 'it',
    '希腊语': 'el',
    'greek': 'el',
    '荷兰语': 'nl',
    'dutch': 'nl',
    '波兰语': 'pl',
    'polish': 'pl',
    '保加利亚语': 'bul',
    'bul': 'bul',
    'bulgarian': 'bul',
    '爱沙尼亚语': 'est',
    'estonian': 'est',
    '丹麦语': 'dan',
    'danish': 'dan',
    '芬兰语': 'fin',
    'finnish': 'fin',
    '捷克语': 'cs',
    'czech': 'cs',
    '罗马尼亚语': 'rom',
    'romanian': 'rom',
    '斯洛文尼亚语': 'slo',
    'slovenian': 'slo',
    '瑞典语': 'swe',
    'swedish': 'swe',
    '匈牙利语': 'hu',
    'hungarian': 'hu',
    '繁体中文': 'cht',
    'traditional chinese': 'cht',
    '越南语': 'vie',
    'vietnamese': 'vie',
}

SUPPORTED_LANGUAGE_CODES = frozenset(TARGET_LANGUAGE_CODES.values())


def _baidu_language_code(language: str) -> str:
    normalized = language.strip()
    known = TARGET_LANGUAGE_CODES.get(normalized.casefold())
    if known:
        return known
    language_code = normalized.lower()
    if language_code in SUPPORTED_LANGUAGE_CODES:
        return language_code
    raise TranslationProviderError('UNSUPPORTED_LANGUAGE')


class BaiduTranslationProvider:
    def __init__(self, config: PaperTranslationConfig, client: httpx.AsyncClient):
        self.config = config
        self.client = client

    def validate_target_language(self, language: str) -> None:
        _baidu_language_code(language)

    def billable_characters(self, text: str) -> int:
        return len(text)

    async def translate(
        self, text: str, source_language: str, target_language: str,
    ) -> ProviderTranslation:
        if not self.config.configured:
            raise TranslationProviderError('NOT_CONFIGURED')
        if not text or len(text) > self.config.max_request_chars:
            raise TranslationProviderError('TEXT_TOO_LONG')
        target_code = _baidu_language_code(target_language)

        payload: dict[str, str | int] = {
            'appid': self.config.app_id,
            'from': source_language,
            'to': target_code,
            'q': text,
            'model_type': self.config.model_type,
            'needIntervene': int(self.config.use_terminology),
        }
        if self.config.model_type == 'llm':
            payload['reference'] = ACADEMIC_REFERENCE

        try:
            async with asyncio.timeout(self.config.timeout_seconds):
                response = await self.client.post(
                    BAIDU_TRANSLATION_URL,
                    headers={
                        'Authorization': f'Bearer {self.config.api_key}',
                        'Content-Type': 'application/json',
                    },
                    json=payload,
                    timeout=self.config.timeout_seconds,
                    follow_redirects=False,
                )
            if response.status_code in {401, 403}:
                raise TranslationProviderError('54001')
            if response.status_code == 429:
                raise TranslationProviderError('54003')
            response.raise_for_status()
            data = response.json()
        except TranslationProviderError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise TranslationProviderError('TIMEOUT') from None
        except httpx.HTTPError:
            raise TranslationProviderError('UPSTREAM_HTTP') from None
        except ValueError:
            raise TranslationProviderError('INVALID_RESPONSE') from None

        if not isinstance(data, dict):
            raise TranslationProviderError('INVALID_RESPONSE')
        error_code = str(data.get('error_code', ''))
        if error_code not in {'', '52000'}:
            raise TranslationProviderError(error_code)

        items = data.get('trans_result')
        if not isinstance(items, list) or not items or any(
            not isinstance(item, dict) or not isinstance(item.get('dst'), str)
            for item in items
        ):
            raise TranslationProviderError('INVALID_RESPONSE')
        translated_text = '\n'.join(item['dst'] for item in items).strip()
        if not translated_text:
            raise TranslationProviderError('EMPTY_RESULT')
        detected_language = data.get('from')
        return ProviderTranslation(
            translated_text=translated_text,
            source_language=detected_language if isinstance(detected_language, str) else source_language,
        )
