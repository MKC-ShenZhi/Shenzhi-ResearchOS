"""HTTP transport boundary for the external Knowledge Base API."""

from __future__ import annotations

import os
import logging
import re
from urllib.parse import quote
from time import perf_counter
from collections.abc import Callable
from typing import Any, Mapping, cast

import httpx

from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.core.logging import log_event
from app.integrations.knowledge.schemas import (
    UpstreamGraphResponse,
    UpstreamFundingSearchResponse,
    UpstreamPaperResponse,
    UpstreamPaperSummaryResponse,
    UpstreamResearchAssetsSummaryResponse,
    UpstreamScholarResponse,
    UpstreamScholarSearchResponse,
    UpstreamSearchResponse,
    UpstreamVenuesResponse,
    UpstreamPaperBrowseResponse,
)


DEFAULT_TIMEOUT_SECONDS = 30.0
KNOWLEDGE_IMAGE_PATH = re.compile(
    r'/images/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:jpe?g|png|webp)',
    re.IGNORECASE,
)
SCHOLAR_AVATAR_TYPES = {'image/jpeg', 'image/png', 'image/webp'}
SCHOLAR_AVATAR_MAX_BYTES = 4 * 1024 * 1024
logger = logging.getLogger(__name__)


def _configured_timeout() -> float:
    raw = os.getenv('KNOWLEDGE_BASE_TIMEOUT_SEC', str(DEFAULT_TIMEOUT_SECONDS)).strip()
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_TIMEOUT_SECONDS


