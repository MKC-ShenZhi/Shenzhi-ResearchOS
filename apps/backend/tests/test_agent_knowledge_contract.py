"""Product topic metadata must not break the strict Agent Knowledge boundary."""
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from agent_contracts import (
    KnowledgeFundingSearchResponseWire, KnowledgePaperDetailWire,
    KnowledgeScholarPapersResponseWire, KnowledgeScholarProfileWire,
    KnowledgeScholarSearchResponseWire, KnowledgeSearchResponseWire,
    KnowledgeTopicPapersResponseWire, KnowledgeTopicSearchResponseWire,
    KnowledgeTopicWire,
)

from app.main import app
from app.schemas.knowledge import (
    FundingSearchResponse, FundingSummary, KnowledgeSearchResponse,
    PaperBrowseResponse, PaperDetail, PaperSearchResult,
    ScholarPapersPage, ScholarProfile, ScholarProfilePage,
)
from app.schemas.nsfc_project import ProjectList, ProjectSummary
from app.schemas.topic import OpenAlexTopic, OpenAlexTopicListResponse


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
        result = PaperDetail.model_validate({**self.paper(), 'doi': '10.1234/example'})
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.api.knowledge.service.get_paper', new=AsyncMock(return_value=result),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                response = await client.get('/api/v2/agent/internal/knowledge/papers/paper-knowledge-editing',
                    headers={'Authorization': 'Bearer test-knowledge-token'})
        self.assertEqual(response.status_code, 200, response.text)
        wire = KnowledgePaperDetailWire.model_validate(response.json())
        self.assertEqual(wire.doi, '10.1234/example')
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
        profile = self.scholar()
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

    def _openalex_topic(self):
        return OpenAlexTopic.model_validate({
            'id': 'T10001',
            'imagePath': '/api/v1/topics/t1.png',
            'nameZh': '图神经网络',
            'nameEn': 'Graph Neural Networks',
            'descriptionZh': '图结构深度学习',
            'descriptionEn': 'Deep learning on graphs',
            'category': 'subfield-1',
            'category_name': 'Artificial Intelligence',
            'subjectQuery': 'graph neural networks',
            'paperCount': 0,
            'enabled': False,
        })

    async def test_topic_endpoints_return_agent_wire(self):
        topic = self._openalex_topic()
        catalog = OpenAlexTopicListResponse(items=[topic], total=1, categories=[])
        papers_page = PaperBrowseResponse(
            results=[PaperSearchResult.model_validate(self.paper())],
            total=1, limit=5, offset=0,
        )
        with patch.dict('os.environ', {'AGENT_SERVICE_TOKEN': 'test-knowledge-token'}), patch(
            'app.services.topics.openalex.openalex_topics.list_topics', new=AsyncMock(return_value=catalog),
        ), patch(
            'app.services.topics.openalex.openalex_topics.get_topic', new=AsyncMock(return_value=topic),
        ), patch(
            'app.services.topics.openalex.openalex_topics.papers', new=AsyncMock(return_value=papers_page),
        ):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                s_resp = await client.get(
                    '/api/v2/agent/internal/knowledge/topics/search',
                    params={'q': 'Graph Neural 论文', 'limit': 10, 'offset': 0},
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
                d_resp = await client.get(
                    '/api/v2/agent/internal/knowledge/topics/T10001',
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
                p_resp = await client.get(
                    '/api/v2/agent/internal/knowledge/topics/T10001/papers',
                    params={'limit': 5, 'offset': 0},
                    headers={'Authorization': 'Bearer test-knowledge-token'},
                )
        self.assertEqual(s_resp.status_code, 200, s_resp.text)
        s_wire = KnowledgeTopicSearchResponseWire.model_validate(s_resp.json())
        self.assertEqual(s_wire.items[0].level, 'topic')
        self.assertEqual(s_wire.items[0].paper_count, 0)
        self.assertFalse(s_wire.items[0].matching_enabled)
        self.assertNotIn('subjectQuery', s_resp.json()['items'][0])

        self.assertEqual(d_resp.status_code, 200, d_resp.text)
        d_wire = KnowledgeTopicWire.model_validate(d_resp.json())
        self.assertEqual(d_wire.taxonomy, 'openalex')

        self.assertEqual(p_resp.status_code, 200, p_resp.text)
        p_wire = KnowledgeTopicPapersResponseWire.model_validate(p_resp.json())
        self.assertEqual(p_wire.items[0].id, 'paper-knowledge-editing')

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
