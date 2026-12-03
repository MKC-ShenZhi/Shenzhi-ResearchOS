"""Isolated local Mock Agent -> real Backend -> real Next stack.

Run with --serve for manual review. No real DB, model, policy or Agent is used.
"""
from __future__ import annotations

import argparse
from contextlib import asynccontextmanager, nullcontext
from html import escape
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import time

import httpx

from mock_agent import CASES, OWNER, SCENARIOS, TOKEN
from process_lifecycle import PreviewControl, ServiceProcesses, stop_preview

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).parent


def backend_app():
    """Use production routes, HTTP Gateway, validation, SSE and session repository.

    Seed already admitted task IDs to avoid testing billing admission. Only the
    test identity and usage settlement are substituted; Agent reads remain HTTP.
    """
    from app.main import app
    from app.core.identity import request_owner
    from app.services.agent_gateway import gateway
    from app.services.agent_sessions.repository import agent_session_repository as repo

    class FixtureGateway(gateway.AgentGateway):
        async def usage(self, task_id, owner):
            return {}  # No billing DB in a message-contract fixture.

    gateway.AgentGateway = FixtureGateway
    app.dependency_overrides[request_owner] = lambda: OWNER
    original_lifespan = app.router.lifespan_context
    app.state.cases = {}

    async def seed(case):
        scenario = SCENARIOS[case]
        session = await repo.create(OWNER, scenario['title'], {'mode': 'fast'})
        suffix = case + ('__' + session.id if case.startswith('file') else '')
        await repo.start_turn(session.id, OWNER, scenario['prompt'], {
            '_agent_protocol': 2, '_agent_owner_id': OWNER,
            'agent_task_id': 'task_' + suffix, 'agent_run_id': 'run_' + suffix,
        }, [])
        app.state.cases[case] = session.id
        return {'session_id': session.id, 'path': '/agents?session=' + session.id}

    @asynccontextmanager
    async def lifespan(application):
        async with original_lifespan(application):
            for case in CASES:
                await seed(case)
            yield

    app.router.lifespan_context = lifespan

    @app.get('/__e2e__/cases')
    async def cases():
        return app.state.cases

    @app.post('/__e2e__/cases/{case}')
    async def fresh(case: str):
        from fastapi import HTTPException
        if case not in CASES:
            raise HTTPException(404)
        return await seed(case)

    @app.get('/__e2e__/preview')
    async def preview():
        from fastapi.responses import HTMLResponse
        origin = os.environ['E2E_WEB_ORIGIN']
        links = ''.join(f'<li><a target="_blank" rel="noopener" href="{escape(origin)}/agents?session={identifier}">'
                        f'{escape(SCENARIOS[case]["title"])}</a></li>' for case, identifier in app.state.cases.items())
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Message Blocks 联调预览</title>'
                            '<h1>Message Blocks Mock → Backend → Web</h1><p>测试数据，不调用真实 Agent 或 LLM。</p>'
                            f'<ul>{links}</ul><p>首次打开通过真实 Backend SSE 转发；刷新后读取 Backend 历史消息。</p>')

    return app


def free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


