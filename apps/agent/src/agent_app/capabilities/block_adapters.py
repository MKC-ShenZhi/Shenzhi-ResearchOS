"""Pure capability adapters: collect raw evidence now, build only on LLM selection."""
from __future__ import annotations

import json
from functools import partial
from pathlib import Path

from agent_contracts.block_candidates import BlockCandidate
from agent_contracts.messages import AuthorData, FundingData, ImageBlock, KnowledgeEntityBlock, PaperCard

from agent_app.execution.block_candidates import BlockAdapter, block_candidate
from agent_app.execution.references import source_reference
from agent_app.capabilities.image_resources import image_resource_path, image_observation, read_candidate_image
from agent_app.capabilities.reference_adapters import image_reference


def _name(item: dict) -> str | None:
    return next((item[key].strip() for key in ('name_zh', 'name_en')
                 if isinstance(item.get(key), str) and item[key].strip()), None)


def scholar_candidates(content: str) -> tuple[BlockCandidate, ...]:
    payload = json.loads(content)
    if not isinstance(payload, dict):
        return ()
    items = payload.get('items', payload.get('results', [payload]))
    candidates = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        key, title = item.get('scholar_id'), _name(item)
        if isinstance(key, str) and key.strip() and title:
            candidates.append(block_candidate(kind='author', key=key, title=title, data=item))
    return tuple(candidates)


def author_block(item: dict, identifier: str) -> KnowledgeEntityBlock | None:
    title, entity_id = _name(item), item.get('scholar_id')
    if title is None or not isinstance(entity_id, str) or not entity_id.strip():
        return None
    data = {key: item[key] for key in (
        'name_zh', 'name_en', 'avatar_path', 'bio_zh', 'bio_en',
    ) if key in item}
    if 'topics' in item:
        data['topics'] = item['topics'][:3] if isinstance(item['topics'], list) else item['topics']
    if 'affiliations' in item:
        affiliations = item['affiliations']
        data['affiliations'] = [
            {key: entry[key] for key in ('institution', 'position') if key in entry}
            if isinstance(entry, dict) else entry for entry in affiliations
        ] if isinstance(affiliations, list) else affiliations
    if 'metrics' in item:
        metrics = item['metrics']
        data['metrics'] = {key: metrics[key] for key in (
            'source_work_count', 'citation_count', 'h_index', 'i10_index',
        ) if key in metrics} if isinstance(metrics, dict) else metrics
    return KnowledgeEntityBlock(id=identifier, entity_type='author', entity_id=entity_id,
                                title=title, data=AuthorData.model_validate(data))


AUTHOR_BLOCK_ADAPTER = BlockAdapter(kind='author', collect=scholar_candidates, build=author_block)


def funding_candidates(content: str) -> tuple[BlockCandidate, ...]:
    payload = json.loads(content)
    if not isinstance(payload, dict):
        return ()
    items = payload.get('items', payload.get('results', [payload]))
    candidates = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        key, title = item.get('funding_id'), item.get('name')
        if isinstance(key, str) and key.strip() and isinstance(title, str) and title.strip():
            candidates.append(block_candidate(kind='funding', key=key, title=title, data=item))
    return tuple(candidates)


def funding_block(item: dict, identifier: str) -> KnowledgeEntityBlock | None:
    entity_id, title = item.get('funding_id'), item.get('name')
    if not isinstance(entity_id, str) or not entity_id.strip() or not isinstance(title, str) or not title.strip():
        return None
    data = {key: item[key] for key in (
        'funding_type', 'program_category', 'navigation_categories', 'paper_count',
    ) if key in item}
    return KnowledgeEntityBlock(id=identifier, entity_type='funding', entity_id=entity_id,
                                title=title, data=FundingData.model_validate(data))


FUNDING_BLOCK_ADAPTER = BlockAdapter(kind='funding', collect=funding_candidates, build=funding_block)


def paper_candidates(content: str) -> tuple[BlockCandidate, ...]:
    payload = json.loads(content)
    if not isinstance(payload, dict):
        return ()
    items = payload.get('results', [payload])
    candidates = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        # Backend uses id; the existing model-visible/legacy brief uses paper_id.
        key, title = item.get('id', item.get('paper_id')), item.get('title')
        if isinstance(key, str) and key.strip() and isinstance(title, str) and title.strip():
            candidates.append(block_candidate(kind='paper', key=key, title=title, data=item))
    return tuple(candidates)


def paper_block(item: dict, identifier: str) -> KnowledgeEntityBlock | None:
    entity_id, title = item.get('id', item.get('paper_id')), item.get('title')
    if not isinstance(entity_id, str) or not entity_id.strip() or not isinstance(title, str) or not title.strip():
        return None
    data = {key: item[key] for key in ('authors', 'year', 'venue', 'abstract') if key in item}
    # Match the existing brief's blank-author/venue handling, without its author
    # limit or abstract truncation. Keep the original candidate untouched.
    if isinstance(data.get('authors'), list):
        data['authors'] = [author.strip() for author in data['authors'] if isinstance(author, str) and author.strip()]
    if isinstance(data.get('venue'), str):
        data['venue'] = data['venue'].strip() or None
    reference = source_reference(type='paper', entity_id=entity_id, title=title)
    return KnowledgeEntityBlock(id=identifier, entity_type='paper', entity_id=entity_id,
                                title=title, data=PaperCard.model_validate(data), reference_ids=[reference.id])


PAPER_BLOCK_ADAPTER = BlockAdapter(kind='paper', collect=paper_candidates, build=paper_block)


def image_candidates(content: str) -> tuple[BlockCandidate, ...]:
    payload = json.loads(content)
    if not isinstance(payload, dict):
        return ()
    candidates = []
    for item in payload.get('images', []):
        if not isinstance(item, dict):
            continue
        if all(isinstance(item.get(key), str) and item[key].strip()
               for key in ('title', 'image_url', 'resource_path', 'media_type', 'sha256')):
            # Original image identity, not page title (one page may supply many images).
            key = json.dumps([item.get('source_url'), item['sha256']], ensure_ascii=False)
            candidates.append(block_candidate(kind='image', key=key, title=item['title'], data=item))
    return tuple(candidates)


def image_block(root: Path | None, session_id: str | None, item: dict, identifier: str) -> ImageBlock:
    if image_resource_path(item.get('image_url'), session_id) != item.get('resource_path'):
        raise ValueError('image URL does not match cached resource')
    read_candidate_image(root, item)
    reference = image_reference(item)
    return ImageBlock(id=identifier, url=item['image_url'], alt=item['title'], caption=item['title'],
                      reference_ids=[reference.id] if reference else None)


def image_block_adapter(root: Path | None, session_id: str | None = None) -> BlockAdapter:
    return BlockAdapter(kind='image', collect=image_candidates, build=partial(image_block, root, session_id),
                        observe=partial(image_observation, root, session_id=session_id))
