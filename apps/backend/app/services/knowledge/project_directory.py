"""Filter the complete project catalogue using fields already supplied by the list API."""

import asyncio
from time import monotonic

from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.schemas.nsfc_project import ProjectSummary


class ProjectDirectory:
    def __init__(self):
        self._projects: list[ProjectSummary] = []
        self._expires = 0.0
        self._lock = asyncio.Lock()

    async def catalog(self, adapter: NsfcProjectsAdapter):
        async with self._lock:
            if monotonic() < self._expires:
                return self._projects
            size = 50
            first = await adapter.search_projects('', size, 0)
            items = list(first.items)
            for start in range(size, first.total, size * 4):
                pages = await asyncio.gather(*(
                    adapter.search_projects('', size, offset)
                    for offset in range(start, min(first.total, start + size * 4), size)
                ))
                if any(page.total != first.total for page in pages):
                    raise KnowledgeIntegrationError.contract_violation()
                for page in pages:
                    items.extend(page.items)
            if len({item.award_number for item in items}) != first.total or len(items) != first.total:
                raise KnowledgeIntegrationError.contract_violation()
            self._projects = items
            self._expires = monotonic() + 300
            return items


def filter_projects(items, q, keyword, program, year, status, institution, papers, order, limit, offset):
    query = q.strip().casefold()
    matches = []
    for item in items:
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
        'programs': sorted({p.program_id for p in items if p.program_id}),
        'years': sorted({p.award_year for p in items}, reverse=True),
        'statuses': sorted({p.status for p in items if p.status}),
        'institutions': sorted({name for p in items for name in p.institutions if name}),
    }
