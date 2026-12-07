"""Image response compatibility and tool caching with mock HTTP only."""
import asyncio
import json
import io
from unittest.mock import AsyncMock

import httpx
import pytest
from PIL import Image

from agent_app.capabilities import chart_tools
from agent_app.execution.tools import ToolOutput
from agent_app.execution.types import ToolCall
from agent_app.integrations.web_search.exa_images import _images


def test_image_fields_normalize_strings_objects_and_remove_duplicates():
    image = 'https://203.0.113.10/diagram.png'
    other = 'https://203.0.113.10/other.png'
    representative = 'https://203.0.113.10/representative.png'
    result = _images({'results': [
        {'title': 'Diagram', 'url': 'https://example.test/source',
         'extras': {'richImageLinks': [{'url': image, 'alt': 'Diagram'}], 'imageLinks': [image, other]},
         'richImageLinks': [{'url': image}], 'imageLinks': [image], 'image': representative},
        {'url': 'https://example.test/duplicate', 'image': image},
    ]})
    assert [item['imageUrl'] for item in result] == [image, other, representative]
    assert all(item['sourceUrl'] == 'https://example.test/source' for item in result)


def test_legacy_fields_and_representative_image_work_without_extras():
    result = _images({'results': [
        {'url': 'https://example.test/a', 'image': 'https://203.0.113.10/a.png'},
        {'url': 'https://example.test/b', 'richImageLinks': ['https://203.0.113.10/b.png'],
         'imageLinks': [{'url': 'https://203.0.113.10/c.png'}]},
    ]})
    assert len(result) == 3


def test_invalid_entries_are_ignored_without_losing_valid_images():
    result = _images({'results': [None, {'extras': 'invalid', 'imageLinks': [
        None, {}, 'javascript:alert(1)', 'file:///private.png', 'http://', 'http://[broken',
        ' https://203.0.113.10/good.png ',
    ]}]})
    assert [item['imageUrl'] for item in result] == ['https://203.0.113.10/good.png']
    with pytest.raises(ValueError):
        _images({'results': 'invalid'})


def test_real_adapter_payload_and_tool_cache_with_mock_http(tmp_path, monkeypatch):
    monkeypatch.setenv('EXA_API_KEY', 'mock-key')
    requests = []
    buffer = io.BytesIO()
    Image.new('RGB', (32, 32), 'red').save(buffer, format='PNG')
    png = buffer.getvalue()

    def handler(request):
        requests.append(request)
        if request.method == 'POST':
            payload = json.loads(request.content)
            assert payload == {'query': 'diagram', 'type': 'neural', 'numResults': 5,
                               'contents': {'extras': {'imageLinks': 5, 'richImageLinks': 5}}}
            return httpx.Response(200, json={'results': [{
                'title': 'Diagram', 'url': 'https://example.test/source',
                'extras': {'imageLinks': ['https://203.0.113.10/one.png', 'https://203.0.113.10/two.png']},
            }]})
        assert request.headers['user-agent'].startswith('ShenZhiResearchOS/')
        return httpx.Response(200, headers={'content-type': 'image/png'}, content=png)

    tool = chart_tools.image_search_tool(workspace_root=tmp_path, session_id='mock',
                                        transport=httpx.MockTransport(handler))
    call = ToolCall('images', 'image_search', {'query': 'diagram', 'limit': 2})
    output = asyncio.run(tool.execute(call, tool.spec.params_model.model_validate(call.arguments)))
    body = json.loads(output.content)
    assert output.blocks == ()
    assert len(output.block_candidates) == 2
    assert len(body['images']) == 2
    assert len(requests) == 3
    assert len(list((tmp_path / 'images').iterdir())) == 2
    assert all(path.read_bytes() == png for path in (tmp_path / 'images').iterdir())
    assert all(image['source_url'] == 'https://example.test/source' for image in body['images'])
    assert 'markdown' not in body
    assert all(candidate.data['media_type'] == 'image/png' for candidate in output.block_candidates)
    assert all((tmp_path / candidate.data['resource_path']).read_bytes() == png for candidate in output.block_candidates)


@pytest.mark.parametrize('images,reason', [([], 'no_image_links'), ([{
    'title': 'Diagram', 'imageUrl': 'https://203.0.113.10/missing.png', 'sourceUrl': 'https://example.test/source',
}], 'image_download_or_cache_failed')])
def test_search_empty_and_download_failure_are_distinct(tmp_path, monkeypatch, images, reason):
    monkeypatch.setattr(chart_tools, 'search_images', AsyncMock(return_value=images))
    monkeypatch.setattr(chart_tools, 'fetch_image', lambda *_args, **_kwargs: None)
    tool = chart_tools.image_search_tool(workspace_root=tmp_path)
    call = ToolCall('images', 'image_search', {'query': 'diagram', 'limit': 2})
    output = asyncio.run(tool.execute(call, tool.spec.params_model.model_validate(call.arguments)))
    assert isinstance(output, ToolOutput)
    body = json.loads(output.content)
    assert body['reason'] == reason
    assert body['candidate_count'] == len(images)
    assert body['images'] == [] and body['markdown'] == ''
