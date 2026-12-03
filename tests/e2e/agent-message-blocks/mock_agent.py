"""Deterministic Agent V2 HTTP fixture. Deliberately does not validate AIMessage.

The real Backend must accept/reject the payload; no Runtime or LLM is imported.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

OWNER = 'anon:00000000-0000-4000-8000-000000000088'
TOKEN = 'e2e-message-blocks-service-only'
CASES = ('image', 'no_caption', 'broken', 'unsafe_url', 'missing_reference', 'duplicate_block')
ASSET = Path(__file__).parent / 'assets' / 'transformer-architecture.png'
NOW = '2026-12-03T00:00:00+00:00'


def message_fixture(case='image', origin=None):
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
        if request.url.path.startswith('/internal/v2/'):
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
