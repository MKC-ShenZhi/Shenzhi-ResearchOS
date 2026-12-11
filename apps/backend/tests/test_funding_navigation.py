import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.core.time import utc_now
from app.schemas.nsfc_project import FundingNavigation
from app.integrations.knowledge.exceptions import KnowledgeIntegrationError
from app.services.knowledge.service import KnowledgeService


class FundingNavigationTests(unittest.IsolatedAsyncioTestCase):
    def service(self, body):
        self.requests = []

        def respond(request):
            self.requests.append(request.url)
            return httpx.Response(200, json=body)

        service = KnowledgeService()
        service.nsfc_projects = NsfcProjectsAdapter(
            base_url='https://example.com', transport=httpx.MockTransport(respond),
        )
        return service

    async def test_tree_reads_snapshot_and_preserves_opaque_targets(self):
        service = self.service({})
        level = FundingNavigation.model_validate({'items': [{
            'id': 17, 'label': '项目', 'partial': True, 'hasChildren': False,
            'references': [{'kind': 'paper', 'targetId': 'paper:doi:10.1/a', 'href': '/upstream'}],
        }]})
        service.funding_directory.tree = AsyncMock(return_value={0: level, 15: level})
        node, = (await service.funding_navigation(15)).items
        self.assertTrue(node.partial)
        self.assertEqual(node.references[0].model_dump(by_alias=True),
                         {'kind': 'paper', 'targetId': 'paper:doi:10.1/a'})
        self.assertFalse(self.requests)

    async def test_entity_preserves_distinct_categories(self):
        service = self.service({'funding_id': 'program:地区', 'name': '地区', 'funding_type': 'Program',
                                'program_category': '研究', 'navigation_categories': ['环境']})
        result = await service.funding_entity('program:地区')
        self.assertIn(b'program%3A', self.requests[0].raw_path)
        self.assertEqual(result.program_category, '研究')
        self.assertEqual(result.navigation_categories, ['环境'])

    async def test_invalid_upstream_tree_is_not_published(self):
        service = self.service({'items': []})
        module = 'app.services.knowledge.funding_navigation_directory'
        with patch(f'{module}.publish_snapshot', new_callable=AsyncMock) as publish:
            with self.assertRaises(KnowledgeIntegrationError) as caught:
                await service.funding_directory.refresh(service.nsfc_projects, utc_now())
            self.assertEqual(caught.exception.status_code, 502)
            publish.assert_not_awaited()

    async def test_source_examples_keep_full_category_path_and_cache(self):
        service = KnowledgeService()

        def level(*items):
            return FundingNavigation.model_validate({'items': [
                {'id': id_, 'label': label, 'kind': kind, 'hasChildren': children,
                 'partial': False, 'references': []}
                for id_, label, kind, children in items
            ]})

        data = {
            0: level((1, '基金', 'directory', True)),
            1: level((2, '高校', 'funding_source', True)),
            2: level((3, '某大学', 'agency', True)),
            3: level((4, '示例项目', 'project_example', False)),
        }
        service.funding_directory.tree = AsyncMock(return_value=data)
        result = await service.funding_project_examples(2)
        example, = result.items
        self.assertEqual(example.label, '示例项目')
        self.assertEqual(example.node_ids, [3])
        self.assertEqual(example.category_labels, ['某大学'])
        self.assertEqual(await service.funding_project_examples(2), result)
        self.assertEqual(service.funding_directory.tree.await_count, 2)
