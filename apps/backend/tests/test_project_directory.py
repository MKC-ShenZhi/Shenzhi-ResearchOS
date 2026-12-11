import asyncio
import unittest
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
    async def test_cold_api_reads_database_without_calling_upstream(self):
        adapter = AsyncMock(base_url='https://example.com')
        row = SimpleNamespace(
            fetched_at=utc_now() - timedelta(hours=1),
            payload=ProjectList(items=[project(1)], total=1).model_dump(mode='json'),
        )
        with patch('app.services.knowledge.project_directory.load_snapshot', AsyncMock(return_value=row)) as load:
            directory = ProjectDirectory()
            first, second = await asyncio.gather(directory.catalog(adapter), directory.catalog(adapter))
        self.assertEqual(first, second)
        self.assertEqual(first, [project(1)])
        load.assert_awaited_once()
        adapter.search_projects.assert_not_awaited()

    async def test_missing_and_expired_snapshots_return_503_without_calling_upstream(self):
        adapter = AsyncMock(base_url='https://example.com')
        expired = SimpleNamespace(
            fetched_at=utc_now() - timedelta(days=2),
            payload=ProjectList(items=[project(1)], total=1).model_dump(mode='json'),
        )
        for row in (None, expired):
            with patch('app.services.knowledge.project_directory.load_snapshot', AsyncMock(return_value=row)):
                with self.assertRaises(KnowledgeIntegrationError) as caught:
                    await ProjectDirectory().catalog(adapter)
                self.assertEqual(caught.exception.status_code, 503)
        adapter.search_projects.assert_not_awaited()

    async def test_inconsistent_refresh_keeps_previous_snapshot(self):
        adapter = AsyncMock(base_url='https://example.com')
        first = ProjectList(items=[project(n) for n in range(50)], total=51)
        for invalid in (ProjectList(items=[project(50)], total=52), ProjectList(items=[project(1)], total=51)):
            adapter.search_projects.side_effect = [first, invalid]
            with patch('app.services.knowledge.project_directory.publish_snapshot', new_callable=AsyncMock) as publish:
                with self.assertRaises(KnowledgeIntegrationError):
                    await ProjectDirectory().refresh(adapter, utc_now())
                publish.assert_not_awaited()

    async def test_transient_page_failure_retries_only_that_page(self):
        adapter = AsyncMock(base_url='https://example.com')
        first = ProjectList(items=[project(n) for n in range(50)], total=51)
        last = ProjectList(items=[project(50)], total=51)
        adapter.search_projects.side_effect = [first, KnowledgeIntegrationError.connection_unavailable(), last]
        with patch('app.services.knowledge.project_directory.asyncio.sleep', new_callable=AsyncMock), \
                patch('app.services.knowledge.project_directory.publish_snapshot', new_callable=AsyncMock) as publish:
            await ProjectDirectory().refresh(adapter, utc_now())
        self.assertEqual(publish.await_args.args[1]['total'], 51)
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
        service.project_directory.catalog = AsyncMock(return_value=items)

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
