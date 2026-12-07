"""Exa image candidate lookup and strict-SSRF image download."""
from __future__ import annotations

from typing import Any
import os
from urllib.parse import urlsplit

import httpx

EXA_ENDPOINT = 'https://api.exa.ai/search'
TIMEOUT_S = 45.0
IMAGE_HEADERS = {'user-agent': 'ShenZhiResearchOS/1.0 (research image downloader)'}


class ExaImageSearchError(RuntimeError):
    """Raised when image search is unconfigured or fails."""


def _images(body: Any) -> list[dict[str, str]]:
    if not isinstance(body, dict) or not isinstance(body.get('results', []), list):
        raise ValueError('invalid Exa results')
    images: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in body.get('results', []):
        if not isinstance(item, dict):
            continue
        extras = item.get('extras')
        extras = extras if isinstance(extras, dict) else {}
        candidates = []
        for container in (extras, item):
            for name in ('richImageLinks', 'imageLinks'):
                links = container.get(name)
                if isinstance(links, list):
                    candidates.extend(links)
        # Exa also supplies a representative page image independently of extras.
        candidates.append(item.get('image'))
        for entry in candidates:
            url = entry.get('url') if isinstance(entry, dict) else entry
            if not isinstance(url, str):
                continue
            url = url.strip()
            try:
                parsed = urlsplit(url)
            except ValueError:
                continue
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or url in seen:
                continue
            seen.add(url)
            images.append({'title': str(item.get('title') or '').strip(),
                           'imageUrl': url, 'sourceUrl': str(item.get('url') or '')})
    return images


async def search_images(query: str, limit: int, *, transport: httpx.AsyncBaseTransport | None = None) -> list[dict[str, str]]:
    api_key = os.getenv('EXA_API_KEY', '').strip()
    if not api_key:
        raise ExaImageSearchError('图片检索未配置（EXA_API_KEY）')
    candidate_limit = min(max(limit * 4, 12), 20)
    num_results = min(max(limit, 5), 10)
    payload = {'query': query, 'type': 'neural', 'numResults': num_results,
               'contents': {'extras': {'imageLinks': 5, 'richImageLinks': 5}}}
    async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport) as client:
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                response = await client.post(EXA_ENDPOINT, json=payload,
                                             headers={'x-api-key': api_key})
                response.raise_for_status()
                return _images(response.json())[:candidate_limit]
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                if attempt == 0:
                    continue
                raise ExaImageSearchError('图片检索请求失败') from exc
            except (httpx.HTTPError, ValueError) as exc:
                raise ExaImageSearchError('图片检索请求失败') from exc
        raise ExaImageSearchError('图片检索请求失败') from last_exc


def fetch_image(url: str, *, max_bytes: int, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str] | None:
    """Fetch one public image with redirect checks, byte cap and content-type validation."""
    from agent_app.integrations.public_web.security import BlockedUrlError, read_bytes_capped, safe_get
    try:
        with httpx.Client(timeout=TIMEOUT_S,follow_redirects=False,headers=IMAGE_HEADERS,transport=transport) as client:
            response=safe_get(client,url)
            if response.status_code >= 400: return None
            content_type=response.headers.get('content-type','').split(';')[0].strip().lower()
            if content_type not in {'image/png','image/jpeg','image/webp','image/gif'}: return None
            return read_bytes_capped(response,max_bytes),content_type
    except (BlockedUrlError,httpx.HTTPError,ValueError): return None
