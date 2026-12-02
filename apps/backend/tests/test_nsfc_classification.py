import unittest
import httpx
from app.integrations.knowledge.nsfc_projects import NsfcProjectsAdapter

class ProjectClassificationTests(unittest.IsolatedAsyncioTestCase):
    async def detail(self, connected):
        project = {'award_number': '001', 'name': 'Example', 'award_year': 2024, 'project_status': '', 'host_institutions': [], 'principal_investigators': []}
        nodes = [
            {'id': 'project:001', 'label': 'Project', 'properties': project},
            {'id': 'agency:1', 'label': 'Agency', 'properties': {'name': 'Agency One'}},
            {'id': 'program:1', 'label': 'Program', 'properties': {'program_category': 'Research'}},
            {'id': 'program:other', 'label': 'Program', 'properties': {'program_category': 'Unrelated'}},
        ]
        edges = [
            {'source': 'project:001', 'target': 'agency:1', 'type': 'FUNDED_BY_AGENCY'},
            {'source': 'project:001', 'target': 'program:1', 'type': 'BELONGS_TO_PROGRAM'},
            {'source': 'project:other', 'target': 'program:other', 'type': 'BELONGS_TO_PROGRAM'},
            {'source': 'program:other', 'target': 'project:001', 'type': 'BELONGS_TO_PROGRAM'},
        ] if connected else []
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'graph': {'nodes': nodes, 'edges': edges}}))
        adapter = NsfcProjectsAdapter(base_url='https://example.com', transport=transport)
        return await adapter.get_project('001')

    async def test_classification_uses_current_project_outgoing_relations(self):
        detail = await self.detail(True)
        self.assertEqual(detail.agencies, ['Agency One'])
        self.assertEqual(detail.program_categories, ['Research'])
        self.assertEqual(detail.model_dump(by_alias=True)['programCategories'], ['Research'])

    async def test_old_graph_without_classification_relations(self):
        detail = await self.detail(False)
        self.assertEqual(detail.agencies, [])
        self.assertEqual(detail.program_categories, [])
        self.assertEqual(detail.award_number, '001')
