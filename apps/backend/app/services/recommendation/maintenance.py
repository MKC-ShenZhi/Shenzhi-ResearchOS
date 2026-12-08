"""Explicit retention command for behavior facts and recommendation snapshots."""

import asyncio
import logging
import sys
from datetime import datetime, timedelta

from sqlalchemy import delete, text

from app.core.database import dispose_engine, session_scope
from app.core.time import utc_now
from app.models.recommendation import BehaviorEventRow, RecommendationSnapshotRow

EVENT_RETENTION_DAYS = 90
logger = logging.getLogger(__name__)


async def purge_expired(now: datetime | None = None) -> tuple[int, int]:
    current = now or utc_now()
    cutoff = current - timedelta(days=EVENT_RETENTION_DAYS)
    async with session_scope() as session:
        events = await session.execute(delete(BehaviorEventRow).where(
            BehaviorEventRow.received_at < cutoff,
        ))
        snapshots = await session.execute(delete(RecommendationSnapshotRow).where(
            RecommendationSnapshotRow.expires_at < current,
        ))
        # Translation usage contains identifiers and billing metadata only; retain
        # it for the quota window, then purge globally even for inactive accounts.
        await session.execute(text("""
            DELETE FROM paper_translation_usage
            WHERE created_at < :translation_cutoff
        """), {'translation_cutoff': current - timedelta(days=1)})
        # Provider-level records contain no user identifier and keep a calendar
        # year of billing evidence; short-window rate reservations expire fast.
        await session.execute(text("""
            DELETE FROM paper_translation_provider_usage
            WHERE billing_month < date_trunc('month', :provider_cutoff AT TIME ZONE 'UTC')::date
        """), {'provider_cutoff': current - timedelta(days=396)})
        await session.execute(text("""
            DELETE FROM paper_translation_provider_rate_usage
            WHERE created_at < :rate_cutoff
        """), {'rate_cutoff': current - timedelta(minutes=2)})
        return int(events.rowcount or 0), int(snapshots.rowcount or 0)


async def main() -> int:
    try:
        events, snapshots = await purge_expired()
        print(f'deleted_events={events} deleted_recommendation_snapshots={snapshots}')
        return 0
    except Exception:
        logger.exception('Recommendation retention cleanup failed')
        return 1
    finally:
        await dispose_engine()


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
