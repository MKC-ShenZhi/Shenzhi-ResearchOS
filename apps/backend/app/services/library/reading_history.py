"""Persistence and Knowledge enrichment for paper reading history."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.database import session_scope
from app.core.time import utc_now
from app.models.collections import CollectionFolderRow, CollectionItemRow
from app.models.reading_history import ReadingHistoryRow
from app.schemas.history import ReadingHistoryItem, ReadingHistoryResponse
from app.services.knowledge.service import KnowledgeService
from app.services.library.collections import CollectionService
from app.services.recommendation.behavior import BehaviorEventService

MAX_HISTORY_SCAN = 100

class ReadingHistoryService:
    def __init__(self, knowledge: KnowledgeService | None = None):
        self.knowledge = knowledge or KnowledgeService()

    async def record(self, user_id: str, paper_id: str) -> str | None:
        now = utc_now()
        async with session_scope() as session:
            reading_status = await CollectionService().advance_reading(session, user_id, 'platform', paper_id)
            # Serialize the debounce check for concurrent detail requests so
            # one navigation cannot append several identical view events.
            await session.execute(select(func.pg_advisory_xact_lock(
                func.hashtext(f'reading-history:{user_id}'), func.hashtext(paper_id),
            )))
            previous_view = await session.scalar(select(ReadingHistoryRow.last_viewed_at).where(
                ReadingHistoryRow.user_id == user_id,
                ReadingHistoryRow.paper_id == paper_id,
            ))
            statement = insert(ReadingHistoryRow).values(
                user_id=user_id, paper_id=paper_id, last_viewed_at=now,
            )
            await session.execute(statement.on_conflict_do_update(
                index_elements=['user_id', 'paper_id'],
                set_={'last_viewed_at': now},
            ))
            if previous_view is None or (now - previous_view).total_seconds() >= 600:
                await BehaviorEventService().record_explicit(
                    session, user_id=user_id, event_type='paper_detail_view',
                    entity_type='paper', entity_id=paper_id, source='paper_detail',
                )
            return reading_status

    async def mark_read(self, user_id: str, paper_id: str) -> None:
        # Compatibility endpoint: completion is now an explicit collection
        # state change and never manufactures a history row or a collection.
        await CollectionService().set_reading_status(user_id, 'platform', paper_id, 'read')

    async def paper_status_ids(self, user_id: str, paper_ids: list[str]) -> tuple[list[str], list[str]]:
        async with session_scope() as session:
            rows = (await session.execute(
                select(CollectionItemRow.source_id, CollectionFolderRow.system_key).join(
                    CollectionFolderRow, CollectionFolderRow.id == CollectionItemRow.folder_id,
                ).where(
                    CollectionFolderRow.user_id == user_id,
                    CollectionItemRow.source_type == 'platform',
                    CollectionItemRow.source_id.in_(paper_ids),
                    CollectionFolderRow.system_key.in_(['read', 'reading']),
                )
            )).all()
            found = dict(rows)
        return (
            [paper_id for paper_id in paper_ids if found.get(paper_id) == 'read'],
            [paper_id for paper_id in paper_ids if found.get(paper_id) == 'reading'],
        )

    async def list(self, user_id: str, page: int, page_size: int, query: str) -> ReadingHistoryResponse:
        async with session_scope() as session:
            rows = list(await session.scalars(
                select(ReadingHistoryRow)
                .where(ReadingHistoryRow.user_id == user_id)
                .order_by(ReadingHistoryRow.last_viewed_at.desc(), ReadingHistoryRow.id.desc())
                .limit(MAX_HISTORY_SCAN)
            ))

        normalized_query = query.strip().casefold()
        candidate_rows = rows
        if not normalized_query:
            start = (page - 1) * page_size
            candidate_rows = rows[start:start + page_size]

        papers = await self.knowledge.batch_get_papers([row.paper_id for row in candidate_rows])
        papers_by_id = {paper.id: paper for paper in papers}
        enriched: list[ReadingHistoryItem] = []
        for row in candidate_rows:
            paper = papers_by_id.get(row.paper_id)
            if paper is None:
                continue
            haystack = ' '.join([
                paper.title,
                *paper.authors,
                paper.venue or '',
            ]).casefold()
            if normalized_query and normalized_query not in haystack:
                continue
            enriched.append(ReadingHistoryItem.model_validate({
                **paper.model_dump(),
                'paper_id': row.paper_id,
                'last_viewed_at': row.last_viewed_at,
            }))

        total = len(enriched)
        if normalized_query:
            start = (page - 1) * page_size
            enriched = enriched[start:start + page_size]
        else:
            # Without a search, only the requested page is enriched. The total
            # therefore represents the bounded history window, not just that page.
            total = len(rows)
        return ReadingHistoryResponse(
            items=enriched,
            total=total,
            page=page,
            page_size=page_size,
        )
