"""Product topic metadata must not break the strict Agent Knowledge boundary."""
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from agent_contracts import (
    KnowledgeFundingSearchResponseWire, KnowledgePaperDetailWire,
    KnowledgeScholarPapersResponseWire, KnowledgeScholarProfileWire,
    KnowledgeScholarSearchResponseWire, KnowledgeSearchResponseWire,
)

from app.main import app
from app.schemas.knowledge import (
    FundingSearchResponse, FundingSummary, KnowledgeSearchResponse,
    PaperDetail, PaperSearchResult,
    ScholarPapersPage, ScholarProfile, ScholarProfilePage,
)
from app.schemas.nsfc_project import ProjectList, ProjectSummary


class AgentKnowledgeContractTests(unittest.IsolatedAsyncioTestCase):
    def paper(self):
        return {
            'id': 'paper-knowledge-editing', 'title': 'Knowledge Editing',
            'topics': [{'id': 'topic-editing', 'nameZh': '知识编辑', 'nameEn': 'Knowledge Editing'}],
            'provenance': {'provider': 'knowledge-base'},
        }

    async def test_search_with_product_topics_returns_agent_wire(self):
        result = KnowledgeSearchResponse(
            results=[PaperSearchResult.model_validate(self.paper())], has_more=True, total=12,
        )
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.api.knowledge.service.search', new=AsyncMock(return_value=result),
        ) as search:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                response = await client.post('/api/v2/agent/internal/knowledge/search',
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                    json={'query': 'knowledge editing large language models', 'topK': 10})
        self.assertEqual(response.status_code, 200, response.text)
        wire = KnowledgeSearchResponseWire.model_validate(response.json())
        self.assertEqual(wire.results[0].title, 'Knowledge Editing')
        self.assertTrue(wire.has_more)
        self.assertEqual(wire.total, 12)
        self.assertEqual(search.await_args.args[0].top_k, 10)
        self.assertNotIn('topics', response.json()['results'][0])
        self.assertEqual(len(result.results[0].topics), 1)

    async def test_detail_with_product_topics_returns_agent_wire(self):
        result = PaperDetail.model_validate({
            **self.paper(), 'doi': '10.1234/example', 'pdfUrl': 'https://example.test/paper.pdf',
            'author_profiles': [{'name': 'Ada'}],
            'institutions': [{'id': 'institution:test', 'name': 'Test University'}],
            'authorDetails': [{'name': 'Ada', 'institutions': [{'name': 'Test University'}]}],
        })
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.api.knowledge.service.get_paper', new=AsyncMock(return_value=result),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                response = await client.get('/api/v2/agent/internal/knowledge/papers/paper-knowledge-editing',
                    headers={'Authorization': 'Bearer test-knowledge-token'})
        self.assertEqual(response.status_code, 200, response.text)
        wire = KnowledgePaperDetailWire.model_validate(response.json())
        self.assertEqual(wire.doi, '10.1234/example')
        self.assertEqual(wire.pdf_url, 'https://example.test/paper.pdf')
        for field in ('authorProfiles', 'institutions', 'authorDetails'):
            self.assertNotIn(field, response.json())
        self.assertNotIn('topics', response.json())
        self.assertEqual(len(result.topics), 1)

    def scholar(self):
        return ScholarProfile.model_validate({
            'scholar_id': 'scholar:ada',
            'name_zh': '艾达',
            'name_en': 'Ada Lovelace',
            'avatar_path': '/api/v1/knowledge/scholar-avatar?path=ada.png',
            'affiliations': [{'institution': 'Analytical Engine Lab', 'position': 'Researcher'}],
            'topics': ['Computing', 'Algorithms', 'Mathematics', 'Logic'],
            'bio_zh': '中文简介',
            'bio_en': 'English bio',
            'metrics': {
                'paper_count': 99,
                'source_work_count': 0,
                'citation_count': 1200,
                'h_index': 12,
                'i10_index': None,
            },
            'employment': [{'organization': 'Analytical Engine Lab'}],
        })

    async def test_scholar_search_and_detail_project_only_author_data_fields(self):
        for affiliations in (
            None,
            [],
            [{'institution': 'Analytical Engine Lab', 'position': None, 'path': None}],
            [{'institution': 'Analytical Engine Lab', 'position': 'Researcher',
              'path': '/api/v1/knowledge/scholar-avatar?path=institution.png'}],
        ):
            with self.subTest(affiliations=affiliations):
                profile = ScholarProfile.model_validate({**self.scholar().model_dump(), 'affiliations': affiliations})
                original = profile.model_dump()
                page = ScholarProfilePage(items=[profile], limit=10, offset=0, total=1, has_more=False)
                with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
                    'app.api.knowledge.service.search_scholar_profiles', new=AsyncMock(return_value=page),
                ), patch(
                    'app.api.knowledge.service.get_scholar_profile', new=AsyncMock(return_value=profile),
                ):
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                        search_resp = await client.get(
                            '/api/v2/agent/internal/knowledge/scholars/search',
                            params={'q': 'Ada', 'limit': 10, 'offset': 0},
                            headers={'Authorization': 'Bearer test-knowledge-token'},
                        )
                        detail_resp = await client.get(
                            '/api/v2/agent/internal/knowledge/scholars/scholar:ada',
                            headers={'Authorization': 'Bearer test-knowledge-token'},
                        )
                self.assertEqual(search_resp.status_code, 200, search_resp.text)
                search_wire = KnowledgeScholarSearchResponseWire.model_validate(search_resp.json())
                self.assertEqual(search_wire.items[0].scholar_id, 'scholar:ada')
                self.assertEqual(search_wire.items[0].metrics.source_work_count, 0)
                self.assertIsNone(search_wire.items[0].metrics.i10_index)
                self.assertNotIn('paper_count', search_resp.json()['items'][0]['metrics'])
                self.assertNotIn('employment', search_resp.json()['items'][0])

                self.assertEqual(detail_resp.status_code, 200, detail_resp.text)
                detail_wire = KnowledgeScholarProfileWire.model_validate(detail_resp.json())
                self.assertEqual(detail_wire.name_zh, '艾达')
                expected = None if affiliations is None else [
                    {key: affiliation.get(key) for key in ('institution', 'position')}
                    for affiliation in affiliations
                ]
                self.assertEqual(search_resp.json()['items'][0]['affiliations'], expected)
                self.assertEqual(detail_resp.json()['affiliations'], expected)
                self.assertEqual(profile.model_dump(), original, 'Agent projection must preserve the Web profile and image path')

    async def test_scholar_papers_returns_agent_wire(self):
        page = ScholarPapersPage.model_validate({
            'items': [{**self.paper(), 'doi': '10.1000/scholar', 'platform_detail': True}],
            'limit': 5,
            'offset': 0,
            'total': 1,
        })
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.api.knowledge.service.get_scholar_papers', new=AsyncMock(return_value=page),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                resp = await client.get(
                    '/api/v2/agent/internal/knowledge/scholar-papers',
                    params={'scholarId': 'scholar:ada', 'limit': 5, 'offset': 0},
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
        self.assertEqual(resp.status_code, 200, resp.text)
        wire = KnowledgeScholarPapersResponseWire.model_validate(resp.json())
        self.assertEqual(wire.items[0].doi, '10.1000/scholar')
        self.assertNotIn('platform_detail', resp.json()['items'][0])

    async def test_funding_endpoints_return_agent_wire(self):
        nsfc_resp = ProjectList(
            items=[
                ProjectSummary(
                    award_number='U21A20475',
                    name='板带轧制全流程质量异常监测与多工序协调优化研究',
                    award_year=2025,
                    status='结项',
                    program='联合基金项目',
                    institutions=['东北大学'],
                    topics=[],
                    paper_count=0,
                ),
            ],
            total=1,
        )
        funding_resp = FundingSearchResponse(results=[
            FundingSummary.model_validate({
                'id': 'fund:nsfc-62301',
                'name': '国家自然科学基金面上项目',
                'paperCount': 0,
                'provenance': {'provider': 'knowledge-base'},
            }),
        ])
        paper_resp = KnowledgeSearchResponse(
            results=[PaperSearchResult.model_validate(self.paper())], has_more=False, total=1,
        )
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.api.knowledge.service.search_nsfc_projects', new=AsyncMock(return_value=nsfc_resp),
        ), patch(
            'app.api.knowledge.service.search_fundings', new=AsyncMock(return_value=funding_resp),
        ), patch(
            'app.api.knowledge.service.search_by_funding', new=AsyncMock(return_value=paper_resp),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                f_resp = await client.get(
                    '/api/v2/agent/internal/knowledge/fundings/search',
                    params={'q': '板带轧制', 'limit': 10, 'offset': 0},
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
                fp_resp = await client.get(
                    '/api/v2/agent/internal/knowledge/funding-papers',
                    params={'funding': 'NSFC', 'topK': 5},
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
        self.assertEqual(f_resp.status_code, 200, f_resp.text)
        f_wire = KnowledgeFundingSearchResponseWire.model_validate(f_resp.json())
        self.assertEqual(f_wire.items[0].funding_id, 'U21A20475')
        self.assertEqual(f_wire.items[0].funding_type, 'nsfc')
        self.assertEqual(f_wire.items[0].program_category, '联合基金项目')
        self.assertEqual(f_wire.items[0].paper_count, 0)
        self.assertEqual(f_wire.items[1].funding_id, 'fund:nsfc-62301')

        self.assertEqual(fp_resp.status_code, 200, fp_resp.text)
        fp_wire = KnowledgeSearchResponseWire.model_validate(fp_resp.json())
        self.assertEqual(fp_wire.results[0].id, 'paper-knowledge-editing')
