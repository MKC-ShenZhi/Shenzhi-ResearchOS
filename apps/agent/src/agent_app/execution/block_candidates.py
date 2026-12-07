"""Generic candidate identity/storage and capability-owned lazy block adaptation."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter

from agent_contracts.block_candidates import BlockCandidate
from agent_contracts.messages import ContentBlock

_block = TypeAdapter(ContentBlock)


def block_candidate(*, kind: str, key: str, title: str, data: dict) -> BlockCandidate:
    digest = hashlib.sha256(json.dumps([kind, key], ensure_ascii=False).encode()).hexdigest()[:32]
    return BlockCandidate(id=f'candidate_{digest}', kind=kind, key=key, title=title, data=deepcopy(data))


@dataclass(frozen=True)
class BlockAdapter:
    kind: str
    collect: Callable[[str], tuple[BlockCandidate, ...]]
    build: Callable[[dict, str], ContentBlock | None]


def _merge(previous: dict, incoming: dict) -> dict:
    merged = deepcopy(previous)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        elif value is not None and value != '' and value != [] and value != {}:
            merged[key] = deepcopy(value)
        elif key not in merged:
            merged[key] = deepcopy(value)
    return merged


class BlockCandidateRegistry:
    def __init__(self, adapters: Iterable[BlockAdapter] = (), candidates: Iterable[BlockCandidate] = ()):
        self.adapters = {adapter.kind: adapter for adapter in adapters}
        self.candidates: dict[str, BlockCandidate] = {}
        for candidate in candidates:
            self.upsert(candidate)

    def upsert(self, candidate: BlockCandidate) -> BlockCandidate:
        candidate = BlockCandidate.model_validate(candidate).model_copy(deep=True)
        previous = self.candidates.get(candidate.id)
        if previous is not None:
            if (previous.kind, previous.key) != (candidate.kind, candidate.key):
                raise ValueError('block candidate ID belongs to another entity')
            candidate = candidate.model_copy(update={'data': _merge(previous.data, candidate.data)})
        self.candidates[candidate.id] = candidate
        return candidate

    def register(self, candidates: Iterable[BlockCandidate]) -> tuple[BlockCandidate, ...]:
        return tuple({candidate.id: self.upsert(candidate) for candidate in candidates}.values())

    @staticmethod
    def block_id(identifier: str) -> str:
        # Stable within a message, so checkpoint recovery can suppress a repeat
        # selection without storing selection flags in user-facing metadata.
        return f'block_{identifier}'

    def build(self, identifier: str) -> ContentBlock | None:
        candidate = self.candidates.get(identifier)
        adapter = self.adapters.get(candidate.kind) if candidate is not None else None
        if candidate is None or adapter is None:
            return None
        result = adapter.build(deepcopy(candidate.data), self.block_id(identifier))
        if result is None:
            return None
        validated = _block.validate_python(result)
        if validated.id != self.block_id(identifier):
            raise ValueError('block adapter must preserve the program-owned block ID')
        return validated

    def bind(self, content: str, candidates: Iterable[BlockCandidate]) -> str:
        records = list(candidates)
        if not records:
            return content
        try:
            payload: Any = json.loads(content)
        except (ValueError, TypeError):
            payload = content
        body = ({key: value for key, value in payload.items() if key != 'block_candidates'}
                if isinstance(payload, dict) else {'result': payload})
        return json.dumps({'block_candidates': [
            {'id': candidate.id, 'kind': candidate.kind, 'title': candidate.title} for candidate in records
        ], **body}, ensure_ascii=False)
