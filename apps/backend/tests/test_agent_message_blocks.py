"""Whole-payload fidelity across Gateway, product SSE, repositories and history."""
from __future__ import annotations

import asyncio
from copy import deepcopy
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from app.api import agent as api
from app.core.errors import BusinessError
from app.main import app
from app.services.agent_gateway.gateway import AgentGateway
from app.services.agent_sessions import live as live_runs, service
from app.services.agent_sessions.messages import copy_message
from app.services.agent_sessions.repository import MemoryAgentSessionRepository
from tests.test_agent_sessions import FakeAgentGateway, parse_sse
from tests.test_agent_sse_retries import RetryGateway
from tests.test_agent_sse_tail import decode


def make_message(*, identifier='msg_fixture', status='done'):
    # Explicit nulls and omitted optional fields must remain distinguishable.
    return {
        'id': identifier, 'role': 'assistant', 'status': status,
        'created_at': 1795651200.125, 'schema_version': 1,
        'metadata': {'model': 'fixture/model', 'duration_ms': 9,
                     'nested': {'values': [None, False, 0, '中文 🧪']}},
        'blocks': [
            {'id': 'b2', 'type': 'markdown',
             'content': '# 结论\n\n重复引用 [[cite:r2]] [[cite:r2]]\n\n| a | b |\n|---|---|\n|1|2|\n'},
            {'id': 'b1', 'type': 'markdown',
             'content': '```python\nx = "<tag>"\n```\n\n$x^2$ [[cite:r1]]\r\n尾部空格  \n'},
        ],
        'references': [
            {'id': 'r2', 'type': 'paper', 'title': '测试论文', 'url': None, 'entity_id': 'paper:1',
             'authors': ['乙', '甲'], 'year': 2026, 'venue': 'Fixture', 'doi': '10.0/fixture', 'abstract': '论文摘要，保持原始字段。'},
            {'id': 'r1', 'type': 'webpage', 'title': '测试网页', 'url': 'https://example.test/?q=a%20b#part', 'abstract': '网页摘要。'},
        ],
    }


def message_events(message):
    start = {**deepcopy(message), 'status': 'running', 'blocks': [], 'references': []}
    events = [{'name': 'message_start', 'data': {'message': start}}]
    for reference in message['references']:
        events.append({'name': 'reference_upsert', 'data': {
            'message_id': message['id'], 'reference': deepcopy(reference),
        }})
    for block in message['blocks']:
        events.append({'name': 'block_start', 'data': {
            'message_id': message['id'], 'block': {**block, 'content': ''} if block['type'] == 'markdown' else deepcopy(block),
        }})
        content = block.get('content', '')
        for chunk in (content[:17], content[17:31], content[31:]) if block['type'] == 'markdown' else ():
            events.append({'name': 'block_delta', 'data': {
                'message_id': message['id'], 'block_id': block['id'], 'delta': chunk,
            }})
        events.append({'name': 'block_end', 'data': {'message_id': message['id'], 'block_id': block['id']}})
    events.append({'name': 'message_end', 'data': {'message': deepcopy(message)}})
    return events


class MessageGateway(FakeAgentGateway):
    def __init__(self, message, *, include_report_message=True, gate=None):
        super().__init__()
        self.message = message
        self.include_report_message = include_report_message
        statuses = {'done': 'completed', 'failed': 'failed', 'stopped': 'cancelled',
                    'timeout': 'timed_out', 'awaiting_input': 'awaiting_input'}
        self.enqueue(final_text='旧文本字段', status=statuses[message['status']],
                     events=message_events(message), gate=gate)

    async def run(self, run_id, owner):
        response = await super().run(run_id, owner)
        if response.get('report') and self.include_report_message:
            response['report']['result']['message'] = deepcopy(self.message)
        return response


class MessageRetryGateway(RetryGateway):
    def __init__(self, *, legacy_final=False):
        super().__init__(2)
        self.messages = {'r1': make_message(identifier='msg_failed', status='failed'),
                         'r2': None if legacy_final else make_message(identifier='msg_final')}

    async def run(self, run_id, owner):
        response = await super().run(run_id, owner)
        if self.messages[run_id] is not None:
            response['report']['result']['message'] = deepcopy(self.messages[run_id])
        return response

    async def events(self, run_id, owner, after_seq):
        events = message_events(self.messages[run_id]) if self.messages[run_id] else []
        return [{'seq': index + 1, **event} for index, event in enumerate(events) if index + 1 > after_seq]


