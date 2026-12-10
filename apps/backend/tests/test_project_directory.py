import asyncio
import unittest
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from app.api import knowledge
from app.core.time import utc_now
from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.schemas.nsfc_project import ProjectList, ProjectSummary
from app.services.knowledge.project_directory import ProjectDirectory
from app.services.knowledge.service import KnowledgeService


def project(number, *, year=2020, status='结项', papers=1):
    return ProjectSummary(
        award_number=str(number), name=f'项目 {number}', award_year=year, status=status,
        program_id='program:面上', program='面上', institutions=['测试单位'], topics=['数学'],
        paper_count=papers,
    )


class ProjectDirectoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_requests_share_cold_load_and_stale_refresh(self):
        directory = ProjectDirectory()
        pending = asyncio.Event()
        started = asyncio.Event()
        result = ProjectList(items=[project(1)], total=1)

        async def load(*_):
            started.set()
            await pending.wait()
            return result

        adapter = AsyncMock()
        adapter.search_projects.side_effect = load
        with patch('app.services.knowledge.project_directory.monotonic', return_value=100) as clock:
            first = asyncio.create_task(directory.catalog(adapter))
            second = asyncio.create_task(directory.catalog(adapter))
            await started.wait()
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            pending.set()
            self.assertEqual(await second, [project(1)])
            self.assertEqual(adapter.search_projects.await_count, 1)

            clock.return_value = 401
            pending.clear()
            started.clear()
            result = ProjectList(items=[project(2)], total=1)
            self.assertEqual(await directory.catalog(adapter), [project(1)])
            await started.wait()
            self.assertEqual(await directory.catalog(adapter), [project(1)])
            self.assertEqual(adapter.search_projects.await_count, 2)
            pending.set()
            await directory._refresh
            self.assertEqual(await directory.catalog(adapter), [project(2)])

    async def test_invalid_pages_never_replace_cache_and_retries_are_delayed(self):
        directory = ProjectDirectory()
        adapter = AsyncMock()
        first = ProjectList(items=[project(n) for n in range(50)], total=51)
        for bad_page in (
            ProjectList(items=[project(50)], total=52),
            ProjectList(items=[project(1)], total=51),
        ):
            directory = ProjectDirectory()
            with patch('app.services.knowledge.project_directory.monotonic', return_value=100) as clock:
                adapter.search_projects.reset_mock()
                adapter.search_projects.side_effect = [ProjectList(items=[project(1)], total=1), first, bad_page]
                await directory.catalog(adapter)
                clock.return_value = 401
                self.assertEqual(await directory.catalog(adapter), [project(1)])
                with self.assertRaises(KnowledgeIntegrationError):
                    await directory._refresh
                self.assertEqual(await directory.catalog(adapter), [project(1)])
                self.assertEqual(adapter.search_projects.await_count, 3)

                clock.return_value = 101 + directory.max_snapshot_age
                adapter.search_projects.side_effect = KnowledgeIntegrationError.timeout()
                with self.assertRaises(KnowledgeIntegrationError) as error:
                    await directory.catalog(adapter)
                self.assertEqual(error.exception.status_code, 504)

    async def test_new_directory_recovers_a_snapshot_without_waiting_for_upstream(self):
        adapter = AsyncMock(base_url='https://example.com')
        adapter.search_projects.side_effect = KnowledgeIntegrationError.timeout()
        snapshot = SimpleNamespace(
            fetched_at=utc_now() - timedelta(hours=1),
            payload=ProjectList(items=[project(1)], total=1).model_dump(mode='json'),
        )
        session = AsyncMock()
        session.get.return_value = snapshot

        @asynccontextmanager
        async def scope():
            yield session

        module = 'app.services.knowledge.project_directory'
        with patch(f'{module}.database_url', return_value='postgresql://example.com/db'), \
                patch(f'{module}.session_scope', scope):
            directory = ProjectDirectory()
            first, second = await asyncio.gather(directory.catalog(adapter), directory.catalog(adapter))
            self.assertEqual(first, [project(1)])
            self.assertEqual(second, first)
            session.get.assert_awaited_once()
            with self.assertRaises(KnowledgeIntegrationError):
                await directory._refresh
            session.execute.assert_not_awaited()

    async def test_expired_persisted_snapshot_is_not_used(self):
        adapter = AsyncMock(base_url='https://example.com')
        adapter.search_projects.return_value = ProjectList(items=[project(2)], total=1)
        session = AsyncMock()
        session.get.return_value = SimpleNamespace(
            fetched_at=utc_now() - timedelta(days=2),
            payload=ProjectList(items=[project(1)], total=1).model_dump(mode='json'),
        )

        @asynccontextmanager
        async def scope():
            yield session

        module = 'app.services.knowledge.project_directory'
        with patch(f'{module}.database_url', return_value='postgresql://example.com/db'), \
                patch(f'{module}.session_scope', scope):
            self.assertEqual(await ProjectDirectory().catalog(adapter), [project(2)])
            adapter.search_projects.assert_awaited_once()
            session.execute.assert_awaited_once()

    async def test_transient_page_failure_retries_only_that_page(self):
        adapter = AsyncMock()
        first = ProjectList(items=[project(n) for n in range(50)], total=51)
        last = ProjectList(items=[project(50)], total=51)
        adapter.search_projects.side_effect = [first, KnowledgeIntegrationError.connection_unavailable(), last]
        with patch('app.services.knowledge.project_directory.asyncio.sleep', new_callable=AsyncMock):
            items = await ProjectDirectory().catalog(adapter)
        self.assertEqual(len(items), 51)
        self.assertEqual([call.args[2] for call in adapter.search_projects.await_args_list], [0, 50, 50])

    async def test_browse_route_filters_orders_and_paginates(self):
        app = FastAPI()
        app.include_router(knowledge.router)
        app.dependency_overrides[knowledge.require_bff] = lambda: None
        service = KnowledgeService()
        service.nsfc_projects = AsyncMock()
        items = [
            project(1), project(2, year=2024), project(3, status='在研'), project(4, papers=0),
            project(5, year=2025).model_copy(update={'program_id': 'program:其他'}),
        ]
        service.nsfc_projects.search_projects.return_value = ProjectList(items=items, total=len(items))

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            with patch.object(knowledge, 'service', service):
                response = await client.get('/api/v1/knowledge/projects/browse', params={
                    'program_ids': ['program:面上', 'program:重点'],
                    'status': '结项', 'papers': 'true', 'limit': 1, 'offset': 1,
                })
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['total'], 2)
        self.assertEqual(data['items'][0]['awardNumber'], '1')
        self.assertEqual(data['years'], [2024, 2020])
