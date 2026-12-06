"""Scholar knowledge wire contract validation tests."""
import unittest

from pydantic import ValidationError

from agent_contracts import (
    KnowledgeFundingSearchResponseWire, KnowledgeFundingWire,
    KnowledgeScholarPapersResponseWire, KnowledgeScholarProfileWire,
    KnowledgeScholarSearchResponseWire, KnowledgeTopicPapersResponseWire,
    KnowledgeTopicSearchResponseWire, KnowledgeTopicWire,
)


class KnowledgeScholarContractTests(unittest.TestCase):
    def test_scholar_profile_preserves_zero_and_null_metrics(self):
        wire = KnowledgeScholarProfileWire.model_validate({
            'scholar_id': 'scholar:123',
            'name_zh': '张三',
            'name_en': 'San Zhang',
            'avatar_path': '/api/v1/knowledge/scholar-avatar?path=avatars%2F123.png',
            'affiliations': [{'institution': 'THU', 'position': 'Professor'}],
            'topics': ['LLM', 'Agent'],
            'bio_zh': '简介',
            'bio_en': None,
            'metrics': {
                'source_work_count': 0,
                'citation_count': 42,
                'h_index': 0,
                'i10_index': None,
            },
        })
        self.assertEqual(wire.scholar_id, 'scholar:123')
        self.assertEqual(wire.metrics.source_work_count, 0)
        self.assertEqual(wire.metrics.h_index, 0)
        self.assertIsNone(wire.metrics.i10_index)

    def test_scholar_profile_rejects_negative_metrics_and_extra_fields(self):
        with self.assertRaises(ValidationError):
            KnowledgeScholarProfileWire.model_validate({
                'scholar_id': 'scholar:123',
                'metrics': {'h_index': -1},
            })
        with self.assertRaises(ValidationError):
            KnowledgeScholarProfileWire.model_validate({
                'scholar_id': 'scholar:123',
                'unexpected': 'value',
            })

    def test_scholar_search_and_papers_responses(self):
        search = KnowledgeScholarSearchResponseWire.model_validate({
            'items': [{'scholar_id': 'scholar:1', 'name_en': 'Ada'}],
            'limit': 10,
            'offset': 0,
            'total': 1,
            'has_more': False,
        })
        self.assertEqual(len(search.items), 1)
        papers = KnowledgeScholarPapersResponseWire.model_validate({
            'items': [{
                'id': 'paper:1',
                'title': 'Paper One',
                'doi': '10.1000/test',
                'provenance': {'provider': 'knowledge-base'},
            }],
            'limit': 10,
            'offset': 0,
            'total': 1,
            'has_more': False,
        })
        self.assertEqual(papers.items[0].id, 'paper:1')


class KnowledgeTopicAndFundingContractTests(unittest.TestCase):
    def test_topic_wire_preserves_zero_and_rejects_extra_or_negative(self):
        wire = KnowledgeTopicWire.model_validate({
            'id': 'topic:1',
            'name_zh': '大语言模型',
            'name_en': 'Large Language Models',
            'taxonomy': 'openalex',
            'level': 'topic',
            'description_zh': '描述',
            'description_en': None,
            'image_path': None,
            'matching_enabled': False,
            'paper_count': 0,
        })
        self.assertEqual(wire.paper_count, 0)
        self.assertFalse(wire.matching_enabled)

        search = KnowledgeTopicSearchResponseWire.model_validate({
            'items': [wire.model_dump(mode='json')],
            'limit': 10,
            'offset': 0,
            'total': 1,
            'has_more': False,
        })
        self.assertEqual(len(search.items), 1)

        papers = KnowledgeTopicPapersResponseWire.model_validate({
            'items': [{'id': 'paper:1', 'title': 'T1', 'provenance': {'provider': 'knowledge-base'}}],
            'limit': 10,
            'offset': 0,
            'total': 1,
            'has_more': False,
        })
        self.assertEqual(papers.items[0].id, 'paper:1')

        with self.assertRaises(ValidationError):
            KnowledgeTopicWire.model_validate({
                'id': 'topic:1',
                'taxonomy': 'openalex',
                'paper_count': -1,
            })
        with self.assertRaises(ValidationError):
            KnowledgeTopicWire.model_validate({
                'id': 'topic:1',
                'taxonomy': 'openalex',
                'paper_count': 0,
                'occurrenceId': 'occ-1',
            })

    def test_funding_wire_preserves_zero_vs_null_and_rejects_extra(self):
        wire = KnowledgeFundingWire.model_validate({
            'funding_id': 'fund:nsfc-1',
            'name': '国家自然科学基金面上项目',
            'funding_type': 'nsfc',
            'program_category': '面上项目',
            'navigation_categories': ['信息科学部'],
            'paper_count': 0,
        })
        self.assertEqual(wire.paper_count, 0)

        wire_null = KnowledgeFundingWire.model_validate({
            'funding_id': 'fund:nsfc-2',
            'name': '青年科学基金项目',
            'paper_count': None,
        })
        self.assertIsNone(wire_null.paper_count)

        resp = KnowledgeFundingSearchResponseWire.model_validate({
            'items': [wire.model_dump(mode='json')],
            'limit': 10,
            'offset': 0,
            'total': None,
            'has_more': False,
        })
        self.assertEqual(len(resp.items), 1)

        with self.assertRaises(ValidationError):
            KnowledgeFundingWire.model_validate({
                'funding_id': 'fund:1',
                'name': 'Test',
                'amount': 500000,
            })
