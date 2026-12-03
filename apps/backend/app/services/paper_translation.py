"""Business rules for on-demand paper text translation."""

import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.core.config import PaperTranslationConfig
from app.core.errors import BusinessError
from app.integrations.translation.provider import (
    ProviderTranslation,
    TranslationProvider,
    TranslationProviderError,
)
from app.schemas.paper_translation import PaperTranslationRequest, PaperTranslationResponse


ERROR_MESSAGES = {
    'NOT_CONFIGURED': ('翻译服务尚未配置', 503),
    'TEXT_TOO_LONG': ('单次翻译最多支持 6000 个字符', 422),
    'TIMEOUT': ('翻译请求超时，请稍后重试', 504),
    '54001': ('百度翻译鉴权失败，请检查服务端配置', 502),
    '54003': ('翻译请求过于频繁，请稍后重试', 429),
    'EMPTY_RESULT': ('百度翻译未返回译文，请重试', 502),
    'INVALID_RESPONSE': ('百度翻译响应格式异常', 502),
    'UNSUPPORTED_LANGUAGE': ('暂不支持该翻译目标语言，请选择中文、English 或日本語', 422),
}


@dataclass
class PaperTranslationService:
    config: PaperTranslationConfig
    provider: TranslationProvider
    _hourly_requests: dict[str, deque[float]] = field(default_factory=lambda: defaultdict(deque), init=False, repr=False)
    _daily_characters: dict[str, tuple[date, int]] = field(default_factory=dict, init=False, repr=False)
    _limit_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False, repr=False)

    async def translate(self, user_id: str, request: PaperTranslationRequest) -> PaperTranslationResponse:
        if not self.config.enabled:
            raise BusinessError(20004, '翻译功能尚未启用', 503)
        if not self.config.configured:
            raise BusinessError(20004, '翻译服务尚未配置', 503)
        if len(request.source_text) > min(self.config.max_request_chars, 6000):
            raise BusinessError(20001, '单次翻译最多支持 6000 个字符', 422)
        await self._reserve_user_quota(user_id, len(request.source_text))

        try:
            result: ProviderTranslation = await self.provider.translate(
                request.source_text,
                request.source_language,
                request.target_language,
            )
        except TranslationProviderError as error:
            message, status = ERROR_MESSAGES.get(error.code, ('百度翻译服务暂不可用，请稍后重试', 502))
            code = 20001 if status == 422 else 20004
            raise BusinessError(code, message, status) from None

        return PaperTranslationResponse(
            translated_text=result.translated_text,
            source_language=result.source_language,
            target_language=request.target_language,
            provider='baidu',
        )

    async def _reserve_user_quota(self, user_id: str, characters: int) -> None:
        now = time.monotonic()
        today = datetime.now(timezone.utc).date()
        async with self._limit_lock:
            requests = self._hourly_requests[user_id]
            while requests and now - requests[0] >= 3600:
                requests.popleft()
            daily_date, daily_characters = self._daily_characters.get(user_id, (today, 0))
            if daily_date != today:
                daily_date, daily_characters = today, 0
            if len(requests) >= 10:
                raise BusinessError(20004, '翻译操作已达到每小时上限，请稍后重试', 429)
            if daily_characters + characters > 30_000:
                raise BusinessError(20004, '翻译字符量已达到每日上限，请明天再试', 429)
            requests.append(now)
            self._daily_characters[user_id] = (daily_date, daily_characters + characters)
