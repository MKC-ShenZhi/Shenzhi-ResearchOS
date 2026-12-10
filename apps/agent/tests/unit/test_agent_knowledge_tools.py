"""知识库工具输出须在上下文截断前保持完整 JSON。"""
import json
import unittest
from types import SimpleNamespace

from agent_app.capabilities.knowledge import knowledge_tools
from agent_app.execution.types import ToolCall
from agent_app.execution.tools import ToolOutput


class FakeKnowledgeService:
    def __init__(self, count=20, authors=()):
        self.requests = []
        self.results = [
            {'id': f'paper:{i}', 'title': f'论文 {i} ' + 'Long title ' * 15,
             'abstract': '长摘要。' * 1000, 'authors': list(authors), 'year': 2026,
             'venue': 'AAAI', 'keywords': [f'keyword-{n}' for n in range(10)]}
            for i in range(count)
        ]

    async def search(self, request):
        self.requests.append(request)
        return {'results': self.results}


class PaperSearchOutputTests(unittest.IsolatedAsyncioTestCase):
    async def search(self, service, limit):
        search = next(item for item in knowledge_tools(service) if item.spec.name == 'paper_search')
        call = ToolCall('search-1', 'paper_search', {'query': 'graph learning', 'limit': limit})
        output = await search.execute(call, search.spec.params_model.model_validate(call.arguments))
        self.assertIsInstance(output, ToolOutput)
        for reference in output.references:
            self.assertEqual(reference.abstract, next(item['abstract'] for item in service.results if item['id'] == reference.entity_id))
        return output.content

    async def test_long_results_fit_limit_and_sparse_uses_actual_top_k(self):
        service = FakeKnowledgeService()
        output = await self.search(service, 50)
        body = json.loads(output)
        # The pre-existing adapter adds citation IDs after the brief budget.
        budgeted = {**body, 'results': [{key: value for key, value in item.items() if key != 'citation_id'} for item in body['results']]}
        self.assertLessEqual(len(json.dumps(budgeted, ensure_ascii=False)), 7500)
        self.assertEqual(service.requests[0]['topK'], 20)
        self.assertFalse(body['sparse'])
        self.assertTrue(body['results'])
        self.assertGreater(body.get('omitted', 0), 0)
        for item in body['results']:
            self.assertLessEqual(len(item['abstract']), 301)
            self.assertTrue(item['abstract'].endswith('…'))
            self.assertEqual(len(item['keywords']), 5)
            self.assertNotIn('authors_note', item)
        self.assertEqual([item['paper_id'] for item in body['results']],
                         [f'paper:{i}' for i in range(len(body['results']))])

    async def test_small_complete_result_has_no_omission_or_author_note(self):
        body = json.loads(await self.search(FakeKnowledgeService(count=1, authors=['Ada']), 1))
        self.assertFalse(body['sparse'])
        self.assertNotIn('note', body)
        self.assertNotIn('omitted', body)
        self.assertNotIn('note_omitted', body)

    async def test_sparse_result_compares_to_clamped_request(self):
        for limit, returned, expected_top_k in ((50, 19, 20), (3, 2, 3), (0, 0, 1)):
            with self.subTest(limit=limit):
                service = FakeKnowledgeService(count=returned)
                body = json.loads(await self.search(service, limit))
                self.assertTrue(body['sparse'])
                self.assertEqual(service.requests[0]['topK'], expected_top_k)

    async def test_search_and_detail_return_evidence_without_reference_selection(self):
        service = FakeKnowledgeService(count=20, authors=['Ada'])
        tools = {item.spec.name: item for item in knowledge_tools(service)}
        search = tools['paper_search']
        output = await search.execute(ToolCall('s1', 'paper_search', {}),
                                      search.spec.params_model(query='q', limit=20))
        retained = json.loads(output.content)['results']
        self.assertTrue(retained)
        self.assertNotIn('references', json.loads(output.content))
        # Omitted briefs remain selectable cards and need their existing source
        # in the internal pool; neither pool is published before selection.
        self.assertEqual(len(output.references), len(service.results))
        self.assertEqual(len(output.block_candidates), len(service.results))
        self.assertEqual(output.blocks, ())
        sources = {reference.entity_id: reference.id for reference in output.references}
        for item in retained:
            self.assertEqual(item['citation_id'], sources[item['paper_id']])

        async def get_paper(_paper_id):
            return SimpleNamespace(**service.results[0], doi='10.1/test',
                                   pdf_url='https://example.test/paper.pdf')

        service.get_paper = get_paper
        detail = tools['paper_detail']
        detailed = await detail.execute(ToolCall('d1', 'paper_detail', {}),
                                        detail.spec.params_model(paper_id='paper:0'))
        payload = json.loads(detailed.content)
        self.assertEqual(payload['paper_id'], retained[0]['paper_id'])
        self.assertEqual(payload['doi'], '10.1/test')
        self.assertEqual(payload['authors'], ['Ada'])
        self.assertNotIn('references', payload)
        self.assertEqual(detailed.references[0].abstract, service.results[0]['abstract'])
        self.assertEqual(detailed.block_candidates[0].id, output.block_candidates[0].id)
        self.assertLessEqual(len(payload['abstract']), 301)


