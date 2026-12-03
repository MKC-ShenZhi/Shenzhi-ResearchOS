"""Actual HTTP, Backend validation/SSE/history and a small real-browser smoke test.

Run: uv run --project apps/backend python -m unittest discover -s tests/e2e/agent-message-blocks -v
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time
import unittest

import httpx
from websockets.sync.client import connect

from fixtures import Stack, free_port
from mock_agent import ASSET, message_fixture


def sse_events(text):
    events = []
    for chunk in text.split('\n\n'):
        fields = dict(line.split(': ', 1) for line in chunk.splitlines() if ': ' in line)
        if 'event' in fields and 'data' in fields:
            events.append((fields.get('id'), fields['event'], json.loads(fields['data'])))
    return events


class Browser:
    """Minimal CDP client using existing uvicorn[standard] websockets dependency."""

    def __init__(self, directory):
        self.directory = directory
        self.process = None
        self.connection = None
        self.sequence = 0

    def __enter__(self):
        executable = os.getenv('E2E_BROWSER_PATH')
        if not executable:
            executable = str(Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)'))
                             / 'Microsoft/Edge/Application/msedge.exe')
        if not Path(executable).is_file():
            raise RuntimeError('Set E2E_BROWSER_PATH to a Chromium/Edge executable')
        port = free_port()
        self.process = subprocess.Popen([executable, '--headless', '--disable-gpu', '--no-first-run',
            '--no-default-browser-check', '--remote-debugging-address=127.0.0.1',
            f'--remote-debugging-port={port}', f'--user-data-dir={self.directory / "browser-profile"}',
            'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                targets = httpx.get(f'http://127.0.0.1:{port}/json/list', trust_env=False).json()
                target = next(item for item in targets if item['type'] == 'page')
                self.connection_context = connect(target['webSocketDebuggerUrl'], open_timeout=10, proxy=None)
                self.connection = self.connection_context.__enter__()
                self.command('Page.enable')
                return self
            except (httpx.HTTPError, StopIteration):
                time.sleep(0.2)
        self.__exit__(None, None, None)
        raise RuntimeError('Could not connect to isolated test browser')

    def command(self, method, params=None):
        self.sequence += 1
        self.connection.send(json.dumps({'id': self.sequence, 'method': method, 'params': params or {}}))
        while True:
            message = json.loads(self.connection.recv(timeout=30))
            if message.get('id') == self.sequence:
                if 'error' in message:
                    raise RuntimeError(message['error'])
                return message.get('result', {})

    def evaluate(self, expression):
        result = self.command('Runtime.evaluate', {'expression': expression, 'returnByValue': True, 'awaitPromise': True})
        if result.get('exceptionDetails'):
            raise RuntimeError(result['exceptionDetails'].get('text'))
        return result['result'].get('value')

    def wait(self, expression, timeout=120):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if self.evaluate(f'Boolean({expression})'):
                    return
            except RuntimeError:
                pass  # Navigation can replace the JS context.
            time.sleep(0.2)
        raise AssertionError(f'Browser did not receive/render expected data: {self.evaluate("document.body.innerText")[-1400:]}')

    def __exit__(self, *_):
        if self.connection:
            self.connection_context.__exit__(None, None, None)
        if self.process and self.process.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'], capture_output=True)
            else:
                self.process.terminate()
            self.process.wait(timeout=10)


class ImageMessageE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = Stack()
        cls.stack.__enter__()
        cls.addClassCleanup(cls.stack.__exit__, None, None, None)
        cls.client = httpx.Client(base_url=cls.stack.backend, timeout=30, trust_env=False)
        cls.addClassCleanup(cls.client.close)
        print(f'\nE2E service logs: {cls.stack.logs}', flush=True)

    def fresh(self, case):
        response = self.client.post('/__e2e__/cases/' + case)
        response.raise_for_status()
        return response.json()

    def stream(self, session_id):
        response = self.client.get(f'/api/v2/agent/sessions/{session_id}/run/stream')
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('text/event-stream', response.headers['content-type'])
        return sse_events(response.text)

    def test_http_sse_and_history_keep_every_image_field(self):
        preview = self.client.get('/__e2e__/preview')
        self.assertEqual(preview.status_code, 200)
        self.assertIn(self.stack.web + '/agents?session=', preview.text)
        session = self.fresh('image')['session_id']
        expected = message_fixture('image', self.stack.agent)
        events = self.stream(session)
        starts = [data['block'] for _, name, data in events if name == 'block_start']
        self.assertEqual(starts[1], expected['blocks'][1])
        self.assertEqual(next(data['message'] for _, name, data in events if name == 'message_end'), expected)
        self.assertEqual(events[-1][1], 'result')
        self.assertEqual(events[-1][2]['message'], expected)
        history = self.client.get(f'/api/v2/agent/sessions/{session}').json()['data']
        self.assertEqual(history['turns'][0]['message'], expected)
        ids = [int(identifier) for identifier, _, _ in events]
        self.assertEqual(ids, sorted(set(ids)))
        replay = self.client.get(f'/api/v2/agent/sessions/{session}/run/stream', params={'after': 3})
        self.assertEqual(sse_events(replay.text), events[3:])
        image = httpx.get(expected['blocks'][1]['url'], trust_env=False)
        self.assertEqual(image.content, ASSET.read_bytes())
        self.assertIn('image/png', image.headers['content-type'])
        requests = httpx.get(self.stack.agent + '/__e2e__/requests', trust_env=False).json()
        self.assertGreater(requests['/internal/v2/runs/run_image/events'], 0)
        self.assertGreater(requests['/internal/v2/runs/run_image'], 0)

    def test_backend_rejects_invalid_image_snapshots(self):
        for case in ('unsafe_url', 'missing_reference', 'duplicate_block'):
            with self.subTest(case=case):
                session = self.fresh(case)['session_id']
                events = self.stream(session)
                self.assertEqual(events[-1][1], 'result')
                self.assertIsNone(events[-1][2]['message'])
                history = self.client.get(f'/api/v2/agent/sessions/{session}').json()['data']
                self.assertIsNone(history['turns'][0]['message'])

    def test_real_web_receives_image_citations_history_and_failure_placeholder(self):
        with Browser(self.stack.logs) as browser:
            session = self.fresh('image')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait("document.querySelector('figure img')?.naturalWidth > 0 && document.querySelector('figure figcaption a')")
            result = browser.evaluate('''(() => {
                const figure=document.querySelector('figure'), image=figure.querySelector('img');
                const caption=figure.querySelector('figcaption'), citation=caption.querySelector('a');
                return {alt:image.alt, caption:caption.innerText, number:citation.innerText,
                    target:!!document.getElementById(citation.hash.slice(1)),
                    bounded:image.width<=image.closest('article').clientWidth,
                    heightBounded:image.height<=Math.min(innerHeight*0.6,480)+1,
                    aspectPreserved:Math.abs(image.width/image.height-image.naturalWidth/image.naturalHeight)<0.01,
                    noInternalId:!document.querySelector('article').innerText.includes('image_transformer')};
            })()''')
            self.assertEqual(result['alt'], 'Transformer 编码器与解码器架构图')
            self.assertIn('Transformer 原论文 Figure 1', result['caption'])
            self.assertEqual(result['number'], '1')
            self.assertTrue(result['target'] and result['bounded'] and result['noInternalId'])
            self.assertTrue(result['heightBounded'] and result['aspectPreserved'])
            browser.evaluate("document.querySelector('figure button[aria-haspopup=dialog]').click()")
            browser.wait("document.querySelector('dialog[open] img')?.naturalWidth > 0")
            browser.evaluate("document.querySelector('button[aria-label=\"关闭图片预览\"]').click()")
            browser.wait("!document.querySelector('dialog[open]')")
            browser.evaluate("document.querySelector('figure figcaption a').click()")
            self.assertTrue(browser.evaluate("location.hash.includes('reference-1')"))
            browser.command('Page.reload')
            browser.wait("document.querySelector('figure img')?.naturalWidth > 0 && document.querySelector('figure figcaption a')")
            for case, condition in (
                ('no_caption', "document.querySelector('figure img')?.naturalWidth > 0 && !document.querySelector('figure figcaption')"),
                ('broken', "document.querySelector('figure [role=img]')?.innerText.includes('图片加载失败')"),
            ):
                preview = self.fresh(case)
                browser.command('Page.navigate', {'url': self.stack.web + preview['path']})
                browser.wait(condition)


if __name__ == '__main__':
    unittest.main()
