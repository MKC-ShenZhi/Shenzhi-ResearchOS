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
    reserve_translation_qps_slot,
    record_translation_attempt,
    record_translation_success,
    reserve_translation_provider_usage,
    record_translation_provider_attempt,
    record_translation_provider_success,
    settle_translation_provider_usage,
    reserve_translation_usage,
    settle_translation_usage,
)
from app.services.translation_chunking import split_translation_text
from app.services.translation_protection import protect_translation_text


logger = logging.getLogger(__name__)


ERROR_MESSAGES = {
    'NOT_CONFIGURED': ('翻译尚未配置', 503),
    'TEXT_TOO_LONG': ('文本超过翻译的单次请求上限，请缩短内容后重试', 422),
    'TIMEOUT': ('翻译请求超时，请稍后重试', 504),
    'UPSTREAM_HTTP': ('翻译暂时不可用，请稍后重试', 502),
    'UPSTREAM_RATE_LIMIT': ('翻译请求过于频繁，请稍后重试', 429),
    '52001': ('翻译请求超时，请稍后重试', 504),
    '52002': ('翻译服务暂时异常，请稍后重试', 502),
    '52003': ('翻译应用未获授权，请检查应用配置和服务开通状态', 502),
    '54000': ('翻译请求参数未通过校验', 502),
    '54001': ('翻译鉴权或签名校验失败，请检查服务端配置', 502),
    '54003': ('翻译请求过于频繁，请稍后重试', 429),
    '54004': ('翻译账户额度不足，请检查账户用量', 502),
    '54005': ('翻译服务暂时限制长文本请求，请稍后重试', 429),
    '58000': ('翻译服务未允许当前服务器 IP，请检查服务配置', 502),
    '58001': ('翻译暂不支持该目标语言或语言方向，请更换语种', 422),
    '58002': ('翻译服务尚未开通，请检查服务配置', 502),
    '58003': ('翻译服务暂时限制了当前服务器 IP', 502),
    '58004': ('翻译模型配置异常', 503),
    '59002': ('翻译指令配置异常', 503),
    '59003': ('翻译文本超过单次长度限制', 422),
    '59004': ('翻译请求过于频繁，请稍后重试', 429),
    '59005': ('翻译服务标签配置异常', 503),
    '59006': ('科研文本标签解析失败', 502),
    '59007': ('翻译服务标签配置异常', 503),
    '90107': ('翻译账户认证尚未生效，请检查账户认证状态', 502),
    '20003': ('该文本未通过翻译内容安全检查', 422),
    'EMPTY_RESULT': ('翻译未返回译文，请重试', 502),
    'INVALID_RESPONSE': ('翻译响应格式异常', 502),
    'PROTECTED_CONTENT_LOST': ('译文中的公式或引用标记无法可靠还原，请缩短选段后重试', 502),
    'UNSUPPORTED_LANGUAGE': ('当前翻译服务不支持该目标语言，请选择其支持的语种', 422),
    'YOUDAO_AUTH_FAILED': ('翻译应用未获授权，请检查应用配置和服务开通状态', 502),
    'YOUDAO_SERVICE_NOT_ENABLED': ('翻译服务尚未为此应用开通', 502),
    'YOUDAO_SIGNATURE_INVALID': ('翻译签名校验失败，请检查服务端凭据', 502),
    'YOUDAO_TIMESTAMP_INVALID': ('翻译时间戳校验失败，请检查服务器时间', 502),
    'YOUDAO_REPLAYED_REQUEST': ('翻译服务拒绝了重复请求，请稍后重试', 502),
    'YOUDAO_REQUEST_CONFIG': ('翻译请求配置有误，请检查服务端配置', 503),
    'YOUDAO_IP_NOT_ALLOWED': ('翻译服务未允许当前服务器 IP，请检查服务配置', 502),
    'YOUDAO_QUOTA_EXCEEDED': ('翻译账户额度不足，请检查账户用量', 502),
    'MICROSOFT_AUTH_FAILED': ('翻译服务认证失败，请检查服务端配置', 502),
    'MICROSOFT_ACCESS_OR_QUOTA': ('翻译服务权限或账户额度异常，请检查配置和用量', 502),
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
        try:
            self.provider.validate_target_language(request.target_language)
        except TranslationProviderError as error:
            message, status = ERROR_MESSAGES[error.code]
            raise BusinessError(20001, message, status) from None
        protected = protect_translation_text(request.source_text)
        try:
            chunks = split_translation_text(
                protected.text,
                self.config.active_max_request_chars,
                character_count=self.provider.billable_characters,
            )
        except ValueError as error:
            raise BusinessError(
                20001,
                '翻译单次请求上限过小，无法完整保留公式或引用，请检查翻译配置。',
                422,
            ) from error
        billable_characters = sum(self.provider.billable_characters(chunk) for chunk, _ in chunks)
        if billable_characters > 30_000:
            raise BusinessError(20001, '按发送给翻译服务的字符数计，单次翻译最多支持 30000 个字符', 422)
        reservation_id: str | None = None
        provider_reservation_id: str | None = None
        reserved_date: date | None = None
        if database_url():
            try:
                provider_reservation_id = await reserve_translation_provider_usage(
                    self.config.provider,
                    billable_characters,
                    monthly_character_limit=self.config.active_monthly_character_limit,
                )
                reservation_id = await reserve_translation_usage(
                    user_id,
                    billable_characters,
                    hourly_request_limit=self.config.hourly_request_limit,
                    daily_character_limit=self.config.daily_character_limit,
                )
            except BusinessError:
                if provider_reservation_id:
                    await self._settle_provider_usage(
                        provider_reservation_id, billable_characters,
                        attempted_characters=0, succeeded_characters=0,
                    )
                raise
            except Exception as error:
                if provider_reservation_id:
                    await self._settle_provider_usage(
                        provider_reservation_id, billable_characters,
                        attempted_characters=0, succeeded_characters=0,
                    )
                logger.exception('paper_translation.quota_reservation_failed')
                raise BusinessError(20004, '翻译额度服务暂不可用，请稍后重试', 503) from error
        else:
            if self.config.active_monthly_character_limit > 0 or self.config.active_characters_per_minute > 0:
                raise BusinessError(20004, '翻译额度服务暂不可用，请稍后重试', 503)
            reserved_date = await self._reserve_user_quota(
                user_id, billable_characters,
                hourly_request_limit=self.config.hourly_request_limit,
                daily_character_limit=self.config.daily_character_limit,
            )

        translated_parts: list[str] = []
        attempted_characters = 0
        succeeded_characters = 0
        source_language = request.source_language
        try:
            async with asyncio.timeout(self.config.total_timeout_seconds):
                for index, (chunk, separator) in enumerate(chunks, start=1):
                    chunk_characters = self.provider.billable_characters(chunk)
                    provider_delay = await reserve_translation_qps_slot(
                        provider=self.config.provider,
                        characters=chunk_characters,
                        characters_per_minute=self.config.active_characters_per_minute,
                        qps=self.config.active_qps,
                        max_queue_seconds=self.config.max_queue_seconds,
                    )
                    if provider_delay:
                        await asyncio.sleep(provider_delay)
                    next_attempted_characters = attempted_characters + chunk_characters
                    attempted_characters = next_attempted_characters
                    if reservation_id:
                        await record_translation_attempt(reservation_id, attempted_characters)
                    if provider_reservation_id:
                        await record_translation_provider_attempt(provider_reservation_id, attempted_characters)
                    # Once dispatch begins, timeout/cancellation/process loss can leave
                    # the provider outcome unknown; conservatively count those chars.
                    result: ProviderTranslation = await self.provider.translate(
                        chunk,
                        request.source_language,
                        request.target_language,
                    )
                    succeeded_characters += chunk_characters
                    if reservation_id:
                        await record_translation_success(
                            reservation_id, attempted_characters, succeeded_characters,
                        )
                    if provider_reservation_id:
                        await record_translation_provider_success(
                            provider_reservation_id, attempted_characters, succeeded_characters,
                        )
                    if index == 1:
                        source_language = result.source_language
                    translated_parts.append(result.translated_text + separator)
                translated_text = protected.restore(''.join(translated_parts))
        except asyncio.CancelledError:
            await asyncio.shield(self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                provider_reservation_id=provider_reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            ))
            raise
        except TimeoutError:
            await asyncio.shield(self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                provider_reservation_id=provider_reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            ))
            message = '整次翻译超过服务时限，请稍后重试。'
            if attempted_characters:
                message = '整次翻译超过服务时限；已发送部分可能计入翻译用量，请核对账户用量后再重试。'
            raise BusinessError(20004, message, 504) from None
        except TranslationProviderError as error:
            partial = succeeded_characters > 0
            await asyncio.shield(self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                provider_reservation_id=provider_reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            ))
            message, status = ERROR_MESSAGES.get(error.code, ('翻译暂时不可用，请稍后重试', 502))
            if error.code == 'PROTECTED_CONTENT_LOST':
                message = f'{message}本次请求已成功调用翻译服务，可能计入用量。'
            elif attempted_characters > succeeded_characters:
                message = f'{message}已发送部分可能计入翻译用量，请检查账户用量后再重试。'
            elif partial:
                message = f'长文本分段翻译未完成，已完成分段可能计入用量。{message}为避免重复调用，请先核对翻译用量再重试。'
            code = 20001 if status == 422 else 20004
            raise BusinessError(code, message, status) from None
        except BusinessError as error:
            await asyncio.shield(self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                provider_reservation_id=provider_reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            ))
            if succeeded_characters > 0:
                message = (
                    '长文本分段翻译未完成，已完成分段可能计入用量。'
                    f'{error.message}为避免重复调用，请先核对翻译用量再重试。'
                )
                raise BusinessError(error.code, message, error.status) from None
            raise
        except Exception as error:
            await asyncio.shield(self._settle_usage(
                user_id, billable_characters, reservation_id, reserved_date,
                provider_reservation_id=provider_reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            ))
            logger.exception('paper_translation.request_failed')
            message = '翻译暂不可用，请稍后重试'
            if succeeded_characters > 0:
                message = '长文本分段翻译未完成，已完成分段可能计入用量。为避免重复调用，请先核对翻译用量再重试。'
            elif attempted_characters > 0:
                message = '翻译结果未知，已发送内容可能计入翻译用量；请核对账户用量后再重试。'
            raise BusinessError(20004, message, 503) from error

        await asyncio.shield(self._settle_usage(
            user_id, billable_characters, reservation_id, reserved_date,
            provider_reservation_id=provider_reservation_id,
            attempted_characters=attempted_characters,
            succeeded_characters=succeeded_characters,
        ))

        return PaperTranslationResponse(
            translated_text=translated_text,
            source_language=source_language,
            target_language=request.target_language,
            provider=self.config.provider,
        )

    async def _settle_usage(
        self,
        user_id: str,
        characters: int,
        reservation_id: str | None,
        reserved_date: date | None,
        *,
        provider_reservation_id: str | None,
        attempted_characters: int,
        succeeded_characters: int,
    ) -> None:
        if reservation_id:
            try:
                await settle_translation_usage(
                    reservation_id,
                    attempted_characters=attempted_characters,
                    succeeded_characters=succeeded_characters,
                    succeeded=succeeded_characters == characters,
                )
            except Exception:
                logger.exception('paper_translation.quota_settlement_failed')
        elif reserved_date and attempted_characters < characters:
            await self._refund_daily_characters(
                user_id, characters - attempted_characters, reserved_date,
            )
        if provider_reservation_id:
            await self._settle_provider_usage(
                provider_reservation_id, characters,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
            )

    async def _settle_provider_usage(
        self,
        reservation_id: str,
        characters: int,
        *,
        attempted_characters: int,
        succeeded_characters: int,
    ) -> None:
        try:
            await settle_translation_provider_usage(
                reservation_id,
                attempted_characters=attempted_characters,
                succeeded_characters=succeeded_characters,
                succeeded=succeeded_characters == characters,
            )
        except Exception:
            logger.exception('paper_translation.provider_usage_settlement_failed')

    async def _reserve_user_quota(
        self,
        user_id: str,
        characters: int,
        *,
        hourly_request_limit: int,
        daily_character_limit: int,
    ) -> date:
        now = time.monotonic()
        today = datetime.now(timezone.utc).date()
        async with self._limit_lock:
            requests = self._hourly_requests[user_id]
            while requests and now - requests[0] >= 3600:
                requests.popleft()
            daily_date, daily_characters = self._daily_characters.get(user_id, (today, 0))
            if daily_date != today:
                daily_date, daily_characters = today, 0
            if len(requests) >= hourly_request_limit:
                raise BusinessError(20004, '翻译操作已达到每小时上限，请稍后重试', 429)
            if daily_characters + characters > daily_character_limit:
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
