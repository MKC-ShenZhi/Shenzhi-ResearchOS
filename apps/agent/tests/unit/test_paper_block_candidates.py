"""Paper candidates use the existing card fixture, runtime and source registry."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from agent_contracts import validate_history
from agent_contracts.messages import AIMessage, KnowledgeEntityBlock, MarkdownBlock
from agent_app import (
    AgentRuntime, Finish, StopReason, TextDelta, ToolCall, ToolCallEvent,
    ToolResultMessage, message_from_dict, message_to_dict,
)
from agent_app.capabilities.block_adapters import PAPER_BLOCK_ADAPTER, paper_block, paper_candidates
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.execution.block_candidates import BlockCandidateRegistry
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.references import source_reference
from agent_app.execution.tools import ToolRegistry
from tests.unit.test_agent import FakeProvider
from tests.unit.test_message_blocks import replay


CARD = json.loads((Path(__file__).resolve().parents[4] / 'tests/e2e/agent-message-blocks/assets'
                   / 'KnowledgeEntity/paper-card.json').read_text(encoding='utf-8'))


def paper(**overrides):
    return {'id': CARD['entity_id'], 'title': CARD['title'], **deepcopy(CARD['data']),
            'doi': '10.1000/card', 'pdf_url': 'https://example.test/paper.pdf', **overrides}


def candidate(item):
    return paper_candidates(json.dumps(item, ensure_ascii=False))[0]


class PaperKnowledge:
    def __init__(self, items=None):
        self.items = items if items is not None else [paper(), paper(id='paper:second', title='Second paper')]
        self.search_calls = self.detail_calls = 0

    async def search(self, request):
        self.search_calls += 1
        return {'results': deepcopy(self.items)}

    async def get_paper(self, identifier):
        self.detail_calls += 1
        return SimpleNamespace(**deepcopy(next(item for item in self.items if item['id'] == identifier)))


class PaperAdapterTests(unittest.TestCase):
    def test_lazy_projection_matches_mock_without_trusting_source_markers(self):
        raw = paper(citation_id='forged', reference_ids=['forged'], citation_count=99)
        entry = candidate(raw)
        build = Mock(side_effect=paper_block)
        registry = BlockCandidateRegistry([replace(PAPER_BLOCK_ADAPTER, build=build)])
        registry.register([entry, entry])
        build.assert_not_called()
        raw['authors'].clear()
        block = registry.build(entry.id)
        build.assert_called_once()
        reference = source_reference(type='paper', entity_id=entry.key, title=entry.title)
        self.assertEqual(block.model_dump(), {**CARD, 'id': registry.block_id(entry.id), 'reference_ids': [reference.id]})
        self.assertEqual(registry.candidates[entry.id].data['citation_id'], 'forged')

    def test_identity_is_stable_for_raw_and_legacy_data_and_requires_id_and_title(self):
        raw = paper()
        legacy = {**raw, 'paper_id': raw['id']}
        del legacy['id']
        self.assertEqual(candidate(raw).id, candidate(legacy).id)
        self.assertEqual(candidate(raw).id, candidate(paper(title='New title')).id)
        self.assertNotEqual(candidate(raw).id, candidate(paper(id='other')).id)
        for field in ('id', 'title'):
            for value in (None, '', ' ', 123):
                with self.subTest(field=field, value=value):
                    invalid = paper(**{field: value})
                    self.assertEqual(paper_candidates(json.dumps({'results': [invalid, None]})), ())
                    self.assertIsNone(paper_block(invalid, 'block_test'))
            invalid = paper()
            del invalid[field]
            self.assertEqual(paper_candidates(json.dumps(invalid)), ())

    def test_full_authors_abstract_and_optional_fields_follow_existing_contract(self):
        authors = [' ', ' Author A ', *[f'Author {i}' for i in range(12)]]
        abstract = '完整摘要。' * 300
        block = paper_block(paper(authors=authors, venue=' ', abstract=abstract), 'block_test')
        self.assertEqual(block.data.authors, ['Author A', *authors[2:]])
        self.assertIsNone(block.data.venue)
        self.assertEqual(block.data.abstract, abstract)
        self.assertEqual(paper_block({'id': 'opaque', 'title': 'Title'}, 'block_test').data.model_dump(exclude_unset=True), {})
        self.assertEqual(paper_block(paper(authors=None, venue=None, year=None, abstract=None), 'block_test').data.model_dump(),
                         dict(authors=None, venue=None, year=None, abstract=None))
        for value in (True, '2025', 2025.5, 999, datetime.now(timezone.utc).year + 2):
            with self.subTest(year=value), self.assertRaises(ValidationError):
                paper_block(paper(year=value), 'block_test')


class PaperRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_choose_none_one_or_multiple_with_split_markers_and_only_used_references(self):
        for count in (0, 1, 2):
            with self.subTest(selected=count):
                service = PaperKnowledge()
                entries = [candidate(item) for item in service.items]
                chosen = entries[:count]
                build = Mock(side_effect=paper_block)
                adapter = replace(PAPER_BLOCK_ADAPTER, build=build)
                tools = knowledge_tools(service)
                for item in tools:
                    if item.spec.block_adapter is PAPER_BLOCK_ADAPTER:
                        item.spec = replace(item.spec, block_adapter=adapter)
                body = '前' + ''.join(f'[[block:{entry.id}]]中' for entry in chosen) + '后'
                provider = FakeProvider([
                    [ToolCallEvent(ToolCall('s', 'paper_search', {'query': 'q'})), Finish(StopReason.TOOL_CALLS)],
                    [*[TextDelta(char) for char in body], Finish(StopReason.STOP)],
                ])
                events = []
                result = await AgentRuntime(provider=provider, tools=tools).run('推荐论文', on_event=events.append)
                self.assertEqual(result.status, 'done', result.error)
                cards = [block for block in result.message.blocks if isinstance(block, KnowledgeEntityBlock)]
                self.assertEqual([block.entity_id for block in cards], [entry.key for entry in chosen])
                self.assertEqual([block.type for block in result.message.blocks],
                                 ['markdown'] + ['knowledge_entity', 'markdown'] * count)
                self.assertEqual(build.call_count, count)
                self.assertEqual(result.final_text, '前' + '中' * count + '后')
                self.assertEqual([ref.entity_id for ref in result.message.references], [entry.key for entry in chosen])
                for card in cards:
                    self.assertEqual(card.reference_ids, [next(ref.id for ref in result.message.references if ref.entity_id == card.entity_id)])
                    upsert = next(index for index, event in enumerate(events) if event.name == 'reference_upsert'
                                  and event.data['reference']['id'] == card.reference_ids[0])
                    start = next(index for index, event in enumerate(events) if event.name == 'block_start'
                                 and event.data['block']['id'] == card.id)
                    self.assertLess(upsert, start)
                self.assertEqual(service.search_calls, 1)
                self.assertEqual(service.detail_calls, 0)
                self.assertEqual(len(provider.requests), 2)
                wire = json.loads(next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool'))
                self.assertEqual([entry['id'] for entry in wire['block_candidates']], [entry.id for entry in entries])
                durable = next(item for item in result.messages if isinstance(item, ToolResultMessage))
                self.assertEqual([entry.data for entry in durable.block_candidates], service.items)
                self.assertEqual(message_from_dict(message_to_dict(durable)), durable)
                validate_history([message_to_dict(durable)])
                self.assertEqual(replay(events + events), result.message)
                self.assertEqual(AIMessage.model_validate_json(result.message.model_dump_json()), result.message)

    async def test_search_detail_share_identity_and_full_fields_survive_brief_budget(self):
        service = PaperKnowledge([paper(id=f'paper:{i}', title='Long title ' * 20,
                                        abstract='完整摘要' * 300, authors=[f'Author {n}' for n in range(12)]) for i in range(20)])
        tools = knowledge_tools(service)
        registry = ToolRegistry(tools)
        search = await registry.dispatch(ToolCall('s', 'paper_search', {'query': 'q', 'limit': 20}))
        brief = json.loads(search.content)
        self.assertGreater(brief['omitted'], 0)
        self.assertEqual(len(search.block_candidates), 20)
        self.assertEqual(len(search.references), 20)
        self.assertLessEqual(len(brief['results'][0]['abstract']), 301)
        self.assertEqual(len(brief['results'][0]['authors']), 8)
        entry = search.block_candidates[-1]
        detail = await registry.dispatch(ToolCall('d', 'paper_detail', {'paper_id': entry.key}))
        self.assertEqual(detail.block_candidates[0].id, entry.id)
        self.assertEqual(detail.blocks, ())
        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'[[block:{entry.id}]]后文'), Finish(StopReason.STOP)],
        ]), tools=tools).run('q', history=[ToolResultMessage('s', 'paper_search', search.content,
                                                          references=search.references, block_candidates=search.block_candidates)],
                            on_event=events.append)
        self.assertEqual(result.message.blocks[0].data.abstract, service.items[-1]['abstract'])
        self.assertEqual(result.message.blocks[0].data.authors, service.items[-1]['authors'])
        self.assertEqual([ref.entity_id for ref in result.message.references], [entry.key])
        self.assertEqual(replay(events), result.message)
        self.assertEqual(service.search_calls, 1)
        self.assertEqual(service.detail_calls, 1)

    async def test_citation_and_card_resolve_to_existing_source_alias(self):
        service = PaperKnowledge()
        entry = candidate(service.items[0])
        existing = source_reference(type='paper', title='Existing evidence', doi=service.items[0]['doi'])
        raw_ref = source_reference(type='paper', title=entry.title, entity_id=entry.key)
        body = f'引用[[cite:{raw_ref.id}]]\n[[block:{entry.id}]]\n继续[[cite:{existing.id}]]'
        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('d', 'paper_detail', {'paper_id': entry.key})), Finish(StopReason.TOOL_CALLS)],
            [*[TextDelta(char) for char in body], Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service)).run('q', history=[
            ToolResultMessage('r', 'read_paper', '{}', references=(existing,)),
        ], on_event=events.append)
        self.assertEqual([ref.id for ref in result.message.references], [existing.id])
        self.assertEqual(result.message.blocks[1].reference_ids, [existing.id])
        self.assertEqual(sum(event.name == 'reference_upsert' for event in events), 1)
        self.assertEqual(replay(events), result.message)

    async def test_legacy_search_and_detail_history_restore_without_fetching(self):
        raw = paper()
        legacy = {**raw, 'paper_id': raw['id']}
        del legacy['id']
        entry = candidate(legacy)
        service = PaperKnowledge()
        for name, payload in (('paper_search', {'results': [legacy]}), ('paper_detail', legacy)):
            result = await AgentRuntime(provider=FakeProvider([
                [TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)],
            ]), tools=knowledge_tools(service)).run('q', history=[ToolResultMessage('s', name, json.dumps(payload))])
            self.assertEqual(result.message.blocks[1].entity_id, entry.key)
            self.assertEqual(result.message.blocks[1].reference_ids, [result.message.references[0].id])
        self.assertEqual(service.search_calls + service.detail_calls, 0)

    async def test_checkpoint_retains_unselected_candidates_and_sources_after_compaction(self):
        service = PaperKnowledge()
        entries = [candidate(item) for item in service.items]
        store = InMemoryCheckpointStore()
        await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('s', 'paper_search', {'query': 'q'})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'[[block:{entries[0].id}]]'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service), checkpoint_store=store).run('q', run_id='paper-test')
        checkpoint = Checkpoint.from_json((await store.load('paper-test')).to_json())
        self.assertEqual([item['data'] for item in checkpoint.block_candidates], service.items)
        checkpoint.messages = [{'kind': 'user', 'text': '压缩后的历史'}]
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'[[block:{entries[0].id}]]继续[[block:{entries[1].id}]]后文'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service)).resume(checkpoint)
        self.assertEqual([block.entity_id for block in result.message.blocks if isinstance(block, KnowledgeEntityBlock)],
                         [entry.key for entry in entries])
        self.assertEqual([ref.entity_id for ref in result.message.references], [entry.key for entry in entries])
        self.assertEqual(service.search_calls, 1)

    async def test_invalid_selected_card_does_not_break_markdown_or_publish_its_source(self):
        entry = candidate(paper(year=True))
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(PaperKnowledge())).run('q', history=[
            ToolResultMessage('s', 'paper_search', '{}', block_candidates=(entry,)),
        ])
        self.assertEqual(result.final_text, '前[卡片不可用]后')
        self.assertTrue(all(isinstance(block, MarkdownBlock) for block in result.message.blocks))
        self.assertEqual(result.message.references, [])