class StructuredMessageTransportTests(unittest.IsolatedAsyncioTestCase):
    OWNER = 'anon:00000000-0000-4000-8000-000000000044'

    def setUp(self):
        self.enterContext(patch.dict('os.environ', {
            'BACKEND_BFF_SECRET': '', 'BACKEND_ALLOW_INSECURE_LOCAL_BFF': 'true', 'CHAT_DATABASE_URL': '',
        }))
        self.repo = MemoryAgentSessionRepository()
        self.enterContext(patch.object(service, 'agent_session_repository', self.repo))
        self.enterContext(patch.object(api, 'agent_session_repository', self.repo))
        self.enterContext(patch.object(live_runs, '_live', {}))

    def gateway(self, message, **options):
        gateway = MessageGateway(message, **options)
        self.enterContext(patch('app.services.agent_gateway.gateway.AgentGateway', return_value=gateway))
        self.enterContext(patch.object(api, 'submission_gateway', return_value=gateway))
        return gateway

    async def request(self, method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            return await client.request(method, path, headers={'x-shenzhi-anonymous-id': self.OWNER[5:], 'Idempotency-Key': 'message-fixture'}, **kwargs)

    async def start(self, gateway):
        session = await self.repo.create(self.OWNER, 'message', {})
        live = await service.start_session_run(
            owner=self.OWNER, session_id=session.id, prompt='message', model=None, mode='fast',
            attachments=[], workspace_id=None, skills=[], gateway=gateway,
        )
        return session.id, live

    async def drain(self, response):
        async def collect():
            return [event async for chunk in response.body_iterator if (event := decode(chunk)) is not None]
        return await asyncio.wait_for(collect(), timeout=5)

    async def test_sse_final_result_storage_history_and_every_reconnect_cursor_are_identical(self):
        original = make_message()
        gateway = self.gateway(original)
        session_id, live = await self.start(gateway)
        events = await self.drain(api.session_run_stream(live))
        self.assertEqual([{'name': name, 'data': data} for _, name, data in events[1:-1]], message_events(original))
        self.assertEqual(events[-1][2]['message'], original)
        self.assertEqual(events[-1][2]['final_text'], '旧文本字段')
        detail = await self.request('GET', f'/api/v2/agent/sessions/{session_id}')
        self.assertEqual(detail.json()['data']['turns'][0]['message'], original)
        # Rebuild from durable Agent events at every product offset, including result.
        for after in range(len(events) + 1):
            live_runs._live.clear()
            response = await api.attach_agent_session_run(session_id, after=after, owner=self.OWNER)
            self.assertEqual(await self.drain(response), events[after:])
        self.assertEqual(original, make_message())

    async def test_http_run_endpoint_preserves_message(self):
        original = make_message()
        self.gateway(original)
        session = await self.repo.create(self.OWNER, 'HTTP run', {})
        response = await self.request('POST', f'/api/v2/agent/sessions/{session.id}/run', json={'prompt': 'q'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(parse_sse(response.text)[-1][1]['message'], original)

    async def test_author_card_sse_and_history_preserve_exact_payload(self):
        original = make_message()
        card = {'id': 'author', 'type': 'knowledge_entity', 'entity_type': 'author',
                'entity_id': 'scholar:opaque/%2F?x=1', 'title': '林知远',
                'data': {'name_zh': '林知远', 'name_en': None, 'avatar_path': '/portraits/a.png',
                         'affiliations': [{'institution': '第一机构', 'position': None}, {'institution': '第二机构'}],
                         'topics': ['机器学习'], 'bio_en': None,
                         'metrics': {'source_work_count': 0, 'citation_count': None, 'h_index': 12}}}
        original['blocks'].insert(1, card)
        gateway = self.gateway(original)
        session_id, live = await self.start(gateway)
        events = await self.drain(api.session_run_stream(live))
        self.assertEqual(events[-1][2]['message'], original)
        starts = [data['block'] for _, name, data in events if name == 'block_start']
        self.assertIn(card, starts)
        detail = await self.request('GET', f'/api/v2/agent/sessions/{session_id}')
        self.assertEqual(detail.json()['data']['turns'][0]['message'], original)

    async def test_funding_card_sse_and_history_preserve_exact_payload(self):
        base = {'id': 'funding', 'type': 'knowledge_entity', 'entity_type': 'funding',
                'entity_id': 'funding:opaque/%2F?x=1', 'title': '地区科学基金项目'}
        variants = [base, {**base, 'data': None}, {**base, 'data': {}},
                    {**base, 'data': {'funding_type': '原始类型', 'program_category': '研究项目系列',
                                     'navigation_categories': ['研究项目系列', '环境条件项目系列'], 'paper_count': 128}},
                    {**base, 'data': {'paper_count': 0}}, {**base, 'data': {'paper_count': None}},
                    {**base, 'data': {'funding_type': '基金项目'}}]
        for card in variants:
            with self.subTest(card=card):
                original = {**make_message(), 'blocks': [card], 'references': []}
                session_id, live = await self.start(self.gateway(original))
                events = await self.drain(api.session_run_stream(live))
                self.assertEqual(events[-1][2]['message'], original)
                starts = [data['block'] for _, name, data in events if name == 'block_start']
                self.assertEqual(starts, [card])
                self.assertFalse(any(name == 'block_delta' for _, name, _ in events))
                detail = await self.request('GET', f'/api/v2/agent/sessions/{session_id}')
                self.assertEqual(detail.json()['data']['turns'][0]['message'], original)

    async def test_stateless_stream_and_terminal_statuses_preserve_the_snapshot(self):
        for status in ('done', 'failed', 'stopped', 'timeout', 'awaiting_input'):
            with self.subTest(status=status):
                original = make_message(status=status)
                gateway = self.gateway(original)
                task = await gateway.submit({'prompt': 'q'})
                events = [decode(chunk) async for chunk in api._agent_task_stream(self.OWNER, task, [], gateway=gateway)]
                self.assertEqual(events[-1][2]['message'], original)
                # A different task tests the same path into completed Turn storage.
                gateway = self.gateway(original)
                session_id, live = await self.start(gateway)
                await live.task
                turn = (await self.repo.get(session_id, self.OWNER)).turns[-1]
                self.assertEqual(turn.public()['message'], original)

    async def test_active_projection_recovery_preserves_message(self):
        original = make_message()
        gate = asyncio.Event()
        gateway = self.gateway(original, gate=gate)
        session_id, live = await self.start(gateway)
        await asyncio.sleep(0)
        live.task.cancel()
        await asyncio.gather(live.task, return_exceptions=True)
        live_runs._live.clear()
        gate.set()
        recovered = await service.resume_session_run(session_id, self.OWNER)
        events = await self.drain(api.session_run_stream(recovered))
        self.assertEqual(events[-1][2]['message'], original)
        self.assertEqual((await self.repo.get(session_id, self.OWNER)).turns[-1].message, original)

    async def test_report_without_snapshot_uses_message_end_without_rebuilding(self):
        original = make_message()
        _, live = await self.start(self.gateway(original, include_report_message=False))
        events = await self.drain(api.session_run_stream(live))
        self.assertEqual(events[-1][2]['message'], original)

    async def test_conflicting_or_invalid_message_is_not_silently_persisted(self):
        for invalid in ('conflict', 'reference', 'status', 'missing_snapshot'):
            with self.subTest(invalid=invalid):
                original = make_message()
                gateway = self.gateway(original)
                if invalid == 'conflict':
                    gateway.plans[0]['events'][-1]['data']['message']['metadata']['duration_ms'] = 999
                elif invalid == 'reference':
                    gateway.message = {**original, 'references': []}
                elif invalid == 'status':
                    gateway.message = {**original, 'status': 'failed'}
                else:
                    gateway.include_report_message = False
                    gateway.plans[0]['events'].pop()
                session_id, live = await self.start(gateway)
                events = await self.drain(api.session_run_stream(live))
                self.assertEqual(events[-1][1], 'result')
                self.assertIsNone(events[-1][2]['message'])
                turn = (await self.repo.get(session_id, self.OWNER)).turns[-1]
                self.assertEqual(turn.status, 'done')
                self.assertIsNone(turn.message)
                self.assertEqual(turn.assistant_content, '旧文本字段')

    async def test_worker_delivery_failure_and_mismatched_terminal_never_leave_running(self):
        for mode in ('start_only', 'done_event_failed_report', 'events_unavailable', 'invalid_event'):
            with self.subTest(mode=mode):
                gateway = self.gateway(make_message(), include_report_message=False)
                plan = gateway.plans[0]
                plan['status'] = 'failed'
                if mode == 'start_only':
                    plan['events'] = plan['events'][:1]
                elif mode == 'events_unavailable':
                    plan['event_error'] = RuntimeError('Worker delivery failed')
                elif mode == 'invalid_event':
                    plan['events'].insert(1, {'name': 'block_delta', 'data': {}})
                session_id, live = await self.start(gateway)
                events = await self.drain(api.session_run_stream(live))
                self.assertEqual(events[-1][1], 'result')
                self.assertEqual(events[-1][2]['status'], 'failed')
                self.assertIsNone(events[-1][2]['message'])
                turn = (await self.repo.get(session_id, self.OWNER)).turns[-1]
                self.assertEqual(turn.status, 'failed')
                self.assertIsNone(turn.message)
                self.assertEqual(turn.assistant_content, '旧文本字段')
                self.assertTrue(turn.transcript)
                live_runs._live.clear()
                recovered = await service.resume_session_run(session_id, self.OWNER)
                replay = await self.drain(api.session_run_stream(recovered))
                self.assertEqual(replay[-1][2]['status'], 'failed')
                self.assertIsNone(replay[-1][2]['message'])

    async def test_retry_keeps_attempt_messages_and_does_not_reuse_old_snapshot(self):
        for legacy_final in (False, True):
            gateway = MessageRetryGateway(legacy_final=legacy_final)
            self.enterContext(patch('app.services.agent_gateway.gateway.AgentGateway', return_value=gateway))
            session_id, live = await self.start(gateway)
            events = await self.drain(api.session_run_stream(live))
            self.assertEqual(events[-1][2]['message'], gateway.messages['r2'])
            self.assertEqual((await self.repo.get(session_id, self.OWNER)).turns[-1].message, gateway.messages['r2'])
            live_runs._live.clear()
            recovered = await service.resume_session_run(session_id, self.OWNER)
            self.assertEqual(await self.drain(api.session_run_stream(recovered)), events)

    async def test_memory_and_sse_snapshots_are_isolated_from_consumer_mutation(self):
        message = make_message()
        session = await self.repo.create(self.OWNER, 'snapshot', {})
        turn, _ = await self.repo.start_turn(session.id, self.OWNER, 'q', {}, [])
        stored = await self.repo.finish_turn(session.id, self.OWNER, turn.id, {'status': 'done', 'message': message})
        message['references'][0]['authors'].reverse()
        self.assertEqual(stored.public()['message'], make_message())
        returned = stored.public()['message']
        returned['metadata']['nested']['values'].append('mutated')
        self.assertEqual(stored.public()['message'], make_message())
        live = live_runs.LiveRun(session.id, self.OWNER, turn.id)
        payload = {'message': make_message()}
        live_runs.append(live, 'message_end', payload)
        live_runs.finish(live)
        payload['message']['blocks'].clear()
        first = [item async for item in live_runs.subscribe(live)]
        first[0][2]['message']['blocks'].clear()
        second = [item async for item in live_runs.subscribe(live)]
        self.assertEqual(second[0][2]['message'], make_message())

    async def test_legacy_history_and_import_remain_readable_without_inventing_sources(self):
        session = await self.repo.import_legacy(self.OWNER, {'import_key': 'legacy', 'turns': [
            {'role': 'user', 'content': 'q'},
            {'role': 'assistant', 'content': '旧文本 [[cite:literal]]  \n', 'sources': [{'title': 'old'}]},
        ]})
        response = await self.request('GET', f'/api/v2/agent/sessions/{session.id}')
        turn = response.json()['data']['turns'][0]
        self.assertIsNone(turn['message'])
        self.assertEqual(turn['assistant_content'], '旧文本 [[cite:literal]]  \n')
        self.assertEqual(turn['sources'], [{'title': 'old'}])
        live = await service._reuse_turn(session.turns[0], self.OWNER)
        self.assertIsNone((await self.drain(api.session_run_stream(live)))[-1][2]['message'])

    async def test_message_owner_isolation_still_applies(self):
        session_id, live = await self.start(self.gateway(make_message()))
        await live.task
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            response = await client.get(f'/api/v2/agent/sessions/{session_id}', headers={
                'x-shenzhi-anonymous-id': '00000000-0000-4000-8000-000000000099',
            })
        self.assertEqual(response.status_code, 404)
        self.assertNotIn('msg_fixture', response.text)

    async def test_v2_stream_envelope_preserves_nested_message(self):
        message = make_message()
        session_id, live = await self.start(self.gateway(message))
        await live.task
        self.repo.sessions[session_id].turns[-1].settings['_agent_protocol'] = 2
        response = await self.request('GET', f'/api/v2/agent/sessions/{session_id}/run/stream?after=0')
        self.assertEqual(response.status_code, 200)
        events = parse_sse(response.text)
        self.assertEqual(events[-1][0], 'result')
        self.assertEqual(events[-1][1]['message'], message)


class MessageGatewayValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_preserves_raw_payload_and_diagnoses_invalid_messages(self):
        message = make_message()
        for cls in (AgentGateway,):
            for invalid in (False, True):
                with self.subTest(gateway=cls.__name__, invalid=invalid):
                    payload = deepcopy(message)
                    if invalid:
                        payload['references'] = []
                    report = {'run_id': 'r1', 'task_id': 't1', 'status': 'completed',
                              'result': {'message': payload}, 'usage': {}}
                    event = {'task_id': 't1', 'run_id': 'r1', 'seq': 1, 'turn': 1,
                             'name': 'message_end', 'data': {'message': payload},
                             'occurred_at': '2026-11-26T00:00:00+00:00'}

                    def handler(request):
                        if request.url.path.endswith('/events'):
                            return httpx.Response(200, json={'events': [event]})
                        return httpx.Response(200, json={
                            'run_id': 'r1', 'task_id': 't1', 'attempt': 1, 'status': 'completed',
                            'created_at': '2026-11-26T00:00:00+00:00', 'task_status': 'completed',
                            'report': report,
                        })

                    gateway = cls(base_url='http://agent.test', token='test-only', transport=httpx.MockTransport(handler))
                    if invalid:
                        with self.assertLogs('app.services.agent_gateway.gateway', level='WARNING'):
                            self.assertEqual((await gateway.run('r1', 'owner'))['report']['result']['message'], payload)
                            self.assertEqual((await gateway.events('r1', 'owner', 0))[0]['data'], event['data'])
                    else:
                        self.assertEqual((await gateway.run('r1', 'owner'))['report']['result']['message'], message)
                        self.assertEqual((await gateway.events('r1', 'owner', 0))[0]['data'], event['data'])

    def test_validation_does_not_insert_omitted_defaults(self):
        message = make_message()
        message.pop('role')
        message.pop('schema_version')
        self.assertEqual(copy_message(message), message)
        with self.assertRaises(BusinessError):
            copy_message(message, status='failed')


class MessageExportTests(unittest.TestCase):
    def test_all_blocks_references_jsonl_and_html_escaping(self):
        import json
        from app.services.agent_sessions.export import export_html, export_jsonl
        message = make_message()
        message['blocks'][0]['content'] += '<script>alert(1)</script>'
        message['references'][0]['title'] = '<img src=x onerror=alert(1)>'
        entries = [{'kind': 'assistant', 'content': 'duplicate legacy', 'message': message},
                   {'kind': 'assistant', 'content': 'old format'}, {'kind': 'user', 'text': '<user>'}]
        self.assertEqual([json.loads(line) for line in export_jsonl(entries).splitlines()], entries)
        rendered = export_html('<title>', entries)
        import html
        for block in message['blocks']:
            self.assertIn(html.escape(block['content']), rendered)
        for reference in message['references']:
            self.assertIn(html.escape(reference['title']), rendered)
        self.assertNotIn('<script>', rendered)
        self.assertNotIn('<img src=x', rendered)
        self.assertNotIn('duplicate legacy', rendered)
        self.assertIn('old format', rendered)
        self.assertIn('&lt;user&gt;', rendered)


class ImageMessageValidationTests(unittest.TestCase):
    def test_backend_copy_preserves_full_image_payload(self):
        message = make_message()
        image = {'id': 'figure', 'type': 'image', 'url': '/api/v2/agent/assets/session/images/figure.png',
                 'alt': 'Architecture', 'caption': 'Figure 1', 'reference_ids': ['r2']}
        message['blocks'].append(image)
        self.assertEqual(copy_message(message), message)

    def test_backend_rejects_invalid_image_fields_duplicates_and_unresolved_references(self):
        image = {'id': 'figure', 'type': 'image', 'url': 'https://example.test/figure.png',
                 'alt': 'Architecture', 'caption': 'Figure 1', 'reference_ids': ['r2']}
        for updates in ({'url': 'javascript:alert(1)'}, {'url': '//example.test/a.png'},
                        {'alt': 12}, {'reference_ids': ['missing']}, {'id': '   '}):
            with self.subTest(updates=updates), self.assertRaises(ValidationError):
                copy_message({**make_message(), 'blocks': [{**image, **updates}]})
        with self.assertRaises(ValidationError):
            copy_message({**make_message(), 'blocks': [image, image]})


class KnowledgeEntityValidationTests(unittest.TestCase):
    def test_backend_rejects_invalid_funding_at_block_start_and_final_snapshot(self):
        from app.services.agent_sessions.messages import MessageCapture
        card = {'id': 'funding', 'type': 'knowledge_entity', 'entity_type': 'funding',
                'entity_id': 'funding:opaque', 'title': '基金'}
        changes = [*({'data': {'paper_count': value}} for value in (-1, True, '12', 1.5)),
                   {'data': {'funding_type': 12}}, {'data': {'navigation_categories': [12]}},
                   {'data': {'amount': 10}}, {'data': {'name_en': 'Scholar'}},
                   {'reference_ids': []}, {'reference_ids': None}, {'reference_ids': ['r2']},
                   {'references_ids': []}, {'entity_id': ' '}, {'title': ' '}]
        for change in changes:
            invalid = {**card, **change}
            snapshot = {**make_message(), 'blocks': [invalid]}
            with self.subTest(change=change), self.assertRaises(ValidationError):
                copy_message(snapshot)
            for name, data in [('block_start', {'message_id': snapshot['id'], 'block': invalid}),
                               ('message_end', {'message': snapshot})]:
                capture = MessageCapture()
                capture.event(name, data)
                self.assertTrue(capture.invalid)
                self.assertIsNone(capture.result({'message': snapshot}, status='done'))

    def test_backend_rejects_invalid_author_payload_at_events_and_snapshots(self):
        from app.services.agent_sessions.messages import MessageCapture
        card = {'id': 'author', 'type': 'knowledge_entity', 'entity_type': 'author',
                'entity_id': 'scholar:opaque', 'title': 'Scholar', 'data': {'name_en': 'Scholar'}}
        for changes in ({'data': {'metrics': {'h_index': True}}},
                        {'data': {'metrics': {'citation_count': -1}}},
                        {'data': {'affiliations': [{'unknown': 1}]}},
                        {'data': {'avatar_path': 'file:///srv/a.png'}},
                        {'data': {'unknown': 1}}, {'reference_ids': ['r2']}, {'reference_ids': []}, {'reference_ids': None}):
            invalid = {**make_message(), 'blocks': [{**card, **changes}]}
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                copy_message(invalid)
            capture = MessageCapture()
            capture.event('message_end', {'message': invalid})
            self.assertIsNone(capture.result({'message': invalid}, status='done'))

    def test_backend_shared_contract_preserves_paper_card(self):
        card = {'id': 'paper', 'type': 'knowledge_entity', 'entity_type': 'paper',
                'entity_id': 'paper:opaque/%2F?x=1', 'title': 'Paper',
                'data': {'authors': ['Author'], 'year': 2025, 'venue': 'CoRL', 'abstract': 'Summary'},
                'reference_ids': ['r2']}
        message = {**make_message(), 'blocks': [card]}
        self.assertEqual(copy_message(message), message)
        for updates in ({'entity_id': 3}, {'title': ' '}, {'data': {'unknown': 1}},
                        {'data': {'year': 9999}}, {'reference_ids': ['missing']}):
            with self.subTest(updates=updates), self.assertRaises(ValidationError):
                copy_message({**message, 'blocks': [{**card, **updates}]})
        with self.assertRaises(ValidationError):
            copy_message({**message, 'blocks': [card, card]})


class FileBlockValidationTests(unittest.TestCase):
    def test_shared_file_contract_preserves_fields_and_rejects_unsafe_payloads(self):
        block = {'id': 'file', 'type': 'file', 'filename': '研究笔记.csv', 'mime_type': 'text/csv',
                 'url': '/api/v2/agent/session/ses_example/file?path=notes.csv&download=true'}
        message = {**make_message(), 'blocks': [block]}
        self.assertEqual(copy_message(message), message)
        for changes in ({'url': 'file:///srv/secret'}, {'url': 'https://example.org/file.csv'},
                        {'mime_type': 'csv'}, {'filename': '../notes.csv'}, {'size': 123}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                copy_message({**message, 'blocks': [{**block, **changes}]})
