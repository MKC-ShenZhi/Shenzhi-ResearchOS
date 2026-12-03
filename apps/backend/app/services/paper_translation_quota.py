"""Shared, privacy-minimal reservations for paper translation quotas."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from sqlalchemy import text

from app.core.database import database_url, session_scope
from app.core.errors import BusinessError


_local_rate_lock = asyncio.Lock()
_local_next_slot = 0.0


async def reserve_translation_usage(
    user_id: str,
    characters: int,
    *,
    hourly_request_limit: int = 10,
    daily_character_limit: int = 30_000,
) -> str:
    reservation_id = str(uuid4())
    async with session_scope() as session:
        # Serialize this user's check-and-reserve across all Backend instances.
        await session.execute(
            text('SELECT pg_advisory_xact_lock(hashtextextended(:user_id, 0))'),
            {'user_id': user_id},
        )
        await session.execute(
            text("DELETE FROM paper_translation_usage WHERE user_id = :user_id AND created_at < now() - interval '1 day'"),
            {'user_id': user_id},
        )
        await session.execute(
            text("""
                UPDATE paper_translation_usage
                SET status = 'failed'
                WHERE user_id = :user_id
                  AND status = 'reserved'
                  AND created_at < now() - interval '10 minutes'
            """),
            {'user_id': user_id},
        )
        usage = (
            await session.execute(
                text("""
                    SELECT
                        count(*) FILTER (
                            WHERE created_at >= now() - interval '1 hour'
                        ) AS hourly_requests,
                        coalesce(sum(characters) FILTER (
                            WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
                              AND status IN ('reserved', 'succeeded')
                        ), 0) AS daily_characters
                    FROM paper_translation_usage
                    WHERE user_id = :user_id
                """),
                {'user_id': user_id},
            )
        ).mappings().one()
        if usage['hourly_requests'] >= hourly_request_limit:
            raise BusinessError(20004, '翻译操作已达到每小时上限，请稍后重试', 429)
        if usage['daily_characters'] + characters > daily_character_limit:
            raise BusinessError(20004, '翻译字符量已达到每日上限，请明天再试', 429)
        await session.execute(
            text("""
                INSERT INTO paper_translation_usage (id, user_id, characters, status)
                VALUES (:id, :user_id, :characters, 'reserved')
            """),
            {'id': reservation_id, 'user_id': user_id, 'characters': characters},
        )
    return reservation_id


async def settle_translation_usage(reservation_id: str, *, succeeded: bool) -> None:
    status = 'succeeded' if succeeded else 'failed'
    async with session_scope() as session:
        await session.execute(
            text("""
                UPDATE paper_translation_usage
                SET status = :status
                WHERE id = :id AND status = 'reserved'
            """),
            {'id': reservation_id, 'status': status},
        )


async def reserve_baidu_qps_slot(*, max_queue_seconds: float = 2.0) -> float:
    """Reserve a globally spaced provider slot; return delay before sending."""
    if not database_url():
        return await _reserve_local_qps_slot(max_queue_seconds)

    async with session_scope() as session:
        slot = (
            await session.execute(
                text("""
                    SELECT next_allowed_at, now() AS database_now
                    FROM paper_translation_rate_limit
                    WHERE id = 1
                    FOR UPDATE
                """)
            )
        ).mappings().one()
        delay = max(0.0, (slot['next_allowed_at'] - slot['database_now']).total_seconds())
        if delay > max_queue_seconds:
            raise BusinessError(20004, '翻译服务繁忙，请稍后重试', 429)
        await session.execute(
            text("""
                UPDATE paper_translation_rate_limit
                SET next_allowed_at = greatest(next_allowed_at, now()) + interval '100 milliseconds'
                WHERE id = 1
            """)
        )
    return delay


async def _reserve_local_qps_slot(max_queue_seconds: float) -> float:
    global _local_next_slot
    async with _local_rate_lock:
        now = time.monotonic()
        delay = max(0.0, _local_next_slot - now)
        if delay > max_queue_seconds:
            raise BusinessError(20004, '翻译服务繁忙，请稍后重试', 429)
        _local_next_slot = max(_local_next_slot, now) + 0.1
        return delay
