"""Agent adapter for Backend-owned Knowledge APIs; no DB or upstream credentials here."""
from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import httpx
from agent_contracts import (
    KnowledgeFundingSearchResponseWire, KnowledgeGraphQueryWire,
    KnowledgePaperDetailWire, KnowledgePaperGraphWire,
    KnowledgeScholarPapersResponseWire, KnowledgeScholarProfileWire,
    KnowledgeScholarSearchResponseWire, KnowledgeSearchRequestWire,
    KnowledgeSearchResponseWire, KnowledgeTopicPapersResponseWire,
    KnowledgeTopicSearchResponseWire, KnowledgeTopicWire,
)

from agent_app.errors import BusinessError


class BackendKnowledgeClient:
    def __init__(self):
        self.base_url = os.getenv(
            'BACKEND_INTERNAL_URL', 'http://127.0.0.1:8000/api/v2/agent',
        ).rstrip('/')
        self.token = os.getenv('AGENT_SERVICE_TOKEN', '').strip()

    async def _request(self, method: str, path: str, *, params: dict | None = None,
                       payload: dict | None = None) -> dict[str, Any]:
        if not self.token:
            raise BusinessError(20004, 'Agent 到 Backend 的服务凭据未配置', 503)
        try:
            async with httpx.AsyncClient(timeout=30.0,
                                         headers={'Authorization': f'Bearer {self.token}'}) as client:
                response = await client.request(method, f'{self.base_url}{path}',
                                                params=params, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise BusinessError(20004, '知识服务暂不可用', 503) from exc
        if response.is_error:
            raise BusinessError(20004, '知识服务请求失败', response.status_code)
        data = response.json()
        if not isinstance(data, dict):
            raise BusinessError(20004, '知识服务返回格式无效', 502)
        return data

    async def search(self, payload: dict) -> dict[str, Any]:
        request = KnowledgeSearchRequestWire.model_validate(payload)
        response = await self._request(
            'POST', '/internal/knowledge/search',
            payload=request.model_dump(mode='json', by_alias=True),
        )
        return KnowledgeSearchResponseWire.model_validate(response).model_dump(
            mode='json', by_alias=True,
        )

    async def get_paper(self, paper_id: str) -> SimpleNamespace:
        result = await self._request(
            'GET', f'/internal/knowledge/papers/{quote(paper_id, safe="")}',
        )
        result = KnowledgePaperDetailWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )
        return SimpleNamespace(**result)

    async def get_graph(self, paper_id: str, *, depth: int = 1) -> dict[str, Any]:
        safe_id = quote(paper_id, safe='')
        query = KnowledgeGraphQueryWire(depth=depth)
        result = await self._request(
            'GET', f'/internal/knowledge/graph/{safe_id}',
            params=query.model_dump(mode='json'),
        )
        return KnowledgePaperGraphWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def search_scholars(self, query: str, *, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        result = await self._request(
            'GET', '/internal/knowledge/scholars/search',
            params={'q': query, 'limit': limit, 'offset': offset},
        )
        return KnowledgeScholarSearchResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def get_scholar(self, scholar_id: str) -> dict[str, Any]:
        result = await self._request(
            'GET', f'/internal/knowledge/scholars/{quote(scholar_id, safe="")}',
        )
        return KnowledgeScholarProfileWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def get_scholar_papers(self, scholar_id: str, *, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        result = await self._request(
            'GET', '/internal/knowledge/scholar-papers',
            params={'scholarId': scholar_id, 'limit': limit, 'offset': offset},
        )
        return KnowledgeScholarPapersResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def search_topics(self, query: str, *, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        result = await self._request(
            'GET', '/internal/knowledge/topics/search',
            params={'q': query, 'limit': limit, 'offset': offset},
        )
        return KnowledgeTopicSearchResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def get_topic(self, topic_id: str) -> dict[str, Any]:
        result = await self._request(
            'GET', f'/internal/knowledge/topics/{quote(topic_id, safe="")}',
        )
        return KnowledgeTopicWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def get_topic_papers(self, topic_id: str, *, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        safe_id = quote(topic_id, safe='')
        result = await self._request(
            'GET', f'/internal/knowledge/topics/{safe_id}/papers',
            params={'limit': limit, 'offset': offset},
        )
        return KnowledgeTopicPapersResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def search_fundings(self, query: str, *, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        result = await self._request(
            'GET', '/internal/knowledge/fundings/search',
            params={'q': query, 'limit': limit, 'offset': offset},
        )
        return KnowledgeFundingSearchResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )

    async def search_by_funding(self, funding: str, *, top_k: int = 10) -> dict[str, Any]:
        result = await self._request(
            'GET', '/internal/knowledge/funding-papers',
            params={'funding': funding, 'topK': top_k},
        )
        return KnowledgeSearchResponseWire.model_validate(result).model_dump(
            mode='json', by_alias=True,
        )


backend_knowledge = BackendKnowledgeClient()
