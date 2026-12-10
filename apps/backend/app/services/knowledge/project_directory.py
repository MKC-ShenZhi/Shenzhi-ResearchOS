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


class ProjectDirectory:
    ttl = 300
    max_snapshot_age = 24 * 60 * 60
    retry_delay = 30

    def __init__(self):
        self._projects: list[ProjectSummary] | None = None
        self._expires = 0.0
        self._retry_at = 0.0
        self._usable_until = 0.0
        self._restore_lock = asyncio.Lock()
        self._restored = False
        self._refresh: asyncio.Task[list[ProjectSummary]] | None = None

    async def catalog(self, adapter: NsfcProjectsAdapter) -> list[ProjectSummary]:
        await self._restore(adapter.base_url)
        now = monotonic()
        if self._projects is not None:
            if now < self._expires:
                return self._projects
            if now < self._usable_until:
                if now >= self._retry_at:
                    self._start_refresh(adapter)
                return self._projects
        return await asyncio.shield(self._start_refresh(adapter))

    async def _restore(self, base_url: str) -> None:
        if self._restored:
            return
        async with self._restore_lock:
            if self._restored:
                return
            if base_url and database_url():
                try:
                    async with asyncio.timeout(3), session_scope() as session:
                        row = await session.get(Snapshot, self._source_key(base_url))
                        if row is not None:
                            age = max(0.0, (utc_now() - row.fetched_at).total_seconds())
                            if age < self.max_snapshot_age:
                                directory = ProjectList.model_validate(row.payload)
                                if self._is_complete(directory.items, directory.total):
                                    self._install(directory.items, age=age)
                                else:
                                    logger.warning("Stored project catalogue failed completeness validation")
                except (SQLAlchemyError, OSError, TimeoutError, ValidationError):
                    logger.warning("Stored project catalogue could not be read")
            self._restored = True

    @staticmethod
    def _source_key(base_url: str) -> str:
        return sha256(base_url.encode()).hexdigest()

    @staticmethod
    def _is_complete(items: list[ProjectSummary], total: int) -> bool:
        return len(items) == total == len({item.award_number for item in items})

    def _install(self, items: list[ProjectSummary], *, age: float = 0.0) -> None:
        now = monotonic()
        self._projects = items
        self._expires = now + self.ttl - age
        self._usable_until = now + self.max_snapshot_age - age

    async def _persist(self, base_url: str, items: list[ProjectSummary], fetched_at: datetime) -> None:
        if not base_url or not database_url():
            return
        payload = ProjectList(items=items, total=len(items)).model_dump(mode='json')
        pending = insert(Snapshot).values(
            source_key=self._source_key(base_url), payload=payload, fetched_at=fetched_at,
        )
        statement = pending.on_conflict_do_update(
            index_elements=[Snapshot.source_key],
            set_={'payload': pending.excluded.payload, 'fetched_at': pending.excluded.fetched_at},
            where=Snapshot.fetched_at < pending.excluded.fetched_at,
        )
        try:
            async with asyncio.timeout(3), session_scope() as session:
                await session.execute(statement)
        except (SQLAlchemyError, OSError, TimeoutError):
            logger.warning("Verified project catalogue could not be stored")

    def _start_refresh(self, adapter: NsfcProjectsAdapter) -> asyncio.Task[list[ProjectSummary]]:
        if self._refresh is None or (self._refresh.done() and monotonic() >= self._retry_at):
            self._refresh = asyncio.create_task(self._reload(adapter))
            self._refresh.add_done_callback(self._report_failure)
        return self._refresh

    @staticmethod
    def _report_failure(task: asyncio.Task[list[ProjectSummary]]) -> None:
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.warning("Project catalogue refresh failed (%s)", type(error).__name__)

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

    async def _reload(self, adapter: NsfcProjectsAdapter) -> list[ProjectSummary]:
        fetched_at = utc_now()
        try:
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
        except Exception:
            self._retry_at = monotonic() + self.retry_delay
            raise
        await self._persist(adapter.base_url, items, fetched_at)
        self._install(items, age=max(0.0, (utc_now() - fetched_at).total_seconds()))
        self._retry_at = 0.0
        return items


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