class ScholarKnowledgeToolsTests(unittest.IsolatedAsyncioTestCase):
    def _scholar_item(self, idx: int = 0, *, long_bio: bool = False) -> dict:
        bio = ('研究简介。' * 200) if long_bio else '简短中文简介'
        return {
            'scholar_id': f'scholar:{idx}',
            'name_zh': f'学者{idx}',
            'name_en': f'Scholar {idx}',
            'avatar_path': f'/api/v1/knowledge/scholar-avatar?path=s{idx}.png',
            'affiliations': [
                {'institution': 'Inst A', 'position': 'Prof'},
                {'institution': 'Inst B', 'position': 'Chair'},
            ],
            'topics': ['T1', 'T2', 'T3', 'T4'],
            'bio_zh': bio,
            'bio_en': 'English bio',
            'metrics': {
                'source_work_count': 0,
                'citation_count': 100,
                'h_index': 5,
                'i10_index': None,
                'paper_count': 999,
            },
            'extra_ignored_field': 'must_not_leak',
        }

    async def test_scholar_search_projects_aligned_fields_and_caps_output(self):
        class FakeScholarService:
            def __init__(self):
                self.calls = []

            async def search_scholars(self, query, *, limit=10, offset=0):
                self.calls.append((query, limit, offset))
                return {
                    'items': [
                        {'scholar_id': f'scholar:{i}', 'name_zh': f'学者{i}', 'name_en': f'Scholar {i}',
                         'avatar_path': None, 'affiliations': [{'institution': 'U', 'position': 'P'}],
                         'topics': ['T1', 'T2', 'T3', 'T4'], 'bio_zh': '简介。' * 150, 'bio_en': 'Bio ' * 150,
                         'metrics': {'source_work_count': 0, 'citation_count': 1, 'h_index': 0, 'i10_index': None}}
                        for i in range(20)
                    ],
                    'limit': limit, 'offset': offset, 'total': 40, 'has_more': True,
                }

        service = FakeScholarService()
        tools = {item.spec.name: item for item in knowledge_tools(service)}
        search = tools['scholar_search']
        output = await search.execute(
            ToolCall('sc1', 'scholar_search', {}),
            search.spec.params_model(query='Ada', limit=50, offset=-5),
        )
        self.assertIsInstance(output, ToolOutput)
        self.assertLessEqual(len(output.content), 7500)
        self.assertEqual(len(output.block_candidates), 20)
        self.assertGreater(len(output.block_candidates[0].data['bio_zh']), 301)
        self.assertEqual(service.calls[0], ('Ada', 20, 0))
        body = json.loads(output.content)
        self.assertFalse(body['sparse'])
        self.assertTrue(body['has_more'])
        self.assertGreater(body.get('omitted', 0), 0)
        first = body['results'][0]
        self.assertEqual(first['topics'], ['T1', 'T2', 'T3'])
        self.assertLessEqual(len(first['bio_zh']), 301)
        self.assertEqual(first['metrics'], {
            'source_work_count': 0, 'citation_count': 1, 'h_index': 0, 'i10_index': None,
        })

    async def test_scholar_detail_and_papers_and_missing_error(self):
        from agent_app.errors import BusinessError

        class FakeScholarService:
            async def get_scholar(self, scholar_id):
                if scholar_id == 'missing':
                    raise RuntimeError('not found')
                return {
                    'scholar_id': scholar_id,
                    'name_zh': '学者0',
                    'name_en': 'Scholar 0',
                    'avatar_path': '/api/v1/knowledge/scholar-avatar?path=s0.png',
                    'affiliations': [{'institution': 'Inst A', 'position': 'Prof'}],
                    'topics': ['T1', 'T2', 'T3', 'T4'],
                    'bio_zh': '完整简介' * 100,
                    'bio_en': 'Full English bio',
                    'metrics': {'source_work_count': 0, 'citation_count': 10, 'h_index': 2, 'i10_index': None, 'extra': 1},
                }

            async def get_scholar_papers(self, scholar_id, *, limit=10, offset=0):
                return {
                    'items': [{'id': 'paper:1', 'title': 'P1', 'abstract': 'abs', 'authors': ['Scholar 0'],
                               'year': 2025, 'venue': 'NeurIPS', 'keywords': ['k1'], 'doi': '10.1/p1', 'citation_count': 7}],
                    'limit': limit, 'offset': offset, 'total': 1, 'has_more': False,
                }

        tools = {item.spec.name: item for item in knowledge_tools(FakeScholarService())}
        detail_tool = tools['scholar_detail']
        detail_output = await detail_tool.execute(
            ToolCall('sd1', 'scholar_detail', {}),
            detail_tool.spec.params_model(scholar_id='scholar:0'),
        )
        detail_json = json.loads(detail_output.content)
        self.assertEqual(detail_output.block_candidates[0].data['topics'], ['T1', 'T2', 'T3', 'T4'])
        self.assertEqual(detail_json['topics'], ['T1', 'T2', 'T3', 'T4'])
        self.assertEqual(len(detail_json['bio_zh']), 400)
        self.assertNotIn('extra', detail_json['metrics'])
        self.assertEqual(detail_json['metrics']['source_work_count'], 0)

        with self.assertRaises(BusinessError):
            await detail_tool.execute(
                ToolCall('sd2', 'scholar_detail', {}),
                detail_tool.spec.params_model(scholar_id='missing'),
            )

        papers_tool = tools['scholar_papers']
        papers_json = json.loads(await papers_tool.execute(
            ToolCall('sp1', 'scholar_papers', {}),
            papers_tool.spec.params_model(scholar_id='scholar:0', limit=5, offset=0),
        ))
        self.assertEqual(papers_json['scholar_id'], 'scholar:0')
        self.assertEqual(papers_json['results'][0]['paper_id'], 'paper:1')
        self.assertEqual(papers_json['results'][0]['doi'], '10.1/p1')
        self.assertEqual(papers_json['results'][0]['citation_count'], 7)


class FundingAndPaperSanitizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_paper_brief_filters_blank_authors_and_venue(self):
        service = FakeKnowledgeService(count=1, authors=['  ', 'Ada Lovelace', ''])
        service.results[0]['venue'] = '   '
        search = next(item for item in knowledge_tools(service) if item.spec.name == 'paper_search')
        output = await search.execute(
            ToolCall('p1', 'paper_search', {}),
            search.spec.params_model(query='q', limit=1),
        )
        row = json.loads(output.content)['results'][0]
        self.assertEqual(row['authors'], ['Ada Lovelace'])
        self.assertIsNone(row['venue'])

    async def test_funding_tools_project_aligned_fields(self):
        class FakeFundingService:
            async def search_fundings(self, query, *, limit=10, offset=0):
                return {
                    'items': [{
                        'funding_id': 'fund:1',
                        'name': 'NSFC 面上项目',
                        'funding_type': 'nsfc',
                        'program_category': '面上项目',
                        'navigation_categories': ['信息科学部'],
                        'paper_count': 0,
                        'amount': 500000,
                    }],
                    'limit': limit, 'offset': offset, 'total': None, 'has_more': False,
                }

            async def search_by_funding(self, funding, *, top_k=10):
                return {
                    'results': [{'id': 'paper:f1', 'title': 'FP1', 'abstract': 'abs', 'authors': ['B'],
                                 'year': 2025, 'venue': 'ACL', 'keywords': []}],
                }

        tools = {item.spec.name: item for item in knowledge_tools(FakeFundingService())}
        output = await tools['funding_search'].execute(
            ToolCall('fs1', 'funding_search', {}),
            tools['funding_search'].spec.params_model(query='NSFC', limit=10, offset=0),
        )
        fs_out = json.loads(output.content)
        self.assertEqual(output.blocks, ())
        self.assertEqual(output.block_candidates[0].data['amount'], 500000)
        row = fs_out['results'][0]
        self.assertEqual(row['funding_id'], 'fund:1')
        self.assertEqual(row['paper_count'], 0)
        self.assertNotIn('amount', row)

        fp_out = json.loads(await tools['funding_papers'].execute(
            ToolCall('fp1', 'funding_papers', {}),
            tools['funding_papers'].spec.params_model(funding='NSFC', limit=5),
        ))
        self.assertEqual(fp_out['funding'], 'NSFC')
        self.assertEqual(fp_out['results'][0]['paper_id'], 'paper:f1')

    async def test_backend_knowledge_client_get_paper_exposes_snake_case_fields(self):
        from agent_app.integrations.backend.knowledge import BackendKnowledgeClient

        client = BackendKnowledgeClient()

        async def fake_request(method, path, *, params=None, payload=None):
            return {
                'id': 'paper:41507_aaai:aab737c308ae',
                'title': 'Sample Paper',
                'authors': ['Maria Kasinidou'],
                'year': 2026,
                'venue': 'AAAI',
                'abstract': 'Full abstract.',
                'doi': '10.1609/aaai.v40i47.41507',
                'pdfUrl': 'https://ojs.aaai.org/index.php/AAAI/article/view/41507/45468',
                'citationCount': 12,
                'referenceCount': 34,
                'provenance': {
                    'provider': 'knowledge-base',
                    'externalId': 'paper:41507_aaai:aab737c308ae',
                    'retrievedAt': '2026-12-10T11:45:53Z',
                },
            }

        client._request = fake_request
        detail = await client.get_paper('paper:41507_aaai:aab737c308ae')
        self.assertEqual(detail.pdf_url, 'https://ojs.aaai.org/index.php/AAAI/article/view/41507/45468')
        self.assertEqual(detail.citation_count, 12)
        self.assertEqual(detail.reference_count, 34)

        tools = {item.spec.name: item for item in knowledge_tools(client)}
        pd_out = await tools['paper_detail'].execute(
            ToolCall('pd1', 'paper_detail', {}),
            tools['paper_detail'].spec.params_model(paper_id='paper:41507_aaai:aab737c308ae'),
        )
        payload = json.loads(pd_out.content)
        self.assertEqual(payload['pdf_url'], 'https://ojs.aaai.org/index.php/AAAI/article/view/41507/45468')
        self.assertEqual(payload['citation_count'], 12)
        self.assertEqual(payload['reference_count'], 34)
