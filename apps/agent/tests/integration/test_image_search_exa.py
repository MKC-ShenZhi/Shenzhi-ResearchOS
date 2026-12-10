"""Real Exa + image downloads; select explicitly with ``-m integration``.

No Runtime, LLM, server, mock response or persistent workspace is involved.
HTTP wrappers only observe the real responses and downloaded bytes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from agent_app.capabilities import chart_tools
from agent_app.errors import BusinessError
from agent_app.execution.tools import ToolOutput
from agent_app.execution.types import ToolCall
from agent_app.integrations.web_search.exa_images import EXA_ENDPOINT


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.getenv('EXA_API_KEY', '').strip(), reason='EXA_API_KEY is not configured'),
]
QUERY = 'Transformer architecture diagram'
LIMIT = 2
SESSION = 'integration-exa-image-search'


def _http_url(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {'http', 'https'} and bool(parsed.hostname)
    except ValueError:
        return False


def test_image_search_exa_downloads_into_temporary_workspace(tmp_path, monkeypatch, record_property):
    report = {'exa_http_status': None, 'results': 0, 'image': 0, 'richImageLinks': 0, 'imageLinks': 0,
              'extras.richImageLinks': 0, 'extras.imageLinks': 0, 'raw_image_urls': 0, 'download_attempts': 0,
              'download_successes': 0}
    observed = {'body': None, 'downloads': []}
    real_post = httpx.AsyncClient.post
    real_fetch = chart_tools.fetch_image

    async def observe_exa(client, url, *args, **kwargs):
        response = await real_post(client, url, *args, **kwargs)
        if str(url) == EXA_ENDPOINT:
            payload = kwargs['json']
            assert payload['query'] == QUERY
            assert payload['numResults'] == max(LIMIT, 5)
            assert payload['contents']['extras'] == {'imageLinks': 5, 'richImageLinks': 5}
            report['exa_http_status'] = response.status_code
            try:
                observed['body'] = response.json()
            except ValueError:
                pass  # The actual adapter will report malformed JSON.
        return response

    def observe_download(url, **kwargs):
        downloaded = real_fetch(url, **kwargs)
        entry = {'url': url, 'size': 0, 'sha256': None, 'extension': None}
        if downloaded is not None:
            data, extension = downloaded
            entry.update(size=len(data), sha256=hashlib.sha256(data).hexdigest(), extension=extension)
        observed['downloads'].append(entry)
        return downloaded

    # Observe, never replace, the real Exa response and image-download result.
    monkeypatch.setattr(httpx.AsyncClient, 'post', observe_exa)
    monkeypatch.setattr(chart_tools, 'fetch_image', observe_download)
    tool = chart_tools.image_search_tool(workspace_root=tmp_path, session_id=SESSION)
    call = ToolCall('integration-image-search', 'image_search', {'query': QUERY, 'limit': LIMIT})
    args = tool.spec.params_model.model_validate(call.arguments)
    error = None
    setup_error = None
    output = None
    try:
        async def invoke():
            return await asyncio.wait_for(tool.execute(call, args), timeout=tool.spec.timeout_s)

        output = asyncio.run(invoke())
    except BusinessError as exc:
        error = str(exc).replace(os.environ['EXA_API_KEY'].strip(), '<redacted>')
    except ImportError as exc:
        setup_error = str(exc).replace(os.environ['EXA_API_KEY'].strip(), '<redacted>')
    finally:
        body = observed['body']
        results = body.get('results') if isinstance(body, dict) else None
        results = results if isinstance(results, list) else []
        report['results'] = len(results)
        for result in results:
            if not isinstance(result, dict):
                continue
            extras = result.get('extras')
            extras = extras if isinstance(extras, dict) else {}
            fields = {'richImageLinks': result.get('richImageLinks'), 'imageLinks': result.get('imageLinks'),
                      'extras.richImageLinks': extras.get('richImageLinks'), 'extras.imageLinks': extras.get('imageLinks'),
                      'image': [result['image']] if result.get('image') else []}
            for name, links in fields.items():
                links = links if isinstance(links, list) else []
                report[name] += len(links)
                report['raw_image_urls'] += sum(_http_url(link.get('url') if isinstance(link, dict) else link)
                                                for link in links)
        report['download_attempts'] = len(observed['downloads'])
        report['download_successes'] = sum(entry['size'] > 0 for entry in observed['downloads'])
        summary = json.dumps(report, ensure_ascii=False)
        record_property('exa_image_search', summary)
        print(f'Exa image_search diagnostics: {summary}')

    if setup_error:
        pytest.fail(f'EXA_CLIENT_SETUP_FAILED: {setup_error}; diagnostics={summary}', pytrace=False)
    if error:
        pytest.fail(f'EXA_REQUEST_FAILED: {error}; diagnostics={summary}', pytrace=False)
    assert report['exa_http_status'] == 200, f'EXA_RESPONSE_INVALID: {summary}'
    if report['raw_image_urls'] == 0:
        pytest.fail(f'NO_IMAGE_LINKS: Exa returned no HTTP(S) image URLs in image/richImageLinks/imageLinks; '
                    f'no image download was possible. diagnostics={summary}', pytrace=False)
    if report['download_attempts'] == 0:
        pytest.fail(f'IMAGE_LINK_NORMALIZATION_FAILED: Exa returned image URLs but the tool attempted no downloads; '
                    f'check response field shapes. diagnostics={summary}', pytrace=False)
    if report['download_successes'] == 0:
        pytest.fail(f'IMAGE_DOWNLOAD_FAILED: Exa returned image URLs but all attempted downloads were rejected or failed. '
                    f'diagnostics={summary}', pytrace=False)

    content = output.content if isinstance(output, ToolOutput) else output
    payload = json.loads(content)
    assert payload['provider'] == 'Exa'
    assert payload['query'] == QUERY
    assert 1 <= len(payload['images']) <= LIMIT
    assert report['download_attempts'] <= 20
    assert len(payload['images']) <= report['download_successes'], 'IMAGE_CACHE_FAILED: no valid image was cached'
    cached_files = list((tmp_path / chart_tools.IMAGE_DIR).iterdir())
    assert len(cached_files) == len(payload['images'])
    prefix = f'/api/v2/agent/assets/{SESSION}/images/'
    for image in payload['images']:
        image_url = image['image_url']
        assert image_url.startswith(prefix), 'image_url must use the local workspace asset endpoint'
        assert _http_url(image['source_url']), 'source_url must be a real HTTP(S) source page URL'
        name = image_url.removeprefix(prefix)
        assert name and Path(name).name == name
        cached = (tmp_path / chart_tools.IMAGE_DIR / name).resolve()
        assert cached.is_relative_to(tmp_path.resolve())
        assert cached.is_file() and 0 < cached.stat().st_size <= chart_tools.MAX_IMAGE_BYTES
        data = cached.read_bytes()
        downloaded = next((entry for entry in observed['downloads']
                           if entry['sha256'] == hashlib.sha256(data).hexdigest()), None)
        assert downloaded is not None, 'cached bytes differ from the actual downloaded image'
        assert cached.suffix in {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
        assert (data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff')
                or data.startswith((b'GIF87a', b'GIF89a'))
                or (data.startswith(b'RIFF') and data[8:12] == b'WEBP')), 'downloaded bytes are not a supported image'
    assert isinstance(output, ToolOutput)
    assert output.blocks == ()
    assert len(output.block_candidates) == len(payload['images'])
    assert 'markdown' not in payload
