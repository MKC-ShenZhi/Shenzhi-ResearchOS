"""Business rules for on-demand paper text translation."""

import asyncio
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.core.config import PaperTranslationConfig
from app.core.database import database_url
from app.core.errors import BusinessError
from app.integrations.translation.provider import (
    ProviderTranslation,
    TranslationProvider,
    TranslationProviderError,
)
from app.schemas.paper_translation import PaperTranslationRequest, PaperTranslationResponse
from app.services.paper_translation_quota import (
    reserve_baidu_qps_slot,
    reserve_translation_usage,
    settle_translation_usage,
)
from app.services.translation_chunking import split_translation_text
from app.services.translation_protection import protect_translation_text


logger = logging.getLogger(__name__)


ERROR_MESSAGES = {
    'NOT_CONFIGURED': ('翻译服务尚未配置', 503),
    'TEXT_TOO_LONG': ('单次翻译分段最多支持 30000 个字符', 422),
    'TIMEOUT': ('翻译请求超时，请稍后重试', 504),
    'UPSTREAM_HTTP': ('百度翻译服务暂时不可用，请稍后重试', 502),
    '52001': ('百度翻译请求超时，请稍后重试', 504),
    '52002': ('百度翻译系统暂时异常，请稍后重试', 502),
    '52003': ('百度翻译应用未获授权，请检查应用 ID 和服务开通状态', 502),
    '54000': ('百度翻译请求参数未通过校验', 502),
    '54001': ('百度翻译鉴权或签名校验失败，请检查服务端配置', 502),
    '54003': ('翻译请求过于频繁，请稍后重试', 429),
    '54004': ('百度翻译账户余额不足，请检查服务账户额度', 502),
    '54005': ('百度翻译暂时限制长文本请求，请稍后重试', 429),
    '58000': ('百度翻译未允许当前服务器 IP，请检查百度控制台设置', 502),
    '58001': ('百度暂不支持该目标语言或语言方向，请更换语种', 422),
    '58002': ('百度翻译服务当前未开通，请检查百度控制台设置', 502),
    '58003': ('百度翻译服务暂时限制了当前服务器 IP', 502),
    '90107': ('百度翻译账户认证尚未生效，请检查账户认证状态', 502),
    '20003': ('该文本未通过百度翻译内容安全检查', 422),
    'EMPTY_RESULT': ('百度翻译未返回译文，请重试', 502),
    'INVALID_RESPONSE': ('百度翻译响应格式异常', 502),
    'PROTECTED_CONTENT_LOST': ('译文中的公式或引用标记无法可靠还原，请缩短选段后重试', 502),
    'UNSUPPORTED_LANGUAGE': ('无法识别目标语言，请输入常见语言名称或百度语种代码', 422),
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
        if len(request.source_text) > 30_000:
            raise BusinessError(20001, '单次翻译最多支持 30000 个字符', 422)
        protected = protect_translation_text(request.source_text)
        try:
            chunks = split_translation_text(protected.text, min(self.config.max_request_chars, 6000))
        except ValueError as error:
            raise BusinessError(
                20001,
                '百度单次请求上限过小，无法完整保留公式或引用，请检查 BAIDU_TRANSLATION_MAX_REQUEST_CHARS。',
                422,
            ) from error
        billable_characters = sum(len(chunk) for chunk, _ in chunks)
        if billable_characters > 30_000:
            raise BusinessError(20001, '按百度实际接收字符数计，单次翻译最多支持 30000 个字符', 422)
        reservation_id: str | None = None
        reserved_date: date | None = None
        if database_url():
            try:
                reservation_id = await reserve_translation_usage(user_id, billable_characters)
            except BusinessError:
                raise
            except Exception as error:
                logger.exception('paper_translation.quota_reservation_failed')
                raise BusinessError(20004, '翻译额度服务暂不可用，请稍后重试', 503) from error
        else:
            reserved_date = await self._reserve_user_quota(user_id, billable_characters)

        translated_parts: list[str] = []
        upstream_successes = 0
        source_language = request.source_language
        try:
            for index, (chunk, separator) in enumerate(chunks, start=1):
                provider_delay = await reserve_baidu_qps_slot()
                if provider_delay:
                    await asyncio.sleep(provider_delay)
                result: ProviderTranslation = await self.provider.translate(
                    chunk,
                    request.source_language,
                    request.target_language,
                )
                upstream_successes += 1
                if index == 1:
                    source_language = result.source_language
                translated_parts.append(result.translated_text + separator)
            translated_text = protected.restore(''.join(translated_parts))
        except TranslationProviderError as error:
            partial = upstream_successes > 0
            await self._settle_usage(user_id, billable_characters, reservation_id, reserved_date, succeeded=partial)
            message, status = ERROR_MESSAGES.get(error.code, ('百度翻译服务暂不可用，请稍后重试', 502))
            if error.code == 'PROTECTED_CONTENT_LOST':
                message = f'{message}本次请求已成功调用百度，可能计入用量。'
            elif partial:
                message = f'长文本分段翻译未完成，已完成分段可能计入用量。{message}为避免重复调用，请先检查百度用量再重试。'
            code = 20001 if status == 422 else 20004
            raise BusinessError(code, message, status) from None
        except BusinessError as error:
            await self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                succeeded=upstream_successes > 0,
            )
            if upstream_successes > 0:
                message = (
                    '长文本分段翻译未完成，已完成分段可能计入用量。'
                    f'{error.message}为避免重复调用，请先检查百度用量再重试。'
                )
                raise BusinessError(error.code, message, error.status) from None
            raise
        except Exception as error:
            await self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                succeeded=upstream_successes > 0,
            )
            logger.exception('paper_translation.request_failed')
            message = '翻译服务暂不可用，请稍后重试'
            if upstream_successes > 0:
                message = '长文本分段翻译未完成，已完成分段可能计入用量。为避免重复调用，请先检查百度用量再重试。'
            raise BusinessError(20004, message, 503) from error

        await self._settle_usage(
            user_id, billable_characters, reservation_id, reserved_date, succeeded=True,
        )

        return PaperTranslationResponse(
            translated_text=translated_text,
            source_language=source_language,
            target_language=request.target_language,
            provider='baidu',
        )

    async def _settle_usage(
        self,
        user_id: str,
        characters: int,
        reservation_id: str | None,
        reserved_date: date | None,
        *,
        succeeded: bool,
    ) -> None:
        if reservation_id:
            try:
                await settle_translation_usage(reservation_id, succeeded=succeeded)
            except Exception:
                logger.exception('paper_translation.quota_settlement_failed')
        elif reserved_date and not succeeded:
            await self._refund_daily_characters(user_id, characters, reserved_date)

    async def _reserve_user_quota(self, user_id: str, characters: int) -> date:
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
            return daily_date

    async def _refund_daily_characters(self, user_id: str, characters: int, reserved_date: date) -> None:
        async with self._limit_lock:
            daily_date, daily_characters = self._daily_characters.get(user_id, (reserved_date, 0))
            if daily_date != reserved_date:
                return
            remaining = max(0, daily_characters - characters)
            self._daily_characters[user_id] = (daily_date, remaining)
