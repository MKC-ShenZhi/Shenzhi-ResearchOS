"""Architecture checks using scripted providers and real Runtime/Worker adapters."""
import asyncio
import json
import unittest
from unittest.mock import patch

from agent_contracts.messages import AIMessage, MESSAGE_EVENT_MODELS
from agent_app import (
    AgentRuntime, Finish, ReasoningDelta, StopReason, TextDelta, ToolCall,
    ToolCallEvent, ToolOutput, ToolResultMessage, message_from_dict, message_to_dict, tool,
)
from agent_app.capabilities.web_search import web_search_tool
from agent_app.capabilities.read_paper import read_paper_tool
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.message_stream import MessageStream
from agent_app.execution.references import source_reference
from agent_app.worker.host import report_payload
from tests.unit.test_agent import FakeProvider, HANG


def model_output(body, *references):
    records = [ref.model_dump(exclude_none=True) if hasattr(ref, 'model_dump') else ref for ref in references]
    return body + '\n<references_json>\n' + json.dumps(records, ensure_ascii=False) + '\n</references_json>'


def replay(events):
    """A consumer reconstructs state from events; message_end must only calibrate."""
    message = None
    opened = None
    seen = set()
    for event in events:
        if event.seq in seen:
            continue
        seen.add(event.seq)
        name, data = event.name, event.data
        if name not in MESSAGE_EVENT_MODELS:
            continue
        MESSAGE_EVENT_MODELS[name].model_validate(data)
        if name == 'message_start':
            message = json.loads(json.dumps(data['message']))
        elif name == 'block_start':
            assert opened is None
            opened = data['block']['id']
            message['blocks'].append(dict(data['block']))
        elif name == 'block_delta':
            assert data['block_id'] == opened
            message['blocks'][-1]['content'] += data['delta']
        elif name == 'block_end':
            assert data['block_id'] == opened
            opened = None
        elif name == 'reference_upsert':
            refs = {ref['id']: ref for ref in message['references']}
            refs[data['reference']['id']] = data['reference']
            message['references'] = list(refs.values())
        elif name == 'message_end':
            assert opened is None
            assert message['blocks'] == data['message']['blocks']
            assert message['references'] == data['message']['references']
            message = data['message']
    return AIMessage.model_validate(message)


class MessageAssemblyTests(unittest.TestCase):
    def test_citation_can_split_at_every_character_and_round_trip(self):
        ref = source_reference(type='paper', title='Paper', entity_id='p1')
        content = f'# 回答\n\n结果 [[cite:{ref.id}]]，再次引用 [[cite:{ref.id}]]。\n```py\nx = 1\n```'
        output = content
        for boundary in range(len(output) + 1):
            events = []
            stream = MessageStream(lambda name, data: events.append((name, data)), model='fake')
            stream.start()
            stream.register_candidates([ref])
            stream.append(output[:boundary])
            stream.append(output[boundary:])
            message = stream.finish('done', duration_ms=1)
            expected = content
            self.assertEqual(message.blocks[0].content, expected)
            self.assertEqual(len(message.references), 1)
            self.assertEqual(sum(name == 'reference_upsert' for name, _ in events), 1)
            self.assertEqual(''.join(data['delta'] for name, data in events if name == 'block_delta'), expected)
            self.assertNotIn('references_json', expected)

    def test_unresolved_and_incomplete_citations_degrade_before_streaming(self):
        events = []
        stream = MessageStream(lambda name, data: events.append((name, data)), model='fake')
        for character in '证据 [[cite:made_up]] / [[cite:]] / [[cite:unfinished':
            stream.append(character)
        message = stream.finish('failed', duration_ms=1)
        self.assertEqual(message.blocks[0].content, '证据 [引用不可用] / [引用不可用] / [引用不完整]')
        self.assertTrue(message.metadata['invalid_citations'])
        self.assertNotIn('made_up', ''.join(data['delta'] for name, data in events if name == 'block_delta'))

    def test_reference_detail_upserts_without_replacing_identity(self):
        stream = MessageStream(lambda *_: None, model='fake')
        first = source_reference(type='paper', title='Paper', entity_id='p1')
        detailed = source_reference(type='paper', title='Paper', entity_id='p1', doi='10.1/example',
                                    authors=['Ada'], year=2026, url='https://example.test/paper')
        same_doi = source_reference(type='paper', title='Paper', doi='https://doi.org/10.1/EXAMPLE')
        stream.register_candidates([first, detailed, same_doi])
        stream.append(f'结果 [[cite:{first.id}]] [[cite:{detailed.id}]] [[cite:{same_doi.id}]]')
        message = stream.finish('done', duration_ms=1)
        self.assertEqual(len(message.references), 1)
        self.assertEqual(message.blocks[0].content.count(f'[[cite:{message.references[0].id}]]'), 3)
        self.assertEqual(message.references[0].authors, ['Ada'])


class RuntimeMessageTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_sources_multiple_blocks_replay_and_worker_report(self):
        ref = source_reference(type='paper', title='Paper', entity_id='p1', authors=['Ada'], year=2026)

        @tool(name='search', description='test')
        async def search():
            return ToolOutput(content='{"results": ["Paper"]}', references=(ref, ref))

        provider = FakeProvider([
            [ReasoningDelta('思考'), TextDelta('先检索。'), ToolCallEvent(ToolCall('c1', 'search', {})),
             Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'## 结果\n结论 [[cite:{ref.id}]]'), Finish(StopReason.STOP)],
        ])
        events = []
        result = await AgentRuntime(provider=provider, tools=[search], model='fake').run('q', on_event=events.append)
        self.assertEqual(result.message.status, 'done')
        self.assertEqual([block.content for block in result.message.blocks],
                         ['先检索。', f'## 结果\n结论 [[cite:{ref.id}]]'])
        self.assertEqual(len(result.message.references), 1)
        self.assertEqual([event.seq for event in events], list(range(1, len(events) + 1)))
        self.assertEqual(replay(events), result.message)
        self.assertEqual(replay(events + events), result.message)
        tool_content = next(item['content'] for item in provider.requests[1].messages if item['role'] == 'tool')
        self.assertEqual(json.loads(tool_content)['references'][0]['id'], ref.id)
        self.assertNotIn('references_json', result.final_text)
        self.assertNotIn('references_json', ''.join(event.data.get('text', '') for event in events if event.name == 'delta'))
        self.assertTrue(any(event.name == 'delta' and 'reasoning' in event.data for event in events))
        payload = report_payload({'task_id': 't1', 'run_id': 'r1'}, result)
        self.assertEqual(AIMessage.model_validate(payload['result']['message']), result.message)
        self.assertEqual(payload['result']['final_text'], result.final_text)
        durable_tool = next(item for item in result.messages if isinstance(item, ToolResultMessage))
        self.assertEqual(message_from_dict(message_to_dict(durable_tool)), durable_tool)

    async def test_error_and_stop_keep_short_unflushed_content(self):
        for ending, expected in ((ValueError('broken stream'), 'failed'),
                                 (Finish(StopReason.STOP), 'done')):
            with self.subTest(expected=expected):
                events = []
                result = await AgentRuntime(provider=FakeProvider([[TextDelta('部分'), ending]])).run(
                    'q', on_event=events.append)
                self.assertEqual(result.message.status, expected)
                self.assertEqual(result.message.blocks[0].content, '部分')
                self.assertEqual(replay(events), result.message)

        stop = asyncio.Event()
        events = []

        def observe(event):
            events.append(event)
            if event.name == 'block_delta':
                stop.set()

        result = await AgentRuntime(provider=FakeProvider([[TextDelta('保留'), TextDelta('跳过')]])).run(
            'q', stop=stop, on_event=observe)
        self.assertEqual(result.message.status, 'stopped')
        self.assertEqual(replay(events).blocks[0].content, '保留')

    async def test_external_cancellation_emits_terminal_message_then_propagates(self):
        events = []
        ready = asyncio.Event()

        def observe(event):
            events.append(event)
            if event.name == 'block_delta':
                ready.set()

        task = asyncio.create_task(AgentRuntime(provider=FakeProvider([[TextDelta('保留'), HANG]])).run(
            'q', on_event=observe))
        await asyncio.wait_for(ready.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(replay(events).status, 'stopped')
        self.assertEqual(replay(events).blocks[0].content, '保留')

    async def test_timeout_closes_partial_block_before_grace_turn(self):
        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta('超时前'), HANG], [TextDelta('收尾'), Finish(StopReason.STOP)],
        ]), deadline_s=0.02).run('q', on_event=events.append)
        self.assertEqual(result.message.status, 'timeout')
        self.assertEqual([block.content for block in result.message.blocks], ['超时前', '收尾'])
        self.assertEqual(replay(events), result.message)

    async def test_cancellation_during_grace_turn_seals_message(self):
        for user_stop in (False, True):
            with self.subTest(user_stop=user_stop):
                events = []
                ready, stop = asyncio.Event(), asyncio.Event()

                def observe(event):
                    events.append(event)
                    if event.name == 'block_delta':
                        ready.set()

                runtime = AgentRuntime(provider=FakeProvider([
                    [HANG], [TextDelta('收尾内容'), HANG],
                ]), deadline_s=0.02)
                task = asyncio.create_task(runtime.run('q', stop=stop, on_event=observe))
                await asyncio.wait_for(ready.wait(), 1)
                if user_stop:
                    stop.set()
                    result = await asyncio.wait_for(task, 1)
                    self.assertEqual(result.status, 'stopped')
                    self.assertEqual(replay(events), result.message)
                else:
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                self.assertEqual(replay(events).status, 'stopped')
                self.assertEqual(replay(events).blocks[0].content, '收尾内容')
                self.assertEqual(events[-1].name, 'run_end')

    async def test_question_and_empty_response_keep_existing_behavior(self):
        @tool(name='question', description='test')
        async def question():
            return ToolOutput(terminal={'kind': 'question', 'question': '请选择'})

        events = []
        result = await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('c1', 'question', {})), Finish(StopReason.TOOL_CALLS)],
        ]), tools=[question]).run('q', on_event=events.append)
        self.assertEqual(result.message.status, 'awaiting_input')
        self.assertEqual(result.question['question'], '请选择')
        self.assertEqual(replay(events).blocks, [])
        empty = await AgentRuntime(provider=FakeProvider([[Finish(StopReason.STOP)]])).run('q')
        self.assertEqual(empty.message.blocks, [])

    async def test_checkpoint_retains_presentation_sources_and_sequence(self):
        ref = source_reference(type='webpage', title='Source', url='https://example.test/')

        @tool(name='lookup', description='test')
        async def lookup():
            return ToolOutput(content='source', references=(ref,))

        class RecordingStore(InMemoryCheckpointStore):
            def __init__(self):
                super().__init__()
                self.saved = []

            async def save(self, checkpoint):
                self.saved.append(checkpoint)
                await super().save(checkpoint)

        store = RecordingStore()
        runtime = AgentRuntime(provider=FakeProvider([
            [TextDelta('先检索。'),
             ToolCallEvent(ToolCall('c1', 'lookup', {})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta('完成'), Finish(StopReason.STOP)],
        ]), tools=[lookup], checkpoint_store=store)
        await runtime.run('q')
        # The first checkpoint is a legal continuation boundary (ends with a tool result).
        checkpoint = store.saved[0]
        # Round trip also exercises backward-compatible optional checkpoint fields.
        checkpoint = Checkpoint.from_json(checkpoint.to_json())
        events = []
        resumed = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'续答 [[cite:{ref.id}]]'), Finish(StopReason.STOP)],
        ])).resume(checkpoint, on_event=events.append)
        self.assertEqual(resumed.message.id, checkpoint.presentation['id'])
        self.assertEqual(checkpoint.presentation['references'], [])
        self.assertEqual(resumed.message.references[0].id, ref.id)
        self.assertEqual(events[0].seq, checkpoint.event_seq + 1)
        self.assertEqual(replay(events), resumed.message)

    async def test_web_search_returns_evidence_without_selecting_message_references(self):
        search = web_search_tool()
        call = ToolCall('c1', 'web_search', {'query': 'q'})
        with patch('agent_app.capabilities.web_search.web_search', return_value=(
            [{'title': 'Real result', 'url': 'https://example.test/real', 'snippet': 'evidence'}], [],
        )):
            output = await search.execute(call, search.spec.params_model(query='q'))
        self.assertEqual(json.loads(output)[0]['title'], 'Real result')
        self.assertEqual(json.loads(output)[0]['url'], 'https://example.test/real')

    async def test_tool_results_do_not_automatically_become_references(self):
        ref = source_reference(type='paper', title='Unused tool result', entity_id='unused')

        @tool(name='search', description='test')
        async def search():
            return ToolOutput(content='candidate', references=(ref,))

        result = await AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('c1', 'search', {})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta('一般性回答。'), Finish(StopReason.STOP)],
        ]), tools=[search]).run('q')
        self.assertEqual(result.message.references, [])

    async def test_model_can_select_a_source_from_legacy_history(self):
        historical = ToolResultMessage('old', 'read_paper', '{"title":"Historical PDF","url":"https://example.test/paper","pdf":true}')
        ref = source_reference(type='paper', title='Historical PDF', url='https://example.test/paper')
        result = await AgentRuntime(provider=FakeProvider([
            [TextDelta(f'历史证据 [[cite:{ref.id}]]'),
             Finish(StopReason.STOP)],
        ]), tools=[read_paper_tool()]).run('q', history=[historical])
        self.assertEqual(result.message.references[0].title, 'Historical PDF')

    async def test_invalid_tool_source_is_an_error_result_not_a_fabricated_reference(self):
        @tool(name='broken_source', description='test')
        async def broken_source():
            return ToolOutput(content='evidence', references=({'title': 'missing required fields'},))

        runtime = AgentRuntime(provider=FakeProvider([
            [ToolCallEvent(ToolCall('c1', 'broken_source', {})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta('证据不足。'), Finish(StopReason.STOP)],
        ]), tools=[broken_source])
        result = await runtime.run('q')
        self.assertEqual(result.message.references, [])
        error = next(item for item in result.messages if isinstance(item, ToolResultMessage))
        self.assertTrue(error.is_error)
        self.assertEqual(result.message.status, 'done')


class ImageAndFileBlockAssemblyTests(unittest.IsolatedAsyncioTestCase):
    async def test_message_stream_and_runtime_emit_image_and_file_blocks(self):
        import tempfile
        from pathlib import Path
        from agent_contracts.messages import FileBlock, ImageBlock
        from agent_app.capabilities.chart_tools import chart_tool
        from agent_app.extensions.workspace import Workspace, build_workspace_tools

        with tempfile.TemporaryDirectory() as tmp:
            ws_root = Path(tmp)
            chart = chart_tool(workspace_root=ws_root, session_id='sess_1')
            ws_tools = {t.spec.name: t for t in build_workspace_tools(Workspace(ws_root), allow_shell=False, session_id='sess_1')}
            write = ws_tools['write_file']

            provider = FakeProvider([
                [ToolCallEvent(ToolCall('c1', 'draw_chart', {
                    'kind': 'bar', 'title': 'Trend', 'labels': ['A', 'B'], 'values': [1, 2],
                })), Finish(StopReason.TOOL_CALLS)],
                [ToolCallEvent(ToolCall('c2', 'write_file', {
                    'path': 'out/summary.csv', 'content': 'a,b\n1,2\n',
                })), Finish(StopReason.TOOL_CALLS)],
                [TextDelta(model_output('图表与文件已生成。')), Finish(StopReason.STOP)],
            ])
            events = []
            result = await AgentRuntime(provider=provider, tools=[chart, write], model='fake').run(
                'q', on_event=events.append,
            )
            self.assertEqual(result.message.status, 'done')
            image_blocks = [b for b in result.message.blocks if isinstance(b, ImageBlock)]
            file_blocks = [b for b in result.message.blocks if isinstance(b, FileBlock)]
            self.assertEqual(len(image_blocks), 1)
            self.assertTrue(image_blocks[0].url.startswith('/api/v2/agent/assets/sess_1/images/'))
            self.assertEqual(len(file_blocks), 1)
            self.assertEqual(file_blocks[0].filename, 'summary.csv')
            self.assertEqual(file_blocks[0].mime_type, 'text/csv')
            self.assertIn('/api/v2/agent/session/sess_1/file?path=out%2Fsummary.csv&download=true', file_blocks[0].url)
            self.assertEqual(replay(events), result.message)

    async def test_image_block_reference_is_registered_and_emitted(self):
        from agent_contracts.messages import ImageBlock

        ref = source_reference(type='webpage', title='Source Page', url='https://example.test/fig')
        img = ImageBlock(id='img_1', url='/api/v2/agent/assets/s1/images/a.png', caption='Fig', reference_ids=[ref.id])

        @tool(name='fake_img', description='test')
        async def fake_img():
            return ToolOutput(content='ok', blocks=(img,), references=(ref,))

        events = []
        result = await AgentRuntime(
            provider=FakeProvider([
                [ToolCallEvent(ToolCall('c1', 'fake_img', {})), Finish(StopReason.TOOL_CALLS)],
                [TextDelta(model_output('见上图。')), Finish(StopReason.STOP)],
            ]),
            tools=[fake_img],
        ).run('q', on_event=events.append)
        self.assertEqual(len(result.message.references), 1)
        self.assertEqual(result.message.references[0].url, 'https://example.test/fig')
        self.assertTrue(any(e.name == 'reference_upsert' for e in events))
        self.assertEqual(replay(events), result.message)

    def test_snapshot_resume_supports_image_and_file_blocks(self):
        from agent_contracts.messages import FileBlock, ImageBlock, MarkdownBlock

        ref = source_reference(type='webpage', title='Source Page', url='https://example.test/fig')
        snapshot = AIMessage(
            id='msg_resume',
            created_at=1.0,
            blocks=[
                MarkdownBlock(id='b_md', content='正文'),
                ImageBlock(id='b_img', url='/api/v2/agent/assets/s1/images/a.png', reference_ids=[ref.id]),
                FileBlock(id='b_file', filename='report.md',
                          url='/api/v2/agent/session/s1/file?path=report.md&download=true',
                          mime_type='text/markdown'),
            ],
            references=[ref],
        )
        stream = MessageStream(lambda *_: None, model='fake', snapshot=snapshot)
        finished = stream.finish('done', duration_ms=10)
        self.assertEqual(len(finished.blocks), 3)
        self.assertEqual(finished.references, [ref])
