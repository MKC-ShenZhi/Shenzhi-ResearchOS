"""Candidate source identity, deduplication and binding to tool evidence."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from agent_contracts.messages import Reference


def _url_key(url: str) -> str:
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(),
                       parts.path.rstrip('/'), parts.query, ''))


def reference_keys(reference: Reference) -> set[tuple[str, str, str]]:
    keys = set()
    for kind, value in (('entity', reference.entity_id), ('doi', reference.doi), ('url', reference.url)):
        if value:
            normalized = value.strip()
            if kind == 'url':
                normalized = _url_key(normalized)
            elif kind == 'doi':
                normalized = normalized.lower().removeprefix('https://doi.org/').removeprefix('doi:')
            keys.add((reference.type, kind, normalized))
            arxiv = ''
            if kind == 'entity' and normalized.startswith('paper:arxiv:'):
                arxiv = normalized.removeprefix('paper:arxiv:')
            elif kind == 'url':
                parts = urlsplit(normalized)
                if parts.hostname in {'arxiv.org', 'www.arxiv.org', 'export.arxiv.org'}:
                    arxiv = re.sub(r'^/(?:abs|pdf)/', '', parts.path).removesuffix('.pdf')
            arxiv = re.sub(r'v\d+$', '', arxiv)
            if re.fullmatch(r'(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})', arxiv):
                keys.add((reference.type, 'arxiv', arxiv))
    return keys or {(reference.type, 'title', reference.title.strip().casefold())}


def source_reference(**fields: Any) -> Reference:
    """Program-generated stable identity, independent of LLM citation choices."""
    reference = Reference(id='source', **fields)
    priority = {'entity': 0, 'arxiv': 1, 'doi': 2, 'url': 3, 'title': 4}
    key = min(reference_keys(reference), key=lambda key: (priority[key[1]], key))
    identifier = hashlib.sha256(repr(key).encode()).hexdigest()[:24]
    return Reference(**{**reference.model_dump(), 'id': f'ref_{identifier}'})


class ReferenceRegistry:
    """Deduplicate validated records and preserve stable IDs when details arrive."""

    def __init__(self, sources: Iterable[Reference] = ()) -> None:
        self.references = {ref.id: ref for ref in sources}
        self._aliases = {key: ref.id for ref in self.references.values() for key in reference_keys(ref)}
        self._ids = {ref.id: ref.id for ref in self.references.values()}

    def resolve(self, identifier: str) -> Reference | None:
        return self.references.get(self._ids.get(identifier, identifier))

    def upsert(self, source: Reference) -> tuple[Reference, bool]:
        source = Reference.model_validate(source)
        keys = reference_keys(source)
        identifier = next((self._aliases[key] for key in sorted(keys) if key in self._aliases), source.id)
        previous = self.references.get(identifier)
        if previous is not None:
            values = {key: value for key, value in source.model_dump().items()
                      if value is not None and value != []}
            if source.title == source.url and previous.title != previous.url:
                values.pop('title', None)  # A PDF/page URL fallback is not a better title.
            if (not source.abstract or not source.abstract.strip()
                    or (previous.abstract and previous.entity_id and not source.entity_id)):
                values.pop('abstract', None)
            reference = Reference(**{**previous.model_dump(), **values, 'id': identifier})
        else:
            reference = source
        self.references[identifier] = reference
        self._ids[source.id] = identifier
        for key in keys:
            self._aliases[key] = identifier
        return reference, previous != reference

    def bind(self, content: str, sources: Iterable[Reference]) -> str:
        """Expose the canonical IDs beside evidence, without parsing tool names."""
        normalized = []
        aliases = {}
        for source in sources:
            reference = self.resolve(source.id)
            if reference is not None:
                aliases[source.id] = reference.id
                normalized.append(reference)
        if not normalized:
            return content
        try:
            payload = json.loads(content)
        except ValueError:
            payload = content

        def rewrite(value):
            if isinstance(value, dict):
                return {key: aliases.get(item, item) if key == 'citation_id' and isinstance(item, str)
                        else rewrite(item) for key, item in value.items()}
            if isinstance(value, list):
                return [rewrite(item) for item in value]
            return value

        payload = rewrite(payload)
        # Keep the compact registry before potentially long text/PDF excerpts.
        records = list({ref.id: ref for ref in normalized}.values())
        body = ({key: value for key, value in payload.items() if key != 'references'}
                if isinstance(payload, dict) else {'result': payload})
        return json.dumps({'references': [{'id': ref.id, 'title': ref.title} for ref in records],
                           **body}, ensure_ascii=False)
