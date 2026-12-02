"""Shared HTML-to-text cleanup used by web and paper Agent capabilities."""
from __future__ import annotations

import re
from typing import Any
import lxml.html

_STRIP_TAGS = ('script', 'style', 'noscript', 'nav', 'footer', 'header', 'form', 'svg')
REFERENCE_FIELDS = ('title', 'authors', 'year', 'venue', 'doi')


def html_metadata(raw: bytes) -> dict[str, Any]:
    """Read declared bibliography only; never infer authors/venue from body text."""
    try:
        document = lxml.html.fromstring(raw)
    except (ValueError, lxml.etree.LxmlError):
        return {}
    tags: dict[str, list[str]] = {}
    for element in document.iter('meta'):
        name = (element.get('name') or element.get('property') or '').strip().casefold()
        value = ' '.join((element.get('content') or '').split())
        if name and value:
            tags.setdefault(name, []).append(value)

    def first(*names: str) -> str:
        return next((tags[name][0] for name in names if tags.get(name)), '')

    result: dict[str, Any] = {}
    title = first('citation_title', 'dc.title', 'dcterms.title', 'og:title')
    if not title:
        title = ' '.join(document.xpath('string(//title)').split())
    if title:
        result['title'] = title[:1000]
    for name in ('citation_author', 'dc.creator', 'dc.creator.personal', 'author'):
        if tags.get(name):
            result['authors'] = list(dict.fromkeys(value[:250] for value in tags[name]))[:100]
            break
    date = first('citation_publication_date', 'citation_date', 'citation_year',
                 'dc.date', 'dcterms.issued', 'article:published_time')
    year = re.fullmatch(r'(\d{4})(?:[-/T .].*)?', date)
    if year and int(year[1]) > 0:
        result['year'] = int(year[1])
    venue = first('citation_journal_title', 'citation_conference_title')
    if venue:
        result['venue'] = venue[:300]
    for value in [*tags.get('citation_doi', []), *tags.get('dc.identifier', [])]:
        doi = re.fullmatch(r'(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)',
                           value, re.IGNORECASE)
        if doi and len(doi[1]) <= 300:
            result['doi'] = doi[1]
            break
    if first('citation_title'):
        result['document_type'] = 'paper'
    return result


def html_text(raw: bytes) -> str:
    try:
        document=lxml.html.fromstring(raw)
    except Exception:
        return ''
    for tag in document.iter(*_STRIP_TAGS):
        tag.drop_tree()
    text = document.text_content()
    text = re.sub(r'[ \t\r\f\v]+', ' ', text)
    text = re.sub(r'\n\s*\n\s*\n+', '\n\n', text)
    return text.strip()