class Stack:
    def __init__(self, *, mock_port=0, backend_port=0, web_port=0, web=True, stop_requested=None, isolated_web=True):
        self.mock_port = mock_port or free_port()
        self.backend_port = backend_port or free_port()
        self.web_port = web_port or free_port()
        self.agent = f'http://127.0.0.1:{self.mock_port}'
        self.backend = f'http://127.0.0.1:{self.backend_port}'
        self.web = f'http://127.0.0.1:{self.web_port}'
        self.with_web = web
        self.logs = Path(tempfile.mkdtemp(prefix='shenzhi-blocks-e2e-'))
        self.processes = []
        self.services = ServiceProcesses()
        self.names = []
        self.handles = []
        self.stop_requested = stop_requested or (lambda: False)
        self.isolated_web = isolated_web
        self.web_tsconfig = None

    def spawn(self, name, command, cwd, env):
        handle = (self.logs / f'{name}.log').open('w', encoding='utf-8')
        self.handles.append(handle)
        process = self.services.spawn(command, cwd=cwd, env=env, output=handle)
        self.processes.append(process)
        self.names.append(name)

    def wait(self, url, timeout=150):
        deadline = time.monotonic() + timeout
        with httpx.Client(trust_env=False, timeout=3) as client:
            while time.monotonic() < deadline:
                if self.stop_requested():
                    raise InterruptedError('Mock startup stopped')
                for name, process in zip(self.names, self.processes):
                    if process.poll() is not None:
                        raise RuntimeError(f'{name} service exited ({process.returncode}); logs: {self.logs}')
                try:
                    if client.get(url).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.3)
        raise RuntimeError(f'Service did not become ready: {url}; logs: {self.logs}')

    def __enter__(self):
        ports = [self.mock_port, self.backend_port] + ([self.web_port] if self.with_web else [])
        if len(ports) != len(set(ports)):
            raise RuntimeError('Mock, Backend and Web must use different ports.')
        # Never accept a health response from an older instance on these ports.
        for port in ports:
            with socket.socket() as probe:
                try:
                    probe.bind(('127.0.0.1', port))
                except OSError as error:
                    raise RuntimeError(f'Port {port} is occupied. Stop the existing preview first; '
                                       'this command will not reuse or kill another service.') from error
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(HERE), str(ROOT / 'apps/backend'),
                     str(ROOT / 'packages/agent-contracts/src')]), PYTHONDONTWRITEBYTECODE='1',
                   CHAT_DATABASE_URL='', AGENT_DATABASE_URL='', DATABASE_URL='',
                   KNOWLEDGE_BASE_API_URL=self.agent, BACKGROUND_JOBS_ENABLED='false',
                   AGENT_INTERNAL_URL=self.agent, E2E_AGENT_ORIGIN=self.agent, E2E_WEB_ORIGIN=self.web,
                   AGENT_SERVICE_TOKEN=TOKEN, AGENT_GATEWAY_TOKEN=TOKEN,
                   BACKEND_BFF_SECRET='e2e-blocks-bff-only', BUSINESS_BACKEND_URL=self.backend,
                   BETTER_AUTH_SECRET='e2e-blocks-auth-only-00000000000000000000',
                   BETTER_AUTH_URL=self.web, BETTER_AUTH_TRUSTED_ORIGINS=self.web,
                   NEXT_DIST_DIR='.next-e2e-agent-message-blocks', NEXT_TSCONFIG_PATH='tsconfig.e2e.json',
                   ENVIRONMENT='development')
        if self.with_web and self.isolated_web:
            # Automated runs must not share Next's dev lock/type writes with a
            # user's manual preview. Reuse this same stack with isolated caches.
            relative = Path('.next-e2e-agent-message-blocks') / self.logs.name
            # Turbopack ignores distDir contents when resolving source configs.
            # Keep this one temporary config in the Web root, not inside distDir.
            config = ROOT / 'apps/web' / f'tsconfig.e2e-{self.logs.name}.json'
            config.write_text(json.dumps({'extends': './tsconfig.e2e.json'}), encoding='utf-8')
            self.web_tsconfig = config
            env.update(NEXT_DIST_DIR=relative.as_posix(), NEXT_TSCONFIG_PATH=config.name)
        # Every upstream in this fixture is local. Do not inherit a developer's
        # HTTP/SOCKS proxy (or require extra proxy packages for offline tests).
        for key in list(env):
            if key.lower() in {'http_proxy', 'https_proxy', 'all_proxy'}:
                env.pop(key)
        env['NO_PROXY'] = '127.0.0.1,localhost'
        try:
            for name, app, port in [('mock', 'mock_agent:app_factory', self.mock_port),
                                    ('backend', 'fixtures:backend_app', self.backend_port)]:
                self.spawn(name, [sys.executable, '-m', 'uvicorn', app, '--factory', '--host', '127.0.0.1',
                                  '--port', str(port)], ROOT, env)
            self.wait(self.agent + '/health')
            self.wait(self.backend + '/__e2e__/cases')
            if self.with_web:
                node = shutil.which('node')
                if not node:
                    raise RuntimeError('Node.js is required for the real Web app')
                self.spawn('web', [node, 'node_modules/next/dist/bin/next', 'dev', '--hostname', '127.0.0.1',
                                   '--port', str(self.web_port)], ROOT / 'apps/web', env)
                self.wait(self.web + '/agents')
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        try:
            self.services.close()
        finally:
            for handle in self.handles:
                handle.close()
            config = getattr(self, 'web_tsconfig', None)
            if config is not None and config.parent.resolve() == (ROOT / 'apps/web').resolve():
                config.unlink(missing_ok=True)  # Only this run's single temporary file.
        # Keep logs and browser profiles for inspection; never recursively delete.


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--serve', action='store_true')
    action.add_argument('--stop', action='store_true', help='Stop this workspace preview (Windows)')
    parser.add_argument('--mock-port', type=int, default=18101)
    parser.add_argument('--backend-port', type=int, default=18100)
    parser.add_argument('--web-port', type=int, default=3311)
    args = parser.parse_args()
    try:
        if args.stop:
            print('Mock preview stopped.' if stop_preview(ROOT) else 'No managed Mock preview is running.', flush=True)
        else:
            with (PreviewControl(ROOT) if os.name == 'nt' else nullcontext()) as control:
                print('Mock preview starting...', flush=True)
                with Stack(mock_port=args.mock_port, backend_port=args.backend_port, web_port=args.web_port,
                           isolated_web=False,
                           stop_requested=control.requested if control else None) as stack:
                    cases = httpx.get(stack.backend + '/__e2e__/cases', trust_env=False).json()
                    print(json.dumps({'logs': str(stack.logs), 'preview': stack.backend + '/__e2e__/preview', 'review': {
                        case: stack.web + '/agents?session=' + session for case, session in cases.items()}}, ensure_ascii=False, indent=2), flush=True)
                    print('Mock preview ready.', flush=True)
                    while not (control and control.wait(0.3)):
                        if control is None:
                            time.sleep(0.3)
    except (KeyboardInterrupt, InterruptedError):
        pass
    except (RuntimeError, OSError) as error:
        parser.exit(1, f'{error}\n')