class KnowledgeBaseClient:
    """Async transport client for the supported upstream Knowledge endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        configured = base_url if base_url is not None else os.getenv('KNOWLEDGE_BASE_API_URL', '')
        self.base_url = configured.strip().rstrip('/')
        self.timeout = timeout if timeout is not None and timeout > 0 else _configured_timeout()
        self.transport = transport

    async def funding_entity(self, target_id: str):
        return await self._request_json(
            'GET', f'/api/v1/navigation/entities/funding/{quote(target_id, safe="")}',
        )

    async def navigation_tree(self, parent_id: int | None):
        return await self._request_json(
            'GET', '/api/v1/navigation/tree',
            params={'parentId': parent_id} if parent_id is not None else {},
            validate=lambda body: isinstance(body.get('items'), list),
        )

    async def search(self, payload: Mapping[str, Any]) -> UpstreamSearchResponse:
        """POST an already-adapted upstream search payload."""
        body = await self._request_json(
            'POST',
            '/api/retrieval/search',
            json=dict(payload),
            validate=lambda value: isinstance(value.get('results'), list),
        )
        return cast(UpstreamSearchResponse, body)

    async def conferences(self) -> UpstreamVenuesResponse:
        body = await self._request_json('GET', '/api/papers/venues', array_response=True)
        return cast(UpstreamVenuesResponse, body)

    async def browse_papers(
        self, conference: str, year: int, *, limit: int, offset: int
    ) -> UpstreamPaperBrowseResponse:
        body = await self._request_json(
            'GET', '/api/papers',
            params={'conference': conference, 'year': year, 'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('items'), list),
        )
        return cast(UpstreamPaperBrowseResponse, body)

    async def search_scholars(
        self, query: str, *, limit: int = 20, offset: int = 0
    ) -> UpstreamScholarSearchResponse:
        body = await self._request_json(
            'GET',
            '/api/retrieval/scholars/search',
            params={'q': query, 'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('results'), list),
        )
        return cast(UpstreamScholarSearchResponse, body)

    async def search_scholar_profiles(
        self, query: str, *, limit: int = 20, offset: int = 0
    ) -> dict[str, Any]:
        return await self._request_json(
            'GET', '/api/v1/scholars/search',
            params={'q': query, 'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('items'), list),
        )

    async def browse_scholar_profiles(self, *, limit: int, offset: int) -> dict[str, Any]:
        return await self._request_json(
            'GET', '/api/v1/scholars',
            params={'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('items'), list),
        )

    async def scholar_avatar(self, path: str) -> tuple[bytes, str]:
        if not KNOWLEDGE_IMAGE_PATH.fullmatch(path):
            raise KnowledgeIntegrationError.not_found()
        if not self.base_url:
            raise KnowledgeIntegrationError.not_configured()
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                async with client.stream('GET', f'{self.base_url}{path}') as response:
                    if response.status_code != 200:
                        raise self._status_error(response.status_code)
                    media_type = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()
                    if media_type not in SCHOLAR_AVATAR_TYPES:
                        raise KnowledgeIntegrationError.contract_violation()
                    data = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                        if len(data) + len(chunk) > SCHOLAR_AVATAR_MAX_BYTES:
                            raise KnowledgeIntegrationError.contract_violation()
                        data.extend(chunk)
                    if not data:
                        raise KnowledgeIntegrationError.contract_violation()
                    return bytes(data), media_type
        except httpx.TimeoutException as exc:
            raise KnowledgeIntegrationError.timeout() from exc
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            raise KnowledgeIntegrationError.connection_unavailable() from exc
        except (httpx.InvalidURL, httpx.UnsupportedProtocol) as exc:
            raise KnowledgeIntegrationError.invalid_configuration() from exc
        except httpx.HTTPError as exc:
            raise KnowledgeIntegrationError.request_failed() from exc

    async def scholar_profile(self, scholar_id: str) -> dict[str, Any]:
        return await self._request_json(
            'GET', f'/api/v1/scholars/{quote(scholar_id, safe="")}',
            validate=lambda value: isinstance(value.get('scholar_id'), str),
        )

    async def scholar_papers(
        self, scholar_id: str, *, limit: int = 20, offset: int = 0
    ) -> dict[str, Any]:
        return await self._request_json(
            'GET', f'/api/v1/scholars/{quote(scholar_id, safe="")}/papers',
            params={'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('items'), list),
        )

    async def paper_summary(self) -> UpstreamPaperSummaryResponse:
        body = await self._request_json(
            'GET',
            '/api/knowledge/papers/summary',
            validate=lambda value: 'paper_count' in value,
        )
        return cast(UpstreamPaperSummaryResponse, body)

    async def research_assets_summary(self) -> UpstreamResearchAssetsSummaryResponse:
        body = await self._request_json(
            'GET',
            '/api/knowledge/research-assets/summary',
            validate=lambda value: 'research_asset_count' in value,
        )
        return cast(UpstreamResearchAssetsSummaryResponse, body)

    async def scholar(self, scholar_id: str) -> UpstreamScholarResponse:
        body = await self._request_json(
            'GET',
            f'/api/retrieval/scholars/{quote(scholar_id, safe="")}',
            validate=lambda value: (
                isinstance(value.get('scholar_id'), str)
                and bool(value['scholar_id'].strip())
                and isinstance(value.get('name'), str)
                and bool(value['name'].strip())
            ),
        )
        return cast(UpstreamScholarResponse, body)

    async def curated_tree(self) -> list[dict[str, Any]]:
        body = await self._request_json(
            'GET', '/api/v1/topics/tree',
            params={'taxonomy': 'curated', 'enabled': 'true'},
            validate=lambda value: isinstance(value.get('tree'), list),
        )
        return body['tree']

    async def topic_tree(self) -> list[dict[str, Any]]:
        body = await self._request_json(
            'GET', '/api/v1/topics/tree',
            validate=lambda value: isinstance(value.get('tree'), list),
        )
        return body['tree']

    async def topic(self, topic_id: str) -> dict[str, Any]:
        return await self._request_json('GET', f'/api/v1/topics/{quote(topic_id, safe="")}')

    async def topic_papers(self, topic_id: str, *, limit: int, offset: int) -> dict[str, Any]:
        return await self._request_json(
            'GET', f'/api/v1/topics/{quote(topic_id, safe="")}/papers',
            params={'limit': limit, 'offset': offset},
            validate=lambda value: isinstance(value.get('items'), list),
        )

    async def search_by_subject(
        self, subject: str, *, offset: int = 0, limit: int = 10
    ) -> UpstreamSearchResponse:
        body = await self._request_json(
            'GET',
            '/api/retrieval/search/by-subject',
            params={'subject': subject, 'offset': offset, 'limit': limit},
            validate=lambda value: (
                isinstance(value.get('results'), list)
                and isinstance(value.get('total'), int)
                and value['total'] >= 0
            ),
        )
        return cast(UpstreamSearchResponse, body)

    async def search_by_funding(
        self, funding: str, *, top_k: int = 10
    ) -> UpstreamSearchResponse:
        body = await self._request_json(
            'GET',
            '/api/retrieval/search/by-funding',
            params={'funding': funding, 'top_k': top_k},
            validate=lambda value: isinstance(value.get('results'), list),
        )
        return cast(UpstreamSearchResponse, body)

    async def search_fundings(
        self, query: str | None, *, limit: int = 20, offset: int = 0
    ) -> UpstreamFundingSearchResponse:
        params: dict[str, Any] = {'limit': limit, 'offset': offset}
        if query is not None:
            params['q'] = query
        body = await self._request_json(
            'GET',
            '/api/retrieval/fundings/search',
            params=params,
            validate=lambda value: isinstance(value.get('results'), list),
        )
        return cast(UpstreamFundingSearchResponse, body)

    async def paper(self, paper_id: str) -> UpstreamPaperResponse:
        """GET an upstream paper detail using an opaque paper ID."""
        body = await self._request_json(
            'GET',
            '/api/kg/paper',
            params={'paperId': paper_id, 'author_format': 'objects'},
            validate=lambda value: isinstance(value.get('paper_id'), str) and bool(value['paper_id'].strip()),
        )
        return cast(UpstreamPaperResponse, body)

    async def graph(self, paper_id: str, depth: int = 1) -> UpstreamGraphResponse:
        """GET an upstream paper graph using an opaque paper ID."""
        body = await self._request_json(
            'GET',
            '/api/kg/graph',
            params={'paperId': paper_id, 'depth': depth},
            validate=lambda value: (
                isinstance(value.get('rootId'), str)
                and bool(value['rootId'].strip())
                and isinstance(value.get('nodes'), list)
                and isinstance(value.get('lines'), list)
            ),
        )
        return cast(UpstreamGraphResponse, body)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        validate: Callable[[dict[str, Any]], bool] | None = None,
        array_response: bool = False,
        **kwargs: Any,
    ) -> dict[str, Any]:
        started_at = perf_counter()
        response: httpx.Response | None = None

        try:
            if not self.base_url:
                raise KnowledgeIntegrationError.not_configured()

            try:
                async with httpx.AsyncClient(
                    timeout=self.timeout,
                    transport=self.transport,
                ) as client:
                    response = await client.request(method, f'{self.base_url}{path}', **kwargs)
            except httpx.TimeoutException as exc:
                raise KnowledgeIntegrationError.timeout() from exc
            except (httpx.ConnectError, httpx.NetworkError) as exc:
                raise KnowledgeIntegrationError.connection_unavailable() from exc
            except (httpx.InvalidURL, httpx.UnsupportedProtocol) as exc:
                raise KnowledgeIntegrationError.invalid_configuration() from exc
            except httpx.HTTPError as exc:
                raise KnowledgeIntegrationError.request_failed() from exc

            if response.status_code >= 400:
                raise self._status_error(response.status_code)

            try:
                body = response.json()
            except (TypeError, ValueError) as exc:
                raise KnowledgeIntegrationError.contract_violation() from exc
            if array_response:
                if not isinstance(body, list):
                    raise KnowledgeIntegrationError.contract_violation()
                body = {'items': body}
            if not isinstance(body, dict) or (validate is not None and not validate(body)):
                raise KnowledgeIntegrationError.contract_violation()
        except KnowledgeIntegrationError as error:
            log_event(logger, logging.ERROR, 'knowledge.request.failed', {
                'provider': 'knowledge_base',
                'operation': f'{method} {path}',
                'status_code': error.status_code,
                'duration_ms': round((perf_counter() - started_at) * 1000),
                'error_type': type(error).__name__,
                'error_code': error.code,
            })
            raise

        log_event(logger, logging.INFO, 'knowledge.request.completed', {
            'provider': 'knowledge_base',
            'operation': f'{method} {path}',
            'status_code': response.status_code,
            'duration_ms': round((perf_counter() - started_at) * 1000),
        })
        return body

    @staticmethod
    def _status_error(status_code: int) -> KnowledgeIntegrationError:
        if status_code == 400:
            return KnowledgeIntegrationError.invalid_argument()
        if status_code == 404:
            return KnowledgeIntegrationError.not_found()
        if status_code == 429:
            return KnowledgeIntegrationError.rate_limited()
        if status_code >= 500:
            return KnowledgeIntegrationError(
                'UPSTREAM_UNAVAILABLE', '知识底座暂不可用', True, 503
            )
        return KnowledgeIntegrationError(
            'UPSTREAM_UNAVAILABLE', '知识底座请求失败', True, 502
        )
