"""Shared HTML-to-text cleanup used by web and paper Agent capabilities."""
from __future__ import annotations

import re
from typing import Any
import lxml.html

_STRIP_TAGS = ('script', 'style', 'noscript', 'nav', 'footer', 'header', 'form', 'svg')
REFERENCE_FIELDS = ('title', 'authors', 'year', 'venue', 'doi', 'abstract')
MAX_ABSTRACT_CHARS = 6000


def text_abstract(text: str) -> str:
    """Extract a labelled abstract, never synthesize one from arbitrary PDF prose."""
    start = re.search(r'(?im)^\s*(?:abstract\b|摘\s*要)\s*[:：—–.-]?\s*', text)
    if not start:
        return ''
    body = text[start.end():]
    end = re.search(r'(?im)^\s*(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s*)?'
                    r'(?:introduction\b|keywords?\b|index terms\b|CCS concepts\b|引言|绪论|关键词)', body)
    if end:
        body = body[:end.start()]
    return ' '.join(body.split())[:MAX_ABSTRACT_CHARS]


def _body_abstract(document, *, paper: bool) -> str:
    for tag in list(document.iter(*_STRIP_TAGS)):
        tag.drop_tree()
    for element in document.iter():
        marker = ((element.get('id') or '') + ' ' + (element.get('class') or '')
                  + ' ' + (element.get('role') or '')).casefold()
        if any(part in {'abstract', 'article-abstract', 'abstractsection', 'doc-abstract'} for part in marker.split()):
            text = ' '.join(' '.join(element.itertext()).split())
            text = re.sub(r'^\s*(?:abstract|摘\s*要)\s*[:：—–.-]?\s*', '', text, flags=re.IGNORECASE)
            if text:
                return text[:MAX_ABSTRACT_CHARS]
        if element.tag in {'h1', 'h2', 'h3', 'h4'} and re.fullmatch(
                r'\s*(?:abstract|摘\s*要)\s*[:：]?\s*', element.text_content(), re.IGNORECASE):
            parts = []
            for sibling in element.itersiblings():
                if sibling.tag in {'h1', 'h2', 'h3', 'h4'}:
                    break
                text = ' '.join(' '.join(sibling.itertext()).split())
                if re.match(r'^(?:keywords?|index terms|关键词)\b', text, re.IGNORECASE):
                    break
                if text:
                    parts.append(text)
            if parts:
                return ' '.join(parts)[:MAX_ABSTRACT_CHARS]
    # A page's leading article paragraph is an excerpt, not an invented summary.
    if not paper:
        for paragraph in document.xpath('//article//p | //main//p'):
            text = ' '.join(' '.join(paragraph.itertext()).split())
            if len(text) >= 60:
                return text[:MAX_ABSTRACT_CHARS]
    return ''


def html_metadata(raw: bytes) -> dict[str, Any]:
    """Read bibliography and declared/labelled abstracts, without inferring authors/venue."""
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
    abstract = first('citation_abstract', 'dc.description', 'dcterms.description', 'og:description', 'description')
    if abstract:
        # Meta descriptions sometimes contain encoded paragraph markup.
        if re.search(r'</?[A-Za-z][^>]*>', abstract):
            abstract = html_text(abstract.encode('utf-8'))
        abstract = ' '.join(abstract.split())[:MAX_ABSTRACT_CHARS]
    if not abstract:
        abstract = _body_abstract(document, paper=result.get('document_type') == 'paper')
    if abstract:
        result['abstract'] = abstract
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
