"""Candidate registration with scripted providers and mock transports only."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from agent_contracts.citations import CitationScanner, citation_ids
from agent_app import AgentRuntime, Finish, StopReason, TextDelta, ToolCall, ToolCallEvent, ToolResultMessage
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.capabilities.read_paper import read_paper_tool
from agent_app.capabilities.fetch_url import fetch_url_tool
from agent_app.capabilities.web_search import web_search_tool
from agent_app.execution.message_stream import MessageStream
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.references import source_reference
from agent_app.execution.tools import ToolRegistry
from tests.unit.test_agent import FakeProvider


class CitationScanningTests(unittest.TestCase):
    def test_literals_are_preserved_at_every_stream_boundary(self):
        text = ('代码 `[[cite:sample]]`、``[[cite:sample2]]``\n'
                '```python\n[[cite:fenced]]\n```\n'
                '~~~text\n[[cite:tilde]]\n~~~\n'
                '    [[cite:indented]]\n'
                '$[[cite:math]]$ 与 \\([[cite:latex]]\\)\n'
                '\\[[cite:escaped]]\n正文 [[cite:actual]]')
        for boundary in range(len(text) + 1):
            scanner = CitationScanner()
            parts = scanner.feed(text[:boundary]) + scanner.feed(text[boundary:], final=True)
            self.assertEqual(''.join(part.text for part in parts), text)
            self.assertEqual([part.reference_id for part in parts if part.reference_id is not None], ['actual'],
                             f'boundary={boundary}, prefix={text[:boundary]!r}')
        scanner = CitationScanner()
        parts = [part for character in text for part in scanner.feed(character)] + scanner.feed('', final=True)
        self.assertEqual([part.reference_id for part in parts if part.reference_id is not None], ['actual'])

    def test_unclosed_code_and_nested_lists(self):
        self.assertEqual(citation_ids('正文 [[cite:a]]\n```text\n[[cite:example]]'), ['a'])
        self.assertEqual(citation_ids('1. 列表\n    - 子项 [[cite:nested]]'), ['nested'])

    def test_candidate_is_published_only_at_first_real_citation(self):
        events = []
        source = source_reference(type='paper', title='Actual source', entity_id='paper:one')
        stream = MessageStream(lambda name, data: events.append((name, data)), model='mock')
        stream.start()
        stream.register_candidates([source, source_reference(type='paper', title='Unused')])
        self.assertEqual(stream.snapshot().references, [])
        self.assertFalse(any(name == 'reference_upsert' for name, _ in events))
        stream.append(f'引用 [[cite:{source.id}]]，示例 `[[cite:rX]]`。')
        self.assertEqual(sum(name == 'reference_upsert' for name, _ in events), 1)
        first_ref = next(i for i, event in enumerate(events) if event[0] == 'reference_upsert')
        first_text = next(i for i, event in enumerate(events) if event[0] == 'block_delta')
        self.assertLess(first_ref, first_text)
        message = stream.finish('done', duration_ms=1)
        self.assertEqual(message.references, [source])
        self.assertIn('`[[cite:rX]]`', message.blocks[0].content)
        self.assertNotIn('invalid_citations', message.metadata)

    def test_model_sidecar_cannot_create_a_candidate(self):
        stream = MessageStream(lambda *_: None, model='mock')
        stream.append('正文 [[cite:r1]]\n<references_json>\n'
                      '[{"id":"r1","type":"paper","title":"Invented"}]\n</references_json>')
        message = stream.finish('done', duration_ms=1)
        self.assertEqual(message.references, [])
        self.assertIn('[引用不可用]', message.blocks[0].content)
        self.assertNotIn('references_json', message.blocks[0].content)


class MockKnowledge:
    def __init__(self):
        self.search_calls = 0
        self.detail_calls = 0

    async def search(self, _request):
        self.search_calls += 1
        return {'results': [
            {'id': 'paper:one', 'title': 'One', 'authors': ['Ada'], 'year': 2025},
            {'id': 'paper:unused', 'title': 'Not used', 'authors': []},
        ]}

    async def get_paper(self, _identifier):
        self.detail_calls += 1
        return SimpleNamespace(id='paper:one', title='One', authors=['Ada'], year=2025,
                               venue='Fixture', pdf_url='https://example.test/one.pdf', doi='10.1/one')


class CandidateRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_ids_bind_to_evidence_without_second_model_call(self):
        knowledge = MockKnowledge()
        source = source_reference(type='paper', title='One', entity_id='paper:one', authors=['Ada'], year=2025)
        provider = FakeProvider([
            [ToolCallEvent(ToolCall('s', 'paper_search', {'query': 'q'})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'结论 [[cite:{source.id}]]，再次 [[cite:{source.id}]]'), Finish(StopReason.STOP)],
        ])
        result = await AgentRuntime(provider=provider, tools=knowledge_tools(knowledge)).run('q')
        evidence = json.loads(next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool'))
        self.assertEqual(evidence['results'][0]['citation_id'], source.id)
        self.assertEqual(result.message.references, [source])
        self.assertEqual(len(provider.requests), 2)  # Normal tool loop only.
        self.assertEqual(knowledge.search_calls, 1)
        self.assertEqual(knowledge.detail_calls, 0)

    async def test_search_detail_and_pdf_url_alias_preserve_identity(self):
        knowledge = MockKnowledge()
        tools = ToolRegistry(knowledge_tools(knowledge))
        search = await tools.dispatch(ToolCall('s', 'paper_search', {'query': 'q'}))
        detail = await tools.dispatch(ToolCall('d', 'paper_detail', {'paper_id': 'paper:one'}))
        stream = MessageStream(lambda *_: None, model='mock')
        stream.register_candidates(search.references)
        stream.register_candidates(detail.references)
        pdf = source_reference(type='paper', title='https://example.test/one.pdf', url='https://example.test/one.pdf')
        stream.register_candidates([pdf])
        bound = json.loads(stream.sources.bind(json.dumps({'citation_id': pdf.id}), [pdf]))
        self.assertEqual(bound['citation_id'], search.references[0].id)
        stream.append(f'结果 [[cite:{pdf.id}]]')
        message = stream.finish('done', duration_ms=1)
        self.assertEqual(len(message.references), 1)
        self.assertEqual(message.references[0].id, search.references[0].id)
        self.assertEqual(message.references[0].doi, '10.1/one')
        self.assertEqual(message.references[0].title, 'One')
        self.assertEqual(message.references[0].entity_id, 'paper:one')

    async def test_external_fetch_and_read_have_candidates_without_knowledge_lookup(self):
        for factory in (fetch_url_tool, read_paper_tool):
            with self.subTest(factory=factory.__name__):
                tool = factory(transport=httpx.MockTransport(lambda request: httpx.Response(
                    200, headers={'content-type': 'text/html'}, content=b'<main>Actual evidence</main>', request=request)))
                result = await ToolRegistry([tool]).dispatch(ToolCall('r', tool.spec.name, {'url': 'https://203.0.113.1/paper'}))
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(len(result.references), 1)
                self.assertEqual(json.loads(result.content)['citation_id'], result.references[0].id)
                self.assertEqual(result.references[0].url, 'https://203.0.113.1/paper')

    async def test_read_keeps_known_paper_metadata_with_one_existing_lookup(self):
        knowledge = MockKnowledge()
        tool = read_paper_tool(knowledge=knowledge)
        payload = {'title': 'PDF title', 'url': 'https://example.test/one.pdf', 'pdf': True, 'text': 'Evidence'}
        with patch('agent_app.capabilities.read_paper._read_paper_sync', return_value=json.dumps(payload)):
            result = await ToolRegistry([tool]).dispatch(ToolCall('r', 'read_paper', {'paper_id': 'paper:one'}))
        self.assertEqual(knowledge.detail_calls, 1)
        self.assertEqual(result.references[0].entity_id, 'paper:one')
        self.assertEqual(result.references[0].title, 'One')

    async def test_arxiv_abs_pdf_and_version_deduplicate(self):
        stream = MessageStream(lambda *_: None, model='mock')
        refs = [source_reference(type='paper', title='DP', url=url) for url in (
            'https://arxiv.org/abs/2303.04137', 'https://arxiv.org/pdf/2303.04137v5.pdf')]
        stream.register_candidates(refs)
        stream.append(' '.join(f'[[cite:{ref.id}]]' for ref in refs))
        self.assertEqual(len(stream.finish('done', duration_ms=1).references), 1)

    async def test_checkpoint_recovers_uncited_candidate_after_tool_history_is_compacted(self):
        source = source_reference(type='paper', title='Saved candidate', entity_id='paper:saved')
        stream = MessageStream(lambda *_: None, model='mock')
        stream.start()
        checkpoint = Checkpoint(run_id='r', turn=1, messages=[{'kind': 'user', 'text': 'resume'}],
                                presentation=stream.snapshot().model_dump(), event_seq=9,
                                reference_candidates=[source.model_dump()])
        checkpoint = Checkpoint.from_json(checkpoint.to_json())
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'引用恢复的资料 [[cite:{source.id}]]'), Finish(StopReason.STOP)],
        ])).resume(checkpoint)
        self.assertEqual(result.message.references, [source])

    async def test_failed_tool_result_is_never_restored_as_evidence(self):
        history = [ToolResultMessage('failed', 'read_paper', '{"title":"Invalid evidence","url":"https://example.test/x"}', True)]
        tool = read_paper_tool()
        source = tool.spec.reference_adapter(history[0].content).references[0]
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'[[cite:{source.id}]]'), Finish(StopReason.STOP)],
        ]), tools=[tool]).run('q', history=history)
        self.assertEqual(result.message.references, [])

    async def test_web_search_registers_each_retained_item(self):
        tool = web_search_tool()
        with patch('agent_app.capabilities.web_search.web_search', return_value=(
            [{'title': 'Page', 'url': 'https://example.test/', 'snippet': 'evidence'}], [],
        )):
            result = await ToolRegistry([tool]).dispatch(ToolCall('w', 'web_search', {'query': 'q'}))
        self.assertEqual(json.loads(result.content)[0]['citation_id'], result.references[0].id)
