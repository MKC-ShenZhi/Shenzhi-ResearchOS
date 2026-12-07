"""Optional Author blocks: real tool/runtime paths, scripted providers, no network."""
import asyncio
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from agent_contracts import validate_history
from agent_contracts.messages import AIMessage, ImageBlock, KnowledgeEntityBlock, MarkdownBlock
from agent_app import (
    AgentRuntime, Finish, StopReason, TextDelta, ToolCall, ToolCallEvent,
    ToolOutput, ToolResultMessage, message_from_dict, message_to_dict, tool,
)
from agent_app.capabilities.block_adapters import AUTHOR_BLOCK_ADAPTER, author_block, scholar_candidates
from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.execution.block_candidates import BlockAdapter, BlockCandidateRegistry, block_candidate
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.message_stream import MessageStream
from agent_app.execution.references import source_reference
from agent_app.execution.tools import ToolRegistry
from agent_app.worker.host import report_payload
from tests.unit.test_agent import FakeProvider, HANG
from tests.unit.test_message_blocks import replay


def scholar(key='scholar:a', name='学者甲', **overrides):
    return {
        'scholar_id': key, 'name_zh': name, 'name_en': 'Scholar A',
        'avatar_path': '/api/v1/knowledge/scholar-avatar?path=a.png',
        'affiliations': [{'institution': '第一机构', 'position': '教授', 'ignored': 1},
                         {'institution': '第二机构', 'position': None}],
        'topics': ['A', 'B', 'C', 'D'], 'bio_zh': '完整原始简介。' * 150, 'bio_en': None,
        'metrics': {'source_work_count': 0, 'citation_count': None, 'h_index': 12, 'paper_count': 999},
        'raw_extra': {'retained': True}, **overrides,
    }


def candidate(item=None):
    return scholar_candidates(json.dumps(item or scholar(), ensure_ascii=False))[0]


class Knowledge:
    def __init__(self, items=None):
        self.items = items or [scholar(), scholar('scholar:b', '学者乙')]
        self.search_calls = self.detail_calls = 0

    async def search_scholars(self, query, *, limit, offset):
        self.search_calls += 1
        return dict(items=deepcopy(self.items), total=len(self.items), has_more=False)

    async def get_scholar(self, key):
        self.detail_calls += 1
        return deepcopy(next(item for item in self.items if item['scholar_id'] == key))


class CandidateAdapterTests(unittest.TestCase):
    def test_projection_happens_only_when_selected_and_preserves_source_values(self):
        raw = scholar()
        entry = candidate(raw)
        build = Mock(side_effect=author_block)
        registry = BlockCandidateRegistry([replace(AUTHOR_BLOCK_ADAPTER, build=build)])
        registry.register([entry, entry])
        self.assertEqual(len(registry.candidates), 1)
        build.assert_not_called()
        self.assertEqual(registry.candidates[entry.id].data, raw)
        raw['metrics']['h_index'] = 999
        block = registry.build(entry.id)
        build.assert_called_once()
        self.assertEqual(block.entity_id, entry.data['scholar_id'])
        self.assertEqual(block.title, '学者甲')
        self.assertEqual(block.data.topics, ['A', 'B', 'C'])
        self.assertEqual(block.data.metrics.source_work_count, 0)
        self.assertIsNone(block.data.metrics.citation_count)
        self.assertEqual(block.data.metrics.h_index, 12)
        self.assertEqual(len(block.data.affiliations), 2)
        self.assertEqual(block.data.bio_zh, entry.data['bio_zh'])
        self.assertNotIn('reference_ids', block.model_dump())
        self.assertNotIn('raw_extra', block.model_dump()['data'])
        self.assertNotIn('paper_count', block.model_dump()['data']['metrics'])

    def test_stable_identity_english_fallback_missing_names_and_invalid_metrics(self):
        first = candidate()
        same = candidate(scholar(name='新姓名'))
        other = candidate(scholar('other-id', '学者甲'))
        self.assertEqual(first.id, same.id)
        self.assertNotEqual(first.id, other.id)
        self.assertEqual(author_block(scholar(name=None), 'block_a').title, 'Scholar A')
        self.assertEqual(scholar_candidates(json.dumps(scholar(name=None, name_en=' '))), ())
        self.assertIsNone(author_block(scholar(name=None, name_en=None), 'block_a'))
        for value in (True, -1, '12', 1.2):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                author_block(scholar(metrics={'h_index': value}), 'block_a')

    def test_generic_registry_merges_updates_and_does_not_need_entity_fields(self):
        generic = BlockAdapter('test', lambda _text: (), lambda data, identifier: MarkdownBlock(id=identifier, content=data['body']))
        first = block_candidate(kind='test', key='opaque', title='Test', data={'body': 'old', 'nested': {'zero': 7, 'known': 'keep'}})
        update = block_candidate(kind='test', key='opaque', title='Test', data={'body': 'new', 'nested': {'zero': 0, 'known': None}})
        registry = BlockCandidateRegistry([generic])
        registry.register([first, update])
        self.assertEqual(registry.build(first.id).content, 'new')
        self.assertEqual(registry.candidates[first.id].data['nested'], {'zero': 0, 'known': 'keep'})


