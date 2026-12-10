import unittest

import httpx

from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter
from app.services.knowledge.service import KnowledgeService, KnowledgeServiceError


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

    async def test_tree_keeps_partial_nodes_and_opaque_targets(self):
        service = self.service({'items': [{
            'id': 17, 'label': '项目', 'partial': True, 'hasChildren': False,
            'references': [{'kind': 'paper', 'targetId': 'paper:doi:10.1/a', 'href': '/upstream'}],
        }]})
        node, = (await service.funding_navigation(15)).items
        self.assertEqual(self.requests[0].params['parentId'], '15')
        self.assertTrue(node.partial)
        self.assertEqual(node.references[0].model_dump(by_alias=True),
                         {'kind': 'paper', 'targetId': 'paper:doi:10.1/a'})
        await service.funding_navigation(None)
        self.assertFalse(self.requests[-1].params)

    async def test_entity_preserves_distinct_categories(self):
        service = self.service({'funding_id': 'program:地区', 'name': '地区', 'funding_type': 'Program',
                                'program_category': '研究', 'navigation_categories': ['环境']})
        result = await service.funding_entity('program:地区')
        self.assertIn(b'program%3A', self.requests[0].raw_path)
        self.assertEqual(result.program_category, '研究')
        self.assertEqual(result.navigation_categories, ['环境'])

    async def test_invalid_node_is_reported_as_an_upstream_error(self):
        with self.assertRaises(KnowledgeServiceError) as caught:
            await self.service({'items': [{'label': '基金'}]}).funding_navigation(None)
        self.assertEqual(caught.exception.status_code, 502)
