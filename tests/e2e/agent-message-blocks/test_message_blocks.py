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
from urllib.parse import parse_qs, urlsplit

import httpx
from websockets.sync.client import connect

from fixtures import Stack, free_port
from mock_agent import ASSET, FILE_ASSETS, OWNER, PAPER_CARD, SCENARIOS, TOKEN, final_text_fixture, message_fixture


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
            details = result['exceptionDetails']
            raise RuntimeError(details.get('exception', {}).get('description') or details.get('text'))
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

    def test_scenario_titles_prompts_and_preview_cover_all_cases(self):
        cases = self.client.get('/__e2e__/cases').json()
        self.assertEqual(set(cases), set(SCENARIOS))
        preview = self.client.get('/__e2e__/preview').text
        self.assertEqual(len({item['title'] for item in SCENARIOS.values()}), len(SCENARIOS))
        for case, session_id in cases.items():
            with self.subTest(case=case):
                detail = self.client.get(f'/api/v2/agent/sessions/{session_id}').json()['data']
                self.assertEqual(detail['title'], SCENARIOS[case]['title'])
                self.assertEqual(detail['turns'][0]['user_content'], SCENARIOS[case]['prompt'])
                self.assertIn(SCENARIOS[case]['title'], preview)
                self.assertNotIn('Message Block mock', detail['title'])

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
        fallbacks = set()
        for case in ('unsafe_url', 'missing_reference', 'duplicate_block',
                     'paper_invalid_data', 'paper_missing_reference', 'paper_invalid_year'):
            with self.subTest(case=case):
                session = self.fresh(case)['session_id']
                events = self.stream(session)
                self.assertEqual(events[-1][1], 'result')
                self.assertIsNone(events[-1][2]['message'])
                text = events[-1][2]['final_text']
                self.assertEqual(text, final_text_fixture(case))
                self.assertNotIn('Mock 回复已完成', text)
                self.assertNotIn('[[cite:', text)
                fallbacks.add(text)
                history = self.client.get(f'/api/v2/agent/sessions/{session}').json()['data']
                self.assertIsNone(history['turns'][0]['message'])
                self.assertEqual(history['turns'][0]['assistant_content'], text)
        self.assertEqual(len(fallbacks), 6)

    def test_file_sse_history_download_and_access_checks(self):
        for case in ('file', 'file_unknown', 'file_missing'):
            with self.subTest(case=case):
                session = self.fresh(case)['session_id']
                expected = message_fixture(case, session_id=session)
                events = self.stream(session)
                self.assertEqual(events[-1][2]['message'], expected)
                if case == 'file':
                    self.assertEqual([item['id'] for item in expected['references']], ['paper_ref'])
                    self.assertEqual(len([name for _, name, _ in events if name == 'reference_upsert']), 1)
                self.assertEqual(next(data['message'] for _, name, data in events if name == 'message_end'), expected)
                history = self.client.get(f'/api/v2/agent/sessions/{session}').json()['data']
                self.assertEqual(history['turns'][0]['message'], expected)
                files = [block for block in expected['blocks'] if block['type'] == 'file']
                for block in files:
                    response = self.client.get(block['url'])
                    if case == 'file_missing':
                        self.assertEqual(response.status_code, 404)
                        continue
                    self.assertEqual(response.status_code, 200, response.text)
                    path = parse_qs(urlsplit(block['url']).query)['path'][0]
                    self.assertEqual(response.content, FILE_ASSETS[path][0].read_bytes())
                    self.assertEqual(response.headers['content-type'].split(';')[0], block['mime_type'])
                    self.assertIn('attachment', response.headers['content-disposition'])
                    self.assertEqual(response.headers['cache-control'], 'private, no-store')
                    self.assertEqual(response.headers['x-content-type-options'], 'nosniff')
                    self.assertIn('sandbox', response.headers['content-security-policy'])
                path = 'exports/Transformer架构对照表.csv'
                denied = self.client.get('/api/v2/agent/session/ses_not_owned/file', params={'path': path})
                self.assertEqual(denied.status_code, 404)
                escaped = self.client.get(f'/api/v2/agent/session/{session}/file', params={'path': '../secret'})
                self.assertEqual(escaped.status_code, 404)
                # The Mock implements the existing owner-scoped internal read API.
                internal = f'{self.stack.agent}/internal/v2/sessions/{session}/files'
                self.assertEqual(httpx.get(internal, params={'path': path, 'owner_id': OWNER}, trust_env=False).status_code, 401)
                self.assertEqual(httpx.get(internal, params={'path': path, 'owner_id': 'anon:other'},
                    headers={'Authorization': 'Bearer ' + TOKEN}, trust_env=False).status_code, 403)
        for case in ('file_unsafe_url', 'file_invalid_mime'):
            with self.subTest(case=case):
                events = self.stream(self.fresh(case)['session_id'])
                self.assertIsNone(events[-1][2]['message'])
                self.assertEqual(events[-1][2]['final_text'], final_text_fixture(case))

    def test_real_web_file_card_and_actual_download(self):
        selector = 'a[aria-label^="打开或下载文件："]'
        with Browser(self.stack.logs) as browser:
            downloads = self.stack.logs / 'downloads'
            downloads.mkdir(exist_ok=True)
            browser.command('Browser.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': str(downloads)})
            session = self.fresh('file')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait(f"document.querySelectorAll('{selector}').length === 2")
            cards = browser.evaluate(f"[...document.querySelectorAll('{selector}')].map(a=>({{text:a.innerText,href:a.getAttribute('href'),icon:!!a.querySelector('svg')}}))")
            self.assertIn('CSV 表格', cards[0]['text'])
            self.assertIn('Markdown 文档', cards[1]['text'])
            self.assertTrue(all(card['icon'] and card['href'].startswith('/api/v2/agent/session/') for card in cards))
            self.assertFalse(any('text/csv' in card['text'] or 'file_architecture_table' in card['text'] for card in cards))
            browser.wait("document.querySelectorAll('article sup a').length === 2")
            citations = browser.evaluate("[...document.querySelectorAll('article sup a')].map(a=>({number:a.innerText,href:a.href}))")
            self.assertEqual([item['number'] for item in citations], ['1', '1'])
            self.assertTrue(all(item['href'] == 'https://arxiv.org/abs/1706.03762' for item in citations))
            point = browser.evaluate(f"(() => {{ const card=document.querySelector('{selector}'); card.scrollIntoView({{block:'center'}}); const r=card.getBoundingClientRect(); return {{x:r.x+r.width/2,y:r.y+r.height/2}}; }})()")
            # A real input gesture is required for target=_blank/download links;
            # JS element.click() can be blocked by the browser's popup policy.
            for event_type in ('mousePressed', 'mouseReleased'):
                browser.command('Input.dispatchMouseEvent', {'type': event_type, **point, 'button': 'left', 'clickCount': 1})
            downloaded = downloads / 'Transformer架构对照表.csv'
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not downloaded.is_file():
                time.sleep(0.1)
            self.assertTrue(downloaded.is_file(), 'Clicking the actual card must save the file through BFF/Backend')
            self.assertEqual(downloaded.read_bytes(), FILE_ASSETS['exports/Transformer架构对照表.csv'][0].read_bytes())
            browser.command('Page.reload')
            browser.wait(f"document.querySelectorAll('{selector}').length === 2")
            preview = self.fresh('file_unknown')
            browser.command('Page.navigate', {'url': self.stack.web + preview['path']})
            browser.wait(f"document.querySelector('{selector}')")
            self.assertTrue(browser.evaluate(f"document.querySelector('{selector}').innerText.endsWith('文件')"))

    def test_real_web_receives_image_citations_history_and_failure_placeholder(self):
        with Browser(self.stack.logs) as browser:
            session = self.fresh('image')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait("document.querySelector('figure img')?.naturalWidth > 0 && document.querySelector('figure figcaption a')")
            result = browser.evaluate('''(() => {
                const figure=document.querySelector('figure'), image=figure.querySelector('img');
                const caption=figure.querySelector('figcaption'), citation=caption.querySelector('a');
                return {alt:image.alt, caption:caption.innerText, number:citation.innerText,
                    target:citation.href==='https://arxiv.org/abs/1706.03762',
                    bounded:image.width<=Math.min(image.closest('article').clientWidth,400)+1,
                    heightBounded:image.height<=(innerWidth>=640?280:240)+1,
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
            browser.evaluate("document.querySelector('button[aria-label^=\"查看消息来源\"]').click()")
            browser.wait("document.querySelector('aside[aria-label=\"消息来源详情\"]')")
            self.assertTrue(browser.evaluate("document.querySelector('aside[aria-label=\"消息来源详情\"]').innerText.includes('Attention Is All You Need')"))
            browser.evaluate("document.querySelector('button[aria-label=\"关闭来源面板\"]').click()")
            browser.command('Page.reload')
            browser.wait("document.querySelector('figure img')?.naturalWidth > 0 && document.querySelector('figure figcaption a')")
            for case, condition in (
                ('no_caption', "document.querySelector('figure img')?.naturalWidth > 0 && !document.querySelector('figure figcaption')"),
                ('broken', "document.querySelector('figure [role=img]')?.innerText.includes('图片加载失败')"),
            ):
                preview = self.fresh(case)
                browser.command('Page.navigate', {'url': self.stack.web + preview['path']})
                browser.wait(condition)

    def test_paper_http_sse_history_and_backend_validation(self):
        for case in ('paper', 'paper_empty'):
            with self.subTest(case=case):
                session = self.fresh(case)['session_id']
                expected = message_fixture(case)
                events = self.stream(session)
                self.assertEqual(next(data['message'] for _, name, data in events if name == 'message_end'), expected)
                self.assertEqual(events[-1][2]['message'], expected)
                history = self.client.get(f'/api/v2/agent/sessions/{session}').json()['data']
                self.assertEqual(history['turns'][0]['message'], expected)
                cards = [data['block'] for _, name, data in events
                         if name == 'block_start' and data['block']['type'] == 'knowledge_entity']
                self.assertEqual(cards, [next(block for block in expected['blocks'] if block['type'] == 'knowledge_entity')])

    def test_real_web_paper_card_citations_empty_history_and_detail_navigation(self):
        selector = 'section[aria-label="论文卡片"]'
        with Browser(self.stack.logs) as browser:
            session = self.fresh('paper')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait(f"document.querySelector('{selector} h3 sup a')")
            result = browser.evaluate('''(() => {
                const card=document.querySelector('section[aria-label="论文卡片"]');
                const citation=card.querySelector('h3 sup a');
                return {title:card.querySelector('h3 > a').innerText, number:citation.innerText,
                    target:citation.getAttribute('href'),
                    hrefs:[...card.querySelectorAll('a:not(sup a)')].map(a=>a.pathname),
                    metadata:card.querySelector('p').innerText,
                    clamp:getComputedStyle(card.querySelector('p.line-clamp-3')).webkitLineClamp,
                    hidden:!card.innerText.includes('paper:') && !card.innerText.includes('knowledge_paper')};
            })()''')
            self.assertEqual(result['title'], PAPER_CARD['title'])
            self.assertEqual(result['number'], '2')  # Markdown used intro_ref first.
            self.assertEqual(result['target'], result['hrefs'][0])
            self.assertEqual(len(set(result['hrefs'])), 1)
            self.assertIn('CoRL', result['metadata'])
            self.assertIn('2025', result['metadata'])
            self.assertEqual(result['clamp'], '3')
            self.assertTrue(result['hidden'])
            browser.evaluate("document.querySelector('button[aria-label^=\"查看消息来源\"]').click()")
            browser.wait("document.querySelector('aside[aria-label=\"消息来源详情\"]')")
            self.assertTrue(browser.evaluate("document.querySelector('aside[aria-label=\"消息来源详情\"]').innerText.includes('Fast Flow-based')"))
            browser.evaluate("document.querySelector('button[aria-label=\"关闭来源面板\"]').click()")
            browser.evaluate('window.__blockBeforeReload = true')
            browser.command('Page.reload')
            browser.wait(f"!window.__blockBeforeReload && document.querySelector('{selector} h3 sup a')?.innerText === '2'")
            # Navigate using the actual card entry, not a synthetic URL.
            browser.evaluate(f"[...document.querySelectorAll('{selector} a')].find(a=>a.innerText.includes('查看论文详情')).click()")
            browser.wait("location.pathname.startsWith('/papers/') && document.querySelector('h1')?.innerText.includes('Fast Flow-based')")
            self.assertEqual(browser.evaluate('decodeURIComponent(location.pathname.slice(8))'), PAPER_CARD['entity_id'])
            calls = httpx.get(self.stack.agent + '/__e2e__/requests', trust_env=False).json()
            self.assertGreater(calls.get('/api/kg/paper', 0), 0)
            session = self.fresh('paper_empty')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait(f"document.querySelector('{selector} h3 > a')")
            self.assertFalse(browser.evaluate(f"document.querySelector('{selector} p, {selector} sup') !== null"))
            browser.evaluate(f"document.querySelector('{selector} h3 > a').click()")
            browser.wait("location.pathname.startsWith('/papers/') && document.querySelector('h1')?.innerText.includes('Fast Flow-based')")

    def test_real_web_reference_hover_summary_panel_and_direct_navigation(self):
        with Browser(self.stack.logs) as browser:
            browser.command('Emulation.setDeviceMetricsOverride', {'width': 1440, 'height': 950, 'deviceScaleFactor': 1, 'mobile': False})
            session = self.fresh('references')
            browser.command('Page.navigate', {'url': self.stack.web + session['path']})
            browser.wait("document.querySelectorAll('article sup a').length === 4")
            links = browser.evaluate("[...document.querySelectorAll('article sup a')].map(a=>({number:a.innerText,href:a.getAttribute('href'),target:a.target}))")
            self.assertEqual([item['number'] for item in links], ['1', '2', '3', '1'])
            self.assertTrue(links[0]['href'].startswith('/papers/'))
            self.assertEqual(links[1]['href'], self.stack.agent + '/__e2e__/paper-source')
            self.assertEqual(links[2]['target'], '_blank')
            self.assertFalse(browser.evaluate("!!document.querySelector('article section[aria-label=\"参考来源\"]')"))
            point = browser.evaluate("(() => {const a=document.querySelector('article sup a');a.scrollIntoView({block:'center'});const r=a.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()")
            browser.command('Input.dispatchMouseEvent', {'type': 'mouseMoved', **point})
            browser.wait("document.querySelector('[aria-label=\"参考来源预览\"]')?.innerText.includes('Fast Flow-based')")
            self.assertTrue(browser.evaluate("!!document.querySelector('[aria-label=\"参考来源预览\"] p.line-clamp-2')"))
            before = browser.evaluate("document.querySelector('article').getBoundingClientRect().width")
            browser.evaluate("document.querySelector('button[aria-label^=\"查看消息来源\"]').click()")
            browser.wait("document.querySelector('aside[aria-label=\"消息来源详情\"] li')")
            self.assertEqual(browser.evaluate("document.querySelectorAll('aside[aria-label=\"消息来源详情\"] li').length"), 3)
            self.assertLess(browser.evaluate("document.querySelector('article').getBoundingClientRect().width"), before)
            pane = browser.evaluate("document.querySelector('aside[aria-label=\"消息来源详情\"]').innerText")
            self.assertIn('CoRL', pane)
            self.assertIn('机器人策略推理开销阅读指南', pane)
            self.assertNotIn('internal_ref', pane)
            browser.evaluate("[...document.querySelectorAll('aside button')].find(b=>b.innerText==='展开摘要').click()")
            self.assertTrue(browser.evaluate("document.querySelector('aside button[aria-expanded=true]')?.innerText==='收起摘要'"))
            # Visit the controlled external paper with a genuine user gesture.
            point = browser.evaluate("(() => {const a=[...document.querySelectorAll('aside a[aria-label^=\"打开来源\"]')].find(a=>a.getAttribute('href').includes('paper-source'));a.scrollIntoView({block:'center'});const r=a.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()")
            for event_type in ('mousePressed', 'mouseReleased'):
                browser.command('Input.dispatchMouseEvent', {'type': event_type, **point, 'button': 'left', 'clickCount': 1})
            deadline = time.monotonic() + 10
            opened = False
            while time.monotonic() < deadline and not opened:
                targets = browser.command('Target.getTargets')['targetInfos']
                opened = any(item.get('url') == self.stack.agent + '/__e2e__/paper-source' for item in targets)
                if not opened:
                    time.sleep(0.1)
            self.assertTrue(opened, 'Source card must open the external document')
            browser.command('Page.bringToFront')
            browser.evaluate("document.querySelector('button[aria-label=\"关闭来源面板\"]').click()")
            browser.command('Emulation.setDeviceMetricsOverride', {'width': 420, 'height': 850, 'deviceScaleFactor': 1, 'mobile': False})
            browser.evaluate("document.querySelector('button[aria-label^=\"查看消息来源\"]').click()")
            browser.wait("document.querySelector('aside[aria-modal=true]')")
            browser.command('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'Escape'})
            browser.wait("!document.querySelector('aside[aria-label=\"消息来源详情\"]')")
            browser.wait("document.querySelector('article sup a')", timeout=15)
            browser.evaluate("document.querySelector('article sup a').click()")
            browser.wait("location.pathname.startsWith('/papers/') && document.querySelector('h1')?.innerText.includes('Fast Flow-based')")
            self.assertEqual(browser.evaluate('decodeURIComponent(location.pathname.slice(8))'), PAPER_CARD['entity_id'])
            calls = httpx.get(self.stack.agent + '/__e2e__/requests', trust_env=False).json()
            self.assertGreater(calls.get('/api/kg/paper', 0), 0)


if __name__ == '__main__':
    unittest.main()
