"""Exa Mock HTTP -> cache -> same-model vision -> optional ImageBlock, offline."""
import asyncio
import base64
from copy import deepcopy
from dataclasses import replace
import io
import json
from unittest.mock import Mock, patch

import httpx
import pytest
from PIL import Image

from agent_contracts import validate_history
from agent_contracts.messages import AIMessage, ImageBlock, MarkdownBlock
from agent_app import AgentRuntime, Finish, StopReason, TextDelta, ToolCall, ToolCallEvent, ToolResultMessage, message_to_dict, message_from_dict
from agent_app.capabilities.chart_tools import image_search_tool
from agent_app.capabilities.image_resources import image_mime, read_candidate_image
from agent_app.execution.block_candidates import BlockCandidateRegistry
from agent_app.execution.memory import Checkpoint, InMemoryCheckpointStore
from agent_app.execution.provider import ModelRequest
from agent_app.execution.tools import ToolRegistry
from agent_app.integrations.llm.agent_stream import OpenAICompatProvider
from agent_app.integrations.llm.resolver import load_registry
from tests.unit.test_agent import FakeProvider
from tests.unit.test_message_blocks import replay


def png(color):
    buffer = io.BytesIO()
    Image.new('RGB', (96, 96), color).save(buffer, format='PNG')
    return buffer.getvalue()


class VisualProvider(FakeProvider):
    def supports_image_input(self, model):
        return True


@pytest.fixture
def setup_images(tmp_path, monkeypatch):
    monkeypatch.setenv('EXA_API_KEY', 'test-key')
    requests = []
    data = {'/one.png': png('red'), '/two.png': png('blue')}

    def handler(request):
        requests.append(request)
        if request.method == 'POST':
            return httpx.Response(200, json={'results': [{
                'title': 'Same page title', 'url': 'https://example.test/source',
                'extras': {'imageLinks': ['https://203.0.113.10/one.png', 'https://203.0.113.10/two.png']},
            }]})
        return httpx.Response(200, headers={'content-type': 'image/png'}, content=data[request.url.path])

    tool = image_search_tool(workspace_root=tmp_path, session_id='session_images', transport=httpx.MockTransport(handler))
    return tool, requests, data


def search(tool):
    return asyncio.run(ToolRegistry([tool]).dispatch(ToolCall('search', 'image_search', {'query': 'diagram', 'limit': 2})))


def history(result):
    return [ToolResultMessage(result.call_id, result.name, result.content,
                              references=result.references, block_candidates=result.block_candidates)]


def observed_ids(request):
    parts = request.messages[-1]['content']
    return [json.loads(part['text'])['candidate_id'] for part in parts
            if part['type'] == 'text' and part['text'].startswith('{')]


@pytest.mark.parametrize('selected', [0, 1, 2])
def test_same_model_sees_images_and_selects_none_one_or_more(setup_images, selected):
    tool, requests, data = setup_images
    seed = search(tool)
    entries = seed.block_candidates
    requests.clear()
    assert len({entry.id for entry in entries}) == 2  # Same page/title, different pictures.
    assert seed.blocks == ()
    build = Mock(side_effect=tool.spec.block_adapter.build)
    tool.spec = replace(tool.spec, block_adapter=replace(tool.spec.block_adapter, build=build))
    body = '前文' + ''.join(f'[[block:{entry.id}]]继续' for entry in entries[:selected]) + '后文'
    provider = VisualProvider([
        [ToolCallEvent(ToolCall('s', 'image_search', {'query': 'diagram', 'limit': 2})), Finish(StopReason.TOOL_CALLS)],
        [*[TextDelta(char) for char in body], Finish(StopReason.STOP)],
    ])
    events = []
    result = asyncio.run(AgentRuntime(provider=provider, tools=[tool], model='same-model').run('q', on_event=events.append))
    assert result.status == 'done', result.error
    assert len(provider.requests) == 2
    assert all(request.model == 'same-model' for request in provider.requests)
    assert provider.requests[1].messages[-2]['role'] == 'tool'
    assert observed_ids(provider.requests[1]) == [entry.id for entry in entries]
    assert len(requests) == 3  # One Exa call, two downloads; no extra model/tool loop.
    parts = provider.requests[1].messages[-1]['content']
    labels = [json.loads(part['text']) for part in parts if part['type'] == 'text' and part['text'].startswith('{')]
    previews = [part['image_url']['url'] for part in parts if part['type'] == 'image_url']
    assert [label['candidate_id'] for label in labels] == [entry.id for entry in entries]
    for index, url in enumerate(previews):
        with Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1]))) as image:
            red, green, blue = image.getpixel((20, 20))
            assert (red > blue) if index == 0 else (blue > red)
    cards = [block for block in result.message.blocks if isinstance(block, ImageBlock)]
    assert len(cards) == selected
    assert build.call_count == selected
    assert [block.type for block in result.message.blocks] == ['markdown'] + ['image', 'markdown'] * selected
    assert len(result.message.references) == (1 if selected else 0)
    if cards:
        assert all(card.reference_ids == [result.message.references[0].id] for card in cards)
        upsert = next(i for i, event in enumerate(events) if event.name == 'reference_upsert')
        start = next(i for i, event in enumerate(events) if event.name == 'block_start' and event.data['block']['type'] == 'image')
        assert upsert < start
    durable = next(message for message in result.messages if isinstance(message, ToolResultMessage))
    validate_history([message_to_dict(durable)])
    assert message_from_dict(message_to_dict(durable)) == durable
    assert 'data:image/' not in json.dumps([message_to_dict(message) for message in result.messages])
    assert 'resource_path' not in json.dumps(provider.requests[1].messages)
    assert replay(events + events) == result.message
    assert AIMessage.model_validate_json(result.message.model_dump_json()) == result.message


