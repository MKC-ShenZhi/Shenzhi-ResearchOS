"""Shared funding navigation tree, refreshed outside page requests."""

import asyncio
import logging
from datetime import datetime
from hashlib import sha256
from time import monotonic

from pydantic import TypeAdapter, ValidationError

from app.core.time import utc_now
from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.schemas.nsfc_project import FundingNavigation
from app.services.knowledge.project_directory import (
    LOCAL_RECHECK_SECONDS, MAX_SNAPSHOT_AGE, load_snapshot, publish_snapshot, snapshot_unavailable,
)


logger = logging.getLogger(__name__)
_levels = TypeAdapter(dict[int, FundingNavigation])


class FundingNavigationDirectory:
    def __init__(self):
        self._key: str | None = None
        self._tree: dict[int, FundingNavigation] = {}
        self._fetched_at: datetime | None = None
        self._check_at = 0.0
        self._lock = asyncio.Lock()

    @staticmethod
    def key(base_url: str) -> str:
        return sha256(f'funding-navigation:{base_url}'.encode()).hexdigest()

    async def tree(self, adapter: NsfcProjectsAdapter) -> dict[int, FundingNavigation]:
        key = self.key(adapter.base_url)
        async with self._lock:
            if key != self._key:
                self._key = key
                self._tree = {}
                self._fetched_at = None
                self._check_at = 0.0
            if monotonic() >= self._check_at:
                row = await load_snapshot(key)
                if row is not None and (self._fetched_at is None or row.fetched_at > self._fetched_at):
                    try:
                        tree = _levels.validate_python(row.payload)
                        if 0 in tree:
                            self._tree, self._fetched_at = tree, row.fetched_at
                    except ValidationError:
                        logger.warning("Stored funding navigation failed schema validation")
                self._check_at = monotonic() + LOCAL_RECHECK_SECONDS
            if self._fetched_at and (utc_now() - self._fetched_at).total_seconds() < MAX_SNAPSHOT_AGE:
                return self._tree
        raise snapshot_unavailable()

    async def refresh(self, adapter: NsfcProjectsAdapter, now: datetime) -> None:
        async def read(parent: int | None) -> FundingNavigation:
            for delay in (0.5, 1.0):
                try:
                    return FundingNavigation.model_validate(await adapter.navigation_tree(parent))
                except KnowledgeIntegrationError as error:
                    if not error.retryable:
                        raise
                    await asyncio.sleep(delay)
            return FundingNavigation.model_validate(await adapter.navigation_tree(parent))

        root = await read(None)
        fund = next((item for item in root.items if item.label == '基金' and item.has_children), None)
        if fund is None:
            raise KnowledgeIntegrationError.contract_violation()

        levels = {0: root}
        pending, seen = [fund.id], {fund.id}
        while pending:
            batch, pending = pending[:4], pending[4:]
            responses = await asyncio.gather(*(read(parent) for parent in batch), return_exceptions=True)
            for parent, level in zip(batch, responses, strict=True):
                if isinstance(level, BaseException):
                    raise level
                if parent == fund.id and not level.items:
                    raise KnowledgeIntegrationError.contract_violation()
                levels[parent] = level
                for node in level.items:
                    if node.id in seen or len(seen) >= 2048:
                        raise KnowledgeIntegrationError.contract_violation()
                    seen.add(node.id)
                    if node.has_children:
                        pending.append(node.id)

        await publish_snapshot(self.key(adapter.base_url), _levels.dump_python(levels, mode='json'), now)
