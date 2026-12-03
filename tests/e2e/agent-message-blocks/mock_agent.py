"""Deterministic Agent V2 HTTP fixture. Deliberately does not validate AIMessage.

The real Backend must accept/reject the payload; no Runtime or LLM is imported.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

OWNER = 'anon:00000000-0000-4000-8000-000000000088'
TOKEN = 'e2e-message-blocks-service-only'
CASES = ('image', 'no_caption', 'broken', 'unsafe_url', 'missing_reference', 'duplicate_block',
         'paper', 'paper_empty', 'paper_invalid_data', 'paper_missing_reference', 'paper_invalid_year')
ASSET = Path(__file__).parent / 'assets' / 'transformer-architecture.png'
ENTITY_ASSETS = ASSET.parent / 'KnowledgeEntity'
PAPER_CARD = json.loads((ENTITY_ASSETS / 'paper-card.json').read_text(encoding='utf-8'))
PAPER_DETAIL = json.loads((ENTITY_ASSETS / 'paper-detail.json').read_text(encoding='utf-8'))
NOW = '2026-12-03T00:00:00+00:00'


def paper_fixture(case):
    card = deepcopy(PAPER_CARD)
    references = [dict(id='paper_ref', type='paper', title=card['title'], entity_id=card['entity_id'],
                       url=PAPER_DETAIL.get('pdf_url') or PAPER_DETAIL.get('pdfUrl'),
                       authors=card['data']['authors'], year=card['data']['year'], venue=card['data']['venue']),
                  dict(id='intro_ref', type='webpage', title='背景资料', url='https://example.org/background')]
    blocks = [{'id': 'intro', 'type': 'markdown', 'content': '推荐进一步阅读以下论文。[[cite:intro_ref]]'}, card,
              {'id': 'outro', 'type': 'markdown', 'content': '这篇论文与正文中的引用共享编号。[[cite:paper_ref]]'}]
    if case == 'paper_empty':
        card.pop('reference_ids')
        card['data'] = {}
        blocks, references = [card], []
    elif case == 'paper_invalid_data':
        card['data']['unknown_field'] = 'must be rejected'
    elif case == 'paper_missing_reference':
        card['reference_ids'] = ['missing']
    elif case == 'paper_invalid_year':
        card['data']['year'] = 9999
    return dict(id='message_' + case, role='assistant', status='done', created_at=1796256000.0,
                schema_version=1, metadata={'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
                blocks=blocks, references=references)


def message_fixture(case='image', origin=None):
    if case.startswith('paper'):
        return paper_fixture(case)
    origin = origin or os.environ.get('E2E_AGENT_ORIGIN', 'http://127.0.0.1:18101')
    image = {'id': 'image_transformer', 'type': 'image',
             'url': origin + '/__e2e__/assets/transformer-architecture.png',
             'alt': 'Transformer 编码器与解码器架构图',
             'caption': 'Transformer 原论文 Figure 1：编码器与解码器架构。',
             'reference_ids': ['paper_ref']}
    if case == 'no_caption':
        image.update(caption='', reference_ids=[])
    elif case == 'broken':
        image['url'] = origin + '/__e2e__/assets/missing.png'
    elif case == 'unsafe_url':
        image['url'] = 'javascript:alert(1)'
    elif case == 'missing_reference':
        image['reference_ids'] = ['absent_ref']
    blocks = [{'id': 'intro', 'type': 'markdown', 'content': '下面展示 Transformer 的整体架构。'}, image]
    if case == 'duplicate_block':
        blocks.append(deepcopy(image))
    return {'id': 'message_' + case, 'role': 'assistant', 'status': 'done',
            'created_at': 1796256000.0, 'schema_version': 1,
            'metadata': {'model': 'mock/no-llm', 'fixture': 'agent-message-blocks'},
            'blocks': blocks,
            'references': [{'id': 'paper_ref', 'type': 'paper', 'title': 'Attention Is All You Need',
                            'url': 'https://arxiv.org/abs/1706.03762', 'entity_id': None,
                            'authors': ['Ashish Vaswani', 'Noam Shazeer'], 'year': 2017,
                            'venue': 'NeurIPS', 'doi': '10.48550/arXiv.1706.03762'}]}


def events_fixture(case, origin=None):
    message = message_fixture(case, origin)
    events = [('message_start', {'message': {**message, 'status': 'running', 'blocks': [], 'references': []}})]
    events += [('reference_upsert', {'message_id': message['id'], 'reference': reference})
               for reference in message['references']]
    for block in message['blocks']:
        start = {**block, 'content': ''} if block['type'] == 'markdown' else block
        events.append(('block_start', {'message_id': message['id'], 'block': start}))
        if block['type'] == 'markdown':
            events.append(('block_delta', {'message_id': message['id'], 'block_id': block['id'], 'delta': block['content']}))
        events.append(('block_end', {'message_id': message['id'], 'block_id': block['id']}))
    events.append(('message_end', {'message': message}))
    return [dict(task_id='task_' + case, run_id='run_' + case, seq=index + 1,
                 turn=1, name=name, data=data, occurred_at=NOW)
            for index, (name, data) in enumerate(events)]


def app_factory():
    calls = Counter()
    app = FastAPI(title='Agent message blocks mock (test only)')

    @app.middleware('http')
    async def count_calls(request, call_next):
        if request.url.path.startswith('/internal/v2/') or request.url.path == '/api/kg/paper':
            calls[request.url.path] += 1
        return await call_next(request)

    def authenticate(authorization: str = Header(default='')):
        if authorization != f'Bearer {TOKEN}':
            raise HTTPException(401)

    def case_for(identifier, prefix):
        case = identifier.removeprefix(prefix)
        if case not in CASES:
            raise HTTPException(404)
        return case

    @app.get('/health')
    def health():
        return {'mock': True}

    @app.get('/__e2e__/requests')
    def requests():
        return dict(calls)

    @app.get('/__e2e__/assets/transformer-architecture.png')
    def image():
        return FileResponse(ASSET, media_type='image/png')

    @app.get('/api/kg/paper')
    def paper(paperId: str):
        # Recorded real ID/detail. Exercise production Knowledge routing/adapters
        # without requiring the external knowledge service during ordinary E2E.
        if paperId != PAPER_DETAIL['paper_id']:
            raise HTTPException(404)
        return deepcopy(PAPER_DETAIL)

    @app.get('/internal/v2/config', dependencies=[Depends(authenticate)])
    def config():
        return {'models': [{'value': 'mock/image-blocks', 'label': 'Block Mock', 'provider': 'mock', 'enabled': True}],
                'default_model': 'mock/image-blocks', 'skills': []}

    @app.get('/internal/v2/tasks/{task_id}/runs', dependencies=[Depends(authenticate)])
    def task_runs(task_id: str, owner_id: str):
        if owner_id != OWNER:
            raise HTTPException(403)
        return {'schema_version': 1, 'run_ids': ['run_' + case_for(task_id, 'task_')]}

    @app.get('/internal/v2/tasks/{task_id}', dependencies=[Depends(authenticate)])
    def task(task_id: str, owner_id: str):
        case = case_for(task_id, 'task_')
        return {'schema_version': 1, 'task_id': task_id, 'owner_id': owner_id,
                'status': 'completed', 'current_run_id': 'run_' + case, 'cancel_requested': False}

    @app.get('/internal/v2/runs/{run_id}', dependencies=[Depends(authenticate)])
    def run(run_id: str, owner_id: str):
        if owner_id != OWNER:
            raise HTTPException(403)
        case = case_for(run_id, 'run_')
        result = {'stop_reason': 'stop', 'final_text': 'Mock 回复已完成。', 'final_reasoning': '',
                  'turns': 1, 'duration_ms': 1, 'prompt_tokens': 0, 'completion_tokens': 0,
                  'truncated': False, 'message': message_fixture(case)}
        return {'run_id': run_id, 'task_id': 'task_' + case, 'attempt': 1, 'status': 'completed',
                'created_at': NOW, 'started_at': NOW, 'completed_at': NOW, 'task_status': 'completed',
                'report': {'run_id': run_id, 'task_id': 'task_' + case, 'status': 'completed',
                           'result': result, 'usage': {}, 'error_code': None, 'error_message': None}}

    @app.get('/internal/v2/runs/{run_id}/events', dependencies=[Depends(authenticate)])
    def events(run_id: str, owner_id: str, after_seq: int = 0):
        if owner_id != OWNER:
            raise HTTPException(403)
        return {'events': [item for item in events_fixture(case_for(run_id, 'run_')) if item['seq'] > after_seq]}

    return app
