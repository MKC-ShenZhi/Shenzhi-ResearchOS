"""Funding selection through the existing candidate/runtime path; no live services."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from agent_contracts import validate_history
from agent_contracts.messages import AIMessage, KnowledgeEntityBlock, MarkdownBlock
from agent_app import (
    AgentRuntime, Finish, StopReason, TextDelta, ToolCall, ToolCallEvent,
    ToolResultMessage, message_from_dict, message_to_dict,
)
from agent_app.capabilities.block_adapters import (
    FUNDING_BLOCK_ADAPTER, funding_block, funding_candidates, scholar_candidates,
)
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.execution.block_candidates import BlockCandidateRegistry
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.references import source_reference
from agent_app.execution.tools import ToolRegistry
from tests.unit.test_agent import FakeProvider
from tests.unit.test_message_blocks import replay


# Reuse the FundingCard fixture already consumed by the existing Web/Backend Mock.
CARD = json.loads((Path(__file__).resolve().parents[4] / 'tests/e2e/agent-message-blocks/assets'
                   / 'KnowledgeEntity/funding-card.json').read_text(encoding='utf-8'))


def funding(**overrides):
    return {'funding_id': CARD['entity_id'], 'name': CARD['title'],
            **deepcopy(CARD['data']), **overrides}


def candidate(item):
    return funding_candidates(json.dumps(item, ensure_ascii=False))[0]


class FundingKnowledge:
    def __init__(self, items=None):
        self.items = items if items is not None else [funding(), funding(funding_id='fund:second', paper_count=0)]
        self.search_calls = self.paper_calls = 0

    async def search_fundings(self, query, *, limit, offset):
        self.search_calls += 1
        return dict(items=deepcopy(self.items), total=len(self.items), has_more=False)

    async def search_by_funding(self, funding, *, top_k):
        self.paper_calls += 1
        return {'results': [{'id': 'paper:preview', 'title': 'Preview'}]}


class FundingAdapterTests(unittest.TestCase):
    def test_selected_projection_matches_existing_mock_and_is_lazy(self):
        raw = funding(amount=999, principal='ignored', reference_ids=['ignored'])
        entry = candidate(raw)
        build = Mock(side_effect=funding_block)
        registry = BlockCandidateRegistry([replace(FUNDING_BLOCK_ADAPTER, build=build)])
        registry.register([entry, entry])
        build.assert_not_called()
        self.assertEqual(registry.candidates[entry.id].data, raw)
        raw['navigation_categories'].clear()
        self.assertEqual(registry.build(entry.id).model_dump(), {**CARD, 'id': registry.block_id(entry.id)})
        build.assert_called_once()

    def test_identity_uses_stable_id_without_name_or_cross_kind_collisions(self):
        entry = candidate(funding())
        self.assertEqual(entry.id, candidate(funding(name='改名')).id)
        self.assertNotEqual(entry.id, candidate(funding(funding_id='other')).id)
        author = scholar_candidates(json.dumps({'scholar_id': entry.key, 'name_zh': entry.title}))[0]
        self.assertNotEqual(entry.id, author.id)
        for field in ('funding_id', 'name'):
            for value in (None, '', ' ', 123):
                with self.subTest(field=field, value=value):
                    raw = funding(**{field: value})
                    self.assertEqual(funding_candidates(json.dumps({'items': [raw, None]})), ())
                    self.assertIsNone(funding_block(raw, 'block_test'))
            raw = funding()
            del raw[field]
            self.assertEqual(funding_candidates(json.dumps(raw)), ())

    def test_zero_null_absence_and_invalid_counts_follow_formal_contract(self):
        self.assertEqual(funding_block(funding(paper_count=0), 'block_test').data.paper_count, 0)
        self.assertIsNone(funding_block(funding(paper_count=None), 'block_test').data.paper_count)
        block = funding_block({'funding_id': 'opaque', 'name': 'Title'}, 'block_test')
        self.assertEqual(block.data.model_dump(exclude_unset=True), {})
        self.assertNotIn('reference_ids', block.model_dump())
        for value in (True, -1, '12', 1.2):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                funding_block(funding(paper_count=value), 'block_test')


class FundingRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_model_selects_none_one_or_multiple_and_keeps_streaming_after_cards(self):
        for count in (0, 1, 2):
            with self.subTest(selected=count):
                service = FundingKnowledge()
                entries = [candidate(item) for item in service.items]
                chosen = entries[:count]
                build = Mock(side_effect=funding_block)
                tools = knowledge_tools(service)
                search = next(tool for tool in tools if tool.spec.name == 'funding_search')
                search.spec = replace(search.spec, block_adapter=replace(FUNDING_BLOCK_ADAPTER, build=build))
                body = '前' + ''.join(f'[[block:{entry.id}]]中' for entry in chosen) + '后'
                provider = FakeProvider([
                    [ToolCallEvent(ToolCall('f', 'funding_search', {'query': '基金'})), Finish(StopReason.TOOL_CALLS)],
                    [*[TextDelta(char) for char in body], Finish(StopReason.STOP)],
                ])
                events = []
                result = await AgentRuntime(provider=provider, tools=tools).run('推荐基金', on_event=events.append)
                self.assertEqual(result.status, 'done', result.error)
                self.assertEqual([block.entity_id for block in result.message.blocks if isinstance(block, KnowledgeEntityBlock)],
                                 [entry.key for entry in chosen])
                self.assertEqual(build.call_count, count)
                self.assertEqual([block.type for block in result.message.blocks],
                                 ['markdown'] + ['knowledge_entity', 'markdown'] * count)
                self.assertEqual(result.final_text, '前' + '中' * count + '后')
                self.assertEqual(result.message.references, [])
                self.assertEqual(service.search_calls, 1)
                self.assertEqual(service.paper_calls, 0)
                self.assertEqual(len(provider.requests), 2)
                wire = json.loads(next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool'))
                self.assertEqual(wire['block_candidates'], [dict(id=entry.id, kind='funding', title=entry.title) for entry in entries])
                durable = next(item for item in result.messages if isinstance(item, ToolResultMessage))
                self.assertEqual([entry.data for entry in durable.block_candidates], service.items)
                self.assertEqual(message_from_dict(message_to_dict(durable)), durable)
                validate_history([message_to_dict(durable)])
                self.assertEqual(replay(events + events), result.message)
                self.assertEqual(AIMessage.model_validate_json(result.message.model_dump_json()), result.message)

    async def test_history_restores_typed_and_legacy_candidates_without_fetching(self):
        service = FundingKnowledge()
        entry = candidate(service.items[0])
        for history in (
            [ToolResultMessage('f', 'funding_search', '{}', block_candidates=(entry,))],
            [ToolResultMessage('f', 'funding_search', json.dumps({'results': [entry.data]}))],
        ):
            result = await AgentRuntime(provider=FakeProvider([
                [TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)],
            ]), tools=knowledge_tools(service)).run('展开', history=history)
            self.assertEqual(result.message.blocks[1].entity_id, entry.key)
        self.assertEqual(service.search_calls + service.paper_calls, 0)

    async def test_author_funding_and_references_share_the_existing_output_path(self):
        fund = candidate(funding())
        author = scholar_candidates(json.dumps({'scholar_id': fund.key, 'name_zh': '学者'}))[0]
        reference = source_reference(type='paper', title='证据', entity_id='paper:evidence')
        history = [
            ToolResultMessage('a', 'scholar_search', '{}', block_candidates=(author,)),
            ToolResultMessage('f', 'funding_search', '{}', block_candidates=(fund,)),
            ToolResultMessage('p', 'paper_search', '{}', references=(reference,)),
        ]
        body = f'证据[[cite:{reference.id}]]\n[[block:{author.id}]]\n资助\n[[block:{fund.id}]]\n后文[[cite:{reference.id}]]'
        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [*[TextDelta(char) for char in body], Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(FundingKnowledge())).run('q', history=history, on_event=events.append)
        self.assertEqual([block.type for block in result.message.blocks],
                         ['markdown', 'knowledge_entity', 'markdown', 'knowledge_entity', 'markdown'])
        self.assertEqual(result.message.blocks[1].entity_type, 'author')
        self.assertEqual(result.message.blocks[3].entity_type, 'funding')
        self.assertEqual(result.message.references, [reference])
        for index in (1, 3):
            self.assertNotIn('reference_ids', result.message.blocks[index].model_dump())
        self.assertEqual(replay(events), result.message)

    async def test_checkpoint_retains_unselected_funding_after_compaction(self):
        service = FundingKnowledge()
        entries = [candidate(item) for item in service.items]
        store = InMemoryCheckpointStore()
        await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('f', 'funding_search', {'query': '基金'})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'[[block:{entries[0].id}]]'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service), checkpoint_store=store).run('q', run_id='funding-test')
        checkpoint = Checkpoint.from_json((await store.load('funding-test')).to_json())
        self.assertEqual([entry['data'] for entry in checkpoint.block_candidates], service.items)
        checkpoint.messages = [{'kind': 'user', 'text': '压缩后的历史'}]
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'[[block:{entries[0].id}]]继续[[block:{entries[1].id}]]后文'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service)).resume(checkpoint)
        self.assertEqual([block.entity_id for block in result.message.blocks if isinstance(block, KnowledgeEntityBlock)],
                         [entry.key for entry in entries])
        self.assertEqual(result.message.blocks[-1].content, '后文')
        self.assertEqual(service.search_calls, 1)

    async def test_tool_budget_does_not_discard_raw_candidates_and_papers_do_not_infer_cards(self):
        service = FundingKnowledge([funding(funding_id=f'fund:{index}', name='长名称' * 200) for index in range(20)])
        registry = ToolRegistry(knowledge_tools(service))
        result = await registry.dispatch(ToolCall('f', 'funding_search', {'query': 'q', 'limit': 20}))
        self.assertEqual(result.blocks, ())
        self.assertEqual(len(result.block_candidates), 20)
        self.assertEqual([entry.data for entry in result.block_candidates], service.items)
        brief = json.loads(result.content)
        self.assertLess(len(brief['results']), 20)
        self.assertEqual(brief['omitted'] + len(brief['results']), 20)
        papers = await registry.dispatch(ToolCall('p', 'funding_papers', {'funding': '名称查询'}))
        self.assertEqual(papers.block_candidates, ())
        self.assertEqual(papers.blocks, ())
        self.assertNotIn('paper_count', json.loads(papers.content))

    async def test_invalid_selection_does_not_break_surrounding_markdown(self):
        entry = candidate(funding(paper_count=-1))
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(FundingKnowledge())).run('q', history=[
            ToolResultMessage('f', 'funding_search', '{}', block_candidates=(entry,)),
        ])
        self.assertEqual(result.final_text, '前[卡片不可用]后')
        self.assertTrue(all(isinstance(block, MarkdownBlock) for block in result.message.blocks))
        self.assertEqual(result.message.metadata['invalid_block_candidates'], [entry.id])
