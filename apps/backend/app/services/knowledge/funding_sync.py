"""Refresh funding snapshots without extending web request latency."""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.database import database_url, dispose_engine, session_scope
from app.core.time import utc_now
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.models.home_scheduler_state import HomeSchedulerStateRow as Job
from app.models.knowledge_project_snapshot import KnowledgeProjectSnapshotRow as Snapshot
from app.services.knowledge.funding_navigation_directory import FundingNavigationDirectory
from app.services.knowledge.project_directory import ProjectDirectory

logger = logging.getLogger(__name__)
REFRESH_INTERVAL = timedelta(minutes=30)
RETRY_INTERVAL = timedelta(minutes=5)
REFRESH_TIMEOUT_SECONDS = 240
CHECK_INTERVAL_SECONDS = 60


async def _claim(key: str, now: datetime) -> bool:
    attempted_at = insert(Job).values(job=f'funding:{key}', recorded_at=now)
    async with session_scope() as session:
        fetched_at = await session.scalar(select(Snapshot.fetched_at).where(Snapshot.source_key == key))
        if fetched_at is not None and now - fetched_at < REFRESH_INTERVAL:
            return False
        claim = attempted_at.on_conflict_do_update(
            index_elements=[Job.job],
            set_={'recorded_at': now},
            where=Job.recorded_at <= now - RETRY_INTERVAL,
        ).returning(Job.job)
        return await session.scalar(claim) is not None


async def refresh_funding_directories(adapter: NsfcProjectsAdapter | None = None) -> list[str]:
    adapter = adapter or NsfcProjectsAdapter()
    if not adapter.base_url or not database_url():
        return []
    directories = (
        ('projects', ProjectDirectory._source_key(adapter.base_url), ProjectDirectory().refresh),
        ('navigation', FundingNavigationDirectory.key(adapter.base_url), FundingNavigationDirectory().refresh),
    )

    async def refresh(name, key, publish):
        try:
            now = utc_now()
            if not await _claim(key, now):
                return None
            async with asyncio.timeout(REFRESH_TIMEOUT_SECONDS):
                await publish(adapter, now)
            logger.info("Funding snapshot refreshed: %s", name)
            return name
        except Exception:
            logger.exception("Funding snapshot refresh failed: %s", name)
            return None

    results = await asyncio.gather(*(refresh(*job) for job in directories))
    return [name for name in results if name is not None]


async def run_funding_scheduler() -> None:
    while True:
        await refresh_funding_directories()
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)

async def _run_once() -> None:
    if not database_url() or not NsfcProjectsAdapter().base_url:
        raise SystemExit("CHAT_DATABASE_URL and KNOWLEDGE_BASE_API_URL are required")
    try:
        await refresh_funding_directories()
        adapter = NsfcProjectsAdapter()
        await ProjectDirectory().catalog(adapter)
        await FundingNavigationDirectory().tree(adapter)
    finally:
        await dispose_engine()
    print("Funding project and navigation snapshots are ready")


if __name__ == '__main__':
    asyncio.run(_run_once())
