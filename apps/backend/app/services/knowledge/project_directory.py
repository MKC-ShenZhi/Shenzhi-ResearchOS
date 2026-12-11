"""Filter the complete project catalogue using fields already supplied by the list API."""

import asyncio
import logging
from datetime import datetime
from hashlib import sha256
from time import monotonic

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import database_url, session_scope
from app.core.time import utc_now
from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.models.knowledge_project_snapshot import KnowledgeProjectSnapshotRow as Snapshot
from app.schemas.nsfc_project import ProjectList, ProjectSummary


logger = logging.getLogger(__name__)


MAX_SNAPSHOT_AGE = 24 * 60 * 60
LOCAL_RECHECK_SECONDS = 15


async def load_snapshot(key: str) -> Snapshot | None:
    if not database_url():
        return None
    try:
        async with asyncio.timeout(3), session_scope() as session:
            return await session.get(Snapshot, key)
    except (SQLAlchemyError, OSError, TimeoutError):
        logger.warning("Fund snapshot could not be read")
        return None


async def publish_snapshot(key: str, payload: dict, fetched_at: datetime) -> None:
    pending = insert(Snapshot).values(source_key=key, payload=payload, fetched_at=fetched_at)
    statement = pending.on_conflict_do_update(
        index_elements=[Snapshot.source_key],
        set_={'payload': pending.excluded.payload, 'fetched_at': pending.excluded.fetched_at},
        where=Snapshot.fetched_at < pending.excluded.fetched_at,
    )
    async with asyncio.timeout(3), session_scope() as session:
        await session.execute(statement)


def snapshot_unavailable() -> KnowledgeIntegrationError:
    return KnowledgeIntegrationError('UPSTREAM_UNAVAILABLE', '基金目录正在同步，请稍后重试', True, 503)


class ProjectDirectory:
    def __init__(self):
        self._directory: ProjectList | None = None
        self._key: str | None = None
        self._fetched_at: datetime | None = None
        self._check_at = 0.0
        self._lock = asyncio.Lock()

    async def catalog(self, adapter: NsfcProjectsAdapter) -> list[ProjectSummary]:
        key = self._source_key(adapter.base_url)
        async with self._lock:
            if key != self._key:
                self._directory = self._fetched_at = None
                self._check_at = 0.0
                self._key = key
            if monotonic() >= self._check_at:
                row = await load_snapshot(key)
                if row is not None and (self._fetched_at is None or row.fetched_at > self._fetched_at):
                    try:
                        data = ProjectList.model_validate(row.payload)
                        if self._is_complete(data.items, data.total):
                            self._directory, self._fetched_at = data, row.fetched_at
                        else:
                            logger.warning("Stored project catalogue failed completeness validation")
                    except ValidationError:
                        logger.warning("Stored project catalogue failed schema validation")
                self._check_at = monotonic() + LOCAL_RECHECK_SECONDS
            if self._fetched_at is not None and self._directory is not None:
                if (utc_now() - self._fetched_at).total_seconds() < MAX_SNAPSHOT_AGE:
                    return self._directory.items
        raise snapshot_unavailable()

    @staticmethod
    def _source_key(base_url: str) -> str:
        return sha256(base_url.encode()).hexdigest()

    @staticmethod
    def _is_complete(items: list[ProjectSummary], total: int) -> bool:
        return len(items) == total == len({item.award_number for item in items})

    @staticmethod
    async def _fetch_page(adapter: NsfcProjectsAdapter, size: int, offset: int) -> ProjectList:
        for delay in (0.5, 1.0):
            try:
                return await adapter.search_projects('', size, offset)
            except KnowledgeIntegrationError as error:
                if not error.retryable:
                    raise
                logger.warning("Project catalogue page retry: offset=%d code=%s", offset, error.code)
                await asyncio.sleep(delay)
        return await adapter.search_projects('', size, offset)

    async def refresh(self, adapter: NsfcProjectsAdapter, fetched_at: datetime) -> None:
        size = 50
        first = await self._fetch_page(adapter, size, 0)
        items = list(first.items)
        for start in range(size, first.total, size * 4):
            pages = await asyncio.gather(*(
                self._fetch_page(adapter, size, offset)
                for offset in range(start, min(first.total, start + size * 4), size)
            ), return_exceptions=True)
            for page in pages:
                if isinstance(page, BaseException):
                    raise page
                if page.total != first.total:
                    raise KnowledgeIntegrationError.contract_violation()
                items.extend(page.items)
        if not self._is_complete(items, first.total):
            raise KnowledgeIntegrationError.contract_violation()
        payload = ProjectList(items=items, total=len(items)).model_dump(mode='json')
        await publish_snapshot(self._source_key(adapter.base_url), payload, fetched_at)


def filter_projects(items, q, keyword, program, year, status, institution, papers, order, limit, offset, program_ids=()):
    allowed_programs = set(program_ids)
    scope = [item for item in items if not allowed_programs or item.program_id in allowed_programs]
    query = q.strip().casefold()
    matches = []
    for item in scope:
        if program and item.program_id != program or year and item.award_year != year:
            continue
        if status and item.status != status or institution and institution not in item.institutions:
            continue
        if keyword and keyword not in item.topics or papers and not item.paper_count:
            continue
        fields = (item.name, item.award_number, *item.topics, *item.institutions, *item.principal_investigators)
        if query and not any(query in field.casefold() for field in fields):
            continue
        matches.append(item)
    matches.sort(key=lambda p: (p.award_year if order == 'asc' else -p.award_year, p.award_number))
    return {
        'items': [p.model_dump(by_alias=True) for p in matches[offset:offset + limit]],
        'total': len(matches),
        'programs': sorted({p.program_id for p in scope if p.program_id}),
        'years': sorted({p.award_year for p in scope}, reverse=True),
        'statuses': sorted({p.status for p in scope if p.status}),
        'institutions': sorted({name for p in scope for name in p.institutions if name}),
    }