@pytest.mark.parametrize('damage', ['missing', 'changed', 'escape', 'wrong_session', 'unsupported'])
def test_unseen_or_unreadable_images_cannot_be_selected(setup_images, tmp_path, damage):
    tool, requests, _ = setup_images
    seed = search(tool)
    entry = seed.block_candidates[0]
    if damage == 'missing':
        (tmp_path / entry.data['resource_path']).unlink()
    elif damage == 'changed':
        (tmp_path / entry.data['resource_path']).write_bytes(png('green'))
    elif damage == 'escape':
        entry = entry.model_copy(update={'data': {**entry.data, 'resource_path': '../outside.png'}})
    elif damage == 'wrong_session':
        entry = entry.model_copy(update={'data': {**entry.data, 'image_url': entry.data['image_url'].replace('session_images', 'other')}})
    seed = replace(seed, block_candidates=(entry,))
    provider_type = FakeProvider if damage == 'unsupported' else VisualProvider
    provider = provider_type([[TextDelta(f'前[[block:{entry.id}]]后'), Finish(StopReason.STOP)]])
    result = asyncio.run(AgentRuntime(provider=provider, tools=[tool]).run('q', history=history(seed)))
    assert result.status == 'done'
    assert result.final_text == '前[卡片不可用]后'
    assert result.message.references == []
    assert all(isinstance(block, MarkdownBlock) for block in result.message.blocks)
    assert not any(part['type'] == 'image_url' for part in provider.requests[0].messages[-1]['content'])
    assert len(requests) == 3


def test_observation_budget_and_tampered_paths_do_not_leak_data(setup_images, tmp_path):
    tool, _, _ = setup_images
    seed = search(tool)
    registry = BlockCandidateRegistry([tool.spec.block_adapter], seed.block_candidates)
    content = registry.model_observations(supported=True, max_chars=8_000)
    assert len(json.dumps(content, ensure_ascii=False)) <= 8_000
    assert len(registry.observed) == 2
    content = registry.model_observations(supported=True, max_chars=800)
    assert len(json.dumps(content, ensure_ascii=False)) <= 800
    assert not registry.observed
    assert registry.build(seed.block_candidates[0].id) is None
    raw = deepcopy(seed.block_candidates[0].data)
    raw['resource_path'] = str(tmp_path / raw['resource_path'])
    with pytest.raises(ValueError):
        read_candidate_image(tmp_path, raw)
    with pytest.raises(ValueError):
        image_mime(b'<html>not an image</html>')
    with patch('agent_app.capabilities.image_resources.MAX_IMAGE_PIXELS', 10), pytest.raises(ValueError):
        image_mime(png('red'))


def test_checkpoint_compaction_and_history_restore_re_read_cache_without_network(setup_images):
    tool, requests, _ = setup_images
    seed = search(tool)
    entries = seed.block_candidates
    store = InMemoryCheckpointStore()

    async def run():
        first = await AgentRuntime(provider=VisualProvider([
            [TextDelta(f'[[block:{entries[0].id}]]'), Finish(StopReason.STOP)],
        ]), tools=[tool], checkpoint_store=store).run('q', history=history(seed), run_id='image-checkpoint')
        checkpoint = Checkpoint.from_json((await store.load('image-checkpoint')).to_json())
        assert 'data:image/' not in checkpoint.to_json()
        assert [item['data'] for item in checkpoint.block_candidates] == [entry.data for entry in entries]
        checkpoint.messages = [{'kind': 'user', 'text': '压缩后的历史'}]
        provider = VisualProvider([[TextDelta(f'[[block:{entries[0].id}]]继续[[block:{entries[1].id}]]后文'), Finish(StopReason.STOP)]])
        resumed = await AgentRuntime(provider=provider, tools=[tool]).resume(checkpoint)
        assert observed_ids(provider.requests[0]) == [entry.id for entry in entries]
        assert [block.id for block in resumed.message.blocks if isinstance(block, ImageBlock)] == ['block_' + entry.id for entry in entries]
        assert resumed.message.blocks[0] == first.message.blocks[0]
        assert resumed.message.blocks[-1].content == '后文'
        assert len(resumed.message.references) == 1
    asyncio.run(run())
    assert len(requests) == 3


def test_provider_keeps_visual_content_and_only_verified_routes_enable_it(monkeypatch):
    monkeypatch.setenv('OPENLUX_API_KEY', 'mock-key')
    registry = load_registry()
    provider = OpenAICompatProvider(registry=registry)
    for name in ('deepseek-v4.1-flash', 'qwen3.8-flash', 'glm-5.3-flash', 'kimi-k2.6'):
        assert provider.supports_image_input('openlux/' + name)
    assert not registry.models['autodl/Qwen3.5-397B-A17B'].capabilities.image_input
    parts = [{'type': 'text', 'text': 'candidate image'},
             {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(png('red')).decode()}}]
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text=
                             'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":1}}\n\ndata: [DONE]\n\n')

    async def run():
        instance = OpenAICompatProvider(registry=registry, transport=httpx.MockTransport(handler))
        return [event async for event in instance.stream(ModelRequest('openlux/deepseek-v4.1-flash', [{'role': 'user', 'content': parts}]))]
    assert asyncio.run(run())
    assert payloads[0]['messages'][0]['content'] == parts
