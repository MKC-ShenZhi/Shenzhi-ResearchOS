import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from app.api import knowledge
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

                clock.return_value = 1301
                adapter.search_projects.side_effect = KnowledgeIntegrationError.timeout()
                with self.assertRaises(KnowledgeIntegrationError) as error:
                    await directory.catalog(adapter)
                self.assertEqual(error.exception.status_code, 504)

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