class SelectionStreamTests(unittest.TestCase):
    def test_card_marker_keeps_response_open_across_multiple_following_deltas(self):
        first, second = candidate(), candidate(scholar('scholar:b', '学者乙'))
        stream = MessageStream(lambda *_: None, model='fake', block_adapters=[AUTHOR_BLOCK_ADAPTER], block_candidates=[first, second])
        stream.append('前文[[blo')
        stream.append('ck:' + first.id[:12])
        self.assertEqual(stream.blocks, [])
        stream.append(first.id[12:] + ']]中间')
        self.assertEqual([block.type for block in stream.blocks], ['markdown', 'knowledge_entity'])
        stream.append('继续[[block:' + second.id)
        stream.append(']]后文')
        stream.append('仍属于同一次模型响应')
        message = stream.finish('done', duration_ms=0)
        self.assertEqual([block.type for block in message.blocks],
                         ['markdown', 'knowledge_entity', 'markdown', 'knowledge_entity', 'markdown'])
        self.assertEqual([block.content for block in message.blocks if isinstance(block, MarkdownBlock)],
                         ['前文', '中间继续', '后文仍属于同一次模型响应'])
        self.assertEqual(stream.last_text, '前文中间继续后文仍属于同一次模型响应')

    def test_every_boundary_interleaves_cards_and_citations_and_closes_events(self):
        entry = candidate()
        reference = source_reference(type='paper', title='Paper', entity_id='p1')
        text = f'前文 [[cite:{reference.id}]]\n[[block:{entry.id}]]\n后文'
        for boundary in range(len(text) + 1):
            events = []
            stream = MessageStream(lambda name, data: events.append((name, data)), model='fake',
                                   block_adapters=[AUTHOR_BLOCK_ADAPTER], block_candidates=[entry])
            stream.start()
            stream.register_candidates([reference])
            visible = stream.append(text[:boundary]) + stream.append(text[boundary:])
            message = stream.finish('done', duration_ms=0)
            self.assertEqual([block.type for block in message.blocks], ['markdown', 'knowledge_entity', 'markdown'])
            self.assertEqual(message.blocks[0].content, f'前文 [[cite:{reference.id}]]\n')
            self.assertEqual(message.blocks[2].content, '\n后文')
            self.assertEqual(visible, stream.last_text)
            self.assertEqual(message.references, [reference])
            self.assertNotIn('[[block:', visible)
            opened = None
            for name, data in events:
                if name == 'block_start':
                    self.assertIsNone(opened)
                    opened = data['block']['id']
                elif name == 'block_end':
                    self.assertEqual(opened, data['block_id'])
                    opened = None
            self.assertIsNone(opened)
            self.assertEqual(AIMessage.model_validate_json(message.model_dump_json()), message)

    def test_literals_multiple_and_repeated_selection_and_incomplete_markers(self):
        entry = candidate()
        examples = (f'`[[block:{entry.id}]]`\n```text\n[[block:{entry.id}]]\n```\n'
                    f'    [[block:{entry.id}]]\n$[[block:{entry.id}]]$\n\\[[block:{entry.id}]]\n')
        for boundary in range(len(examples) + 1):
            stream = MessageStream(lambda *_: None, model='fake', block_adapters=[AUTHOR_BLOCK_ADAPTER], block_candidates=[entry])
            stream.append(examples[:boundary])
            stream.append(examples[boundary:])
            message = stream.finish('done', duration_ms=0)
            self.assertEqual([block.type for block in message.blocks], ['markdown'])
            self.assertEqual(message.blocks[0].content, examples)
        stream = MessageStream(lambda *_: None, model='fake', block_adapters=[AUTHOR_BLOCK_ADAPTER], block_candidates=[entry])
        for character in f'[[block:{entry.id}]]A[[block:{entry.id}]]B[[block:unknown]]C[[block:unfinished':
            stream.append(character)
        message = stream.finish('failed', duration_ms=0)
        self.assertEqual([block.type for block in message.blocks], ['knowledge_entity', 'markdown'])
        self.assertEqual(stream.last_text, 'AB[卡片不可用]C[卡片选择不完整]')
        self.assertNotIn('unknown', stream.last_text)

    def test_invalid_selected_data_falls_back_without_breaking_surrounding_text(self):
        entry = candidate(scholar(metrics={'h_index': -1}))
        stream = MessageStream(lambda *_: None, model='fake', block_adapters=[AUTHOR_BLOCK_ADAPTER], block_candidates=[entry])
        stream.append(f'前[[block:{entry.id}]]后')
        message = stream.finish('done', duration_ms=0)
        self.assertEqual(stream.last_text, '前[卡片不可用]后')
        self.assertEqual([block.type for block in message.blocks], ['markdown'])
        self.assertEqual(message.metadata['invalid_block_candidates'], [entry.id])


class CandidateRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_model_can_choose_none_one_or_multiple_candidates_without_mapping_the_rest(self):
        service = Knowledge()
        entries = [candidate(item) for item in service.items]
        for chosen in ([], entries[:1], entries):
            with self.subTest(count=len(chosen)):
                build = Mock(side_effect=author_block)
                adapter = replace(AUTHOR_BLOCK_ADAPTER, build=build)
                tools = knowledge_tools(service)
                for item in tools:
                    if item.spec.block_adapter is not None:
                        item.spec = replace(item.spec, block_adapter=adapter)
                body = '前' + ''.join(f'[[block:{entry.id}]]中' for entry in chosen) + '后'
                provider = FakeProvider([
                    [ToolCallEvent(ToolCall('s', 'scholar_search', {'query': 'q'})), Finish(StopReason.TOOL_CALLS)],
                    [TextDelta(body), Finish(StopReason.STOP)],
                ])
                events = []
                result = await AgentRuntime(provider=provider, tools=tools).run('介绍学者', on_event=events.append)
                self.assertEqual(result.status, 'done', result.error)
                cards = [block for block in result.message.blocks if isinstance(block, KnowledgeEntityBlock)]
                self.assertEqual([block.entity_id for block in cards], [entry.key for entry in chosen])
                self.assertEqual(build.call_count, len(chosen))
                self.assertEqual(result.message.references, [])
                self.assertEqual(len(provider.requests), 2)
                wire = json.loads(next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool'))
                self.assertEqual([item['id'] for item in wire['block_candidates']], [entry.id for entry in entries])
                self.assertNotIn(service.items[0]['bio_zh'], json.dumps(wire, ensure_ascii=False))
                durable = next(item for item in result.messages if isinstance(item, ToolResultMessage))
                self.assertEqual(durable.block_candidates[0].data, service.items[0])
                self.assertEqual(message_from_dict(message_to_dict(durable)), durable)
                validate_history([message_to_dict(durable)])
                self.assertEqual(replay(events), result.message)
                self.assertEqual(replay(events + events), result.message)
                self.assertEqual(AIMessage.model_validate(report_payload({'task_id': 't', 'run_id': 'r'}, result)['result']['message']), result.message)
        self.assertEqual(service.search_calls, 3)
        self.assertEqual(service.detail_calls, 0)

    async def test_search_and_detail_share_identity_without_eager_blocks(self):
        service = Knowledge()
        registry = ToolRegistry(knowledge_tools(service))
        searched = await registry.dispatch(ToolCall('s', 'scholar_search', {'query': 'q'}))
        detailed = await registry.dispatch(ToolCall('d', 'scholar_detail', {'scholar_id': 'scholar:a'}))
        self.assertEqual(searched.blocks, ())
        self.assertEqual(detailed.blocks, ())
        self.assertEqual(searched.block_candidates[0].id, detailed.block_candidates[0].id)
        self.assertEqual(detailed.block_candidates[0].data['topics'], ['A', 'B', 'C', 'D'])

    async def test_history_and_legacy_tool_text_restore_without_fetching_again(self):
        service = Knowledge()
        entry = candidate(service.items[0])
        for history in (
            [ToolResultMessage('s', 'scholar_search', '{}', block_candidates=(entry,))],
            [ToolResultMessage('s', 'scholar_search', json.dumps({'results': [service.items[0]]}))],
        ):
            provider = FakeProvider([[TextDelta(f'[[block:{entry.id}]]'), Finish(StopReason.STOP)]])
            result = await AgentRuntime(provider=provider, tools=knowledge_tools(service)).run('展开', history=history)
            self.assertEqual(result.message.blocks[0].entity_id, entry.key)
            wire = json.loads(next(item['content'] for item in provider.requests[0].messages if item['role'] == 'tool'))
            self.assertEqual(wire['block_candidates'][0]['id'], entry.id)
        self.assertEqual(service.search_calls + service.detail_calls, 0)

    async def test_failed_or_unknown_tools_cannot_restore_candidates(self):
        entry = candidate()
        for name, is_error, candidates in (('scholar_search', True, ()), ('scholar_search', True, (entry,)), ('unknown_tool', False, ())):
            history = [ToolResultMessage('s', name, json.dumps({'results': [entry.data]}), is_error=is_error, block_candidates=candidates)]
            result = await AgentRuntime(provider=FakeProvider([[TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)]]),
                                        tools=knowledge_tools(Knowledge())).run('q', history=history)
            self.assertEqual(result.final_text, '前[卡片不可用]后')
            self.assertTrue(all(isinstance(block, MarkdownBlock) for block in result.message.blocks))

    async def test_one_tool_can_register_reference_and_block_candidates_independently(self):
        entry = candidate()
        source = source_reference(type='paper', title='Evidence', entity_id='paper:evidence')

        @tool(name='mixed_search', description='test', block_adapter=AUTHOR_BLOCK_ADAPTER)
        async def mixed_search():
            return ToolOutput(content='{"results": []}', references=(source,), block_candidates=(entry,))

        provider = FakeProvider([
            [ToolCallEvent(ToolCall('s', 'mixed_search', {})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'引用[[cite:{source.id}]]\n[[block:{entry.id}]]\n结尾'), Finish(StopReason.STOP)],
        ])
        events = []
        result = await AgentRuntime(provider=provider, tools=[mixed_search]).run('q', on_event=events.append)
        self.assertEqual(result.message.references, [source])
        self.assertEqual(result.message.blocks[1].entity_id, entry.key)
        self.assertNotIn('reference_ids', result.message.blocks[1].model_dump())
        self.assertEqual(replay(events), result.message)
        wire = json.loads(next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool'))
        self.assertEqual(wire['references'][0]['id'], source.id)
        self.assertEqual(wire['block_candidates'][0]['id'], entry.id)

    async def test_checkpoint_keeps_full_candidates_after_tool_history_compaction_and_deduplicates(self):
        service = Knowledge()
        entries = [candidate(item) for item in service.items]
        store = InMemoryCheckpointStore()
        first = await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('s', 'scholar_search', {'query': 'q'})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'[[block:{entries[0].id}]]'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service), checkpoint_store=store).run('q', run_id='candidate-test')
        checkpoint = Checkpoint.from_json((await store.load('candidate-test')).to_json())
        self.assertEqual(len(checkpoint.block_candidates), 2)
        self.assertEqual(checkpoint.block_candidates[1]['data'], service.items[1])
        checkpoint.messages = [{'kind': 'user', 'text': '压缩后的摘要与已有候选 ID'}]
        events = []
        resumed = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'[[block:{entries[0].id}]]新[[block:{entries[1].id}]]'), Finish(StopReason.STOP)],
        ]), tools=knowledge_tools(service)).resume(checkpoint, on_event=events.append)
        self.assertEqual([block.entity_id for block in resumed.message.blocks if isinstance(block, KnowledgeEntityBlock)],
                         [entry.key for entry in entries])
        self.assertEqual(resumed.message.blocks[0], first.message.blocks[0])
        self.assertEqual(events[0].seq, checkpoint.event_seq + 1)
        self.assertEqual(service.search_calls, 1)
        self.assertEqual(service.detail_calls, 0)
        self.assertEqual(Checkpoint.from_json('{"run_id":"old","turn":0,"messages":[]}').block_candidates, [])

    async def test_direct_tool_blocks_still_emit_without_model_selection(self):
        image = ImageBlock(id='direct_image', url='/images/chart.png')

        @tool(name='draw_chart', description='test')
        async def draw_chart():
            return ToolOutput(content='chart ready', blocks=(image,))

        entry = candidate()
        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('s', 'scholar_search', {'query': 'q'})),
             ToolCallEvent(ToolCall('p', 'draw_chart', {})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)],
        ]), tools=[*knowledge_tools(Knowledge()), draw_chart]).run('q', on_event=events.append)
        self.assertEqual([block.type for block in result.message.blocks], ['image', 'markdown', 'knowledge_entity', 'markdown'])
        self.assertEqual(result.message.blocks[0], image)
        self.assertEqual(replay(events), result.message)

    async def test_cancellation_keeps_inserted_card_and_flushes_partial_marker(self):
        entry = candidate()
        events = []
        ready = asyncio.Event()

        def observe(event):
            events.append(event)
            if event.name == 'block_start' and event.data['block']['type'] == 'knowledge_entity':
                ready.set()

        history = [ToolResultMessage('s', 'scholar_search', '{}', block_candidates=(entry,))]
        running = asyncio.create_task(AgentRuntime(provider=FakeProvider([
            [TextDelta(f'前[[block:{entry.id}]]后[[block:unfinished'), HANG],
        ]), tools=knowledge_tools(Knowledge())).run('q', history=history, on_event=observe))
        await asyncio.wait_for(ready.wait(), 2)
        running.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await running
        message = replay(events)
        self.assertEqual(message.status, 'stopped')
        self.assertEqual(message.blocks[1].entity_id, entry.key)
        self.assertEqual(message.blocks[-1].content, '后[卡片选择不完整]')
