"""Pure source adapters for known capability payloads; no network or LLM calls."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from agent_app.execution.references import source_reference
from agent_app.execution.tools import ToolOutput


def _paper(item: dict):
    if not item.get('paper_id') or not item.get('title'):
        return None
    return source_reference(type='paper', entity_id=item['paper_id'], title=item['title'],
                            **{key: item[key] for key in ('authors', 'year', 'venue', 'doi') if item.get(key) is not None},
                            url=item.get('pdf_url') or item.get('url'))


def paper_search_references(content: str) -> ToolOutput:
    payload = json.loads(content)
    sources = []
    for item in payload.get('results', []):
        reference = _paper(item)
        if reference:
            item['citation_id'] = reference.id
            sources.append(reference)
    return ToolOutput(content=json.dumps(payload, ensure_ascii=False), references=tuple(sources))


def paper_detail_references(content: str) -> ToolOutput:
    payload = json.loads(content)
    reference = _paper(payload)
    if reference:
        payload['citation_id'] = reference.id
    return ToolOutput(content=json.dumps(payload, ensure_ascii=False), references=(reference,) if reference else ())


def web_search_references(content: str) -> ToolOutput:
    payload = json.loads(content)
    items = payload.get('result', []) if isinstance(payload, dict) else payload
    sources = []
    for item in items:
        if item.get('title') and item.get('url'):
            reference = source_reference(type='webpage', title=item['title'], url=item['url'])
            item['citation_id'] = reference.id
            sources.append(reference)
    return ToolOutput(content=json.dumps(payload, ensure_ascii=False), references=tuple(sources))


def document_references(content: str) -> ToolOutput:
    payload = json.loads(content)
    url = payload.get('url')
    if not url:
        return ToolOutput(content=content)
    paper = (bool(payload.get('pdf')) or bool(payload.get('paper_id'))
             or payload.get('document_type') == 'paper'
             or urlsplit(url).hostname in {'arxiv.org', 'www.arxiv.org', 'export.arxiv.org'})
    reference = source_reference(type='paper' if paper else 'webpage',
        title=payload.get('title') or url, url=url,
        entity_id=payload.get('paper_id'),
        **{key: payload[key] for key in ('authors', 'year', 'venue', 'doi') if payload.get(key) is not None})
    payload['citation_id'] = reference.id
    return ToolOutput(content=json.dumps(payload, ensure_ascii=False), references=(reference,))
