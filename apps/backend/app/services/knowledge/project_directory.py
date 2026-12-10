"""Filter the complete project catalogue using fields already supplied by the list API."""

import asyncio
import logging
from time import monotonic

from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.schemas.nsfc_project import ProjectSummary


logger = logging.getLogger(__name__)


class ProjectDirectory:
    ttl = 300
    stale_grace = 900
    retry_delay = 30

    def __init__(self):
        self._projects: list[ProjectSummary] | None = None
        self._expires = 0.0
        self._retry_at = 0.0
        self._refresh: asyncio.Task[list[ProjectSummary]] | None = None

    async def catalog(self, adapter: NsfcProjectsAdapter) -> list[ProjectSummary]:
        now = monotonic()
        if self._projects is not None:
            if now < self._expires:
                return self._projects
            if now < self._expires + self.stale_grace:
                if now >= self._retry_at:
                    self._start_refresh(adapter)
                return self._projects
        return await asyncio.shield(self._start_refresh(adapter))

    def _start_refresh(self, adapter: NsfcProjectsAdapter) -> asyncio.Task[list[ProjectSummary]]:
        if self._refresh is None or (self._refresh.done() and monotonic() >= self._retry_at):
            self._refresh = asyncio.create_task(self._reload(adapter))
            self._refresh.add_done_callback(self._report_failure)
        return self._refresh

    @staticmethod
    def _report_failure(task: asyncio.Task[list[ProjectSummary]]) -> None:
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.warning("Project catalogue refresh failed (%s)", type(error).__name__)

    async def _reload(self, adapter: NsfcProjectsAdapter) -> list[ProjectSummary]:
        try:
            size = 50
            first = await adapter.search_projects('', size, 0)
            items = list(first.items)
            for start in range(size, first.total, size * 4):
                pages = await asyncio.gather(*(
                    adapter.search_projects('', size, offset)
                    for offset in range(start, min(first.total, start + size * 4), size)
                ), return_exceptions=True)
                for page in pages:
                    if isinstance(page, BaseException):
                        raise page
                    if page.total != first.total:
                        raise KnowledgeIntegrationError.contract_violation()
                    items.extend(page.items)
            if len({item.award_number for item in items}) != first.total or len(items) != first.total:
                raise KnowledgeIntegrationError.contract_violation()
        except Exception:
            self._retry_at = monotonic() + self.retry_delay
            raise
        self._projects = items
        self._expires = monotonic() + self.ttl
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
