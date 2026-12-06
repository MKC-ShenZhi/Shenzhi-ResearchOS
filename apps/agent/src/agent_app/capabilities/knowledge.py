"""Knowledge Tools backed by Backend-owned Knowledge services."""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from agent_app.errors import BusinessError
from agent_app.execution.tools import Tool, ToolOutput, tool
from agent_app.integrations.backend.knowledge import BackendKnowledgeClient
from agent_app.capabilities.reference_adapters import paper_search_references, paper_detail_references

ABSTRACT_CHARS = 300
MAX_SEARCH_LIMIT = 20


def knowledge_tools(client: BackendKnowledgeClient | None = None) -> list[Tool]:
    knowledge = client or BackendKnowledgeClient()

    class SearchArgs(BaseModel):
        query: str
        limit: int = 10
        year_from: int | None = None
        year_to: int | None = None
        venue: str | None = None
        keyword: str | None = None

    class PaperArgs(BaseModel):
        paper_id: str

    class GraphArgs(BaseModel):
        paper_id: str
        depth: int = 1

    class ScholarSearchArgs(BaseModel):
        query: str
        limit: int = 10
        offset: int = 0

    class ScholarArgs(BaseModel):
        scholar_id: str

    class ScholarPapersArgs(BaseModel):
        scholar_id: str
        limit: int = 10
        offset: int = 0

    class TopicSearchArgs(BaseModel):
        query: str
        limit: int = 10
        offset: int = 0

    class TopicArgs(BaseModel):
        topic_id: str

    class TopicPapersArgs(BaseModel):
        topic_id: str
        limit: int = 10
        offset: int = 0

    class FundingSearchArgs(BaseModel):
        query: str
        limit: int = 10
        offset: int = 0

    class FundingPapersArgs(BaseModel):
        funding: str
        limit: int = 10

    def _truncate_text(text: str | None) -> str | None:
        if text is None:
            return None
        return text[:ABSTRACT_CHARS] + ('…' if len(text) > ABSTRACT_CHARS else '')

    def _project_scholar(item: dict[str, Any], *, truncate_bio: bool = False) -> dict[str, Any]:
        raw_affs = item.get('affiliations')
        affiliations = (
            [{'institution': aff.get('institution'), 'position': aff.get('position')} for aff in raw_affs]
            if isinstance(raw_affs, list) else None
        )
        raw_metrics = item.get('metrics')
        metrics = (
            {key: raw_metrics.get(key) for key in ('source_work_count', 'citation_count', 'h_index', 'i10_index')}
            if isinstance(raw_metrics, dict) else None
        )
        topics = list(item.get('topics') or [])
        if truncate_bio:
            topics = topics[:3]
        bio_zh = item.get('bio_zh')
        bio_en = item.get('bio_en')
        if truncate_bio:
            bio_zh = _truncate_text(bio_zh)
            bio_en = _truncate_text(bio_en)
        return {
            'scholar_id': item.get('scholar_id'),
            'name_zh': item.get('name_zh'),
            'name_en': item.get('name_en'),
            'avatar_path': item.get('avatar_path'),
            'affiliations': affiliations,
            'topics': topics,
            'bio_zh': bio_zh,
            'bio_en': bio_en,
            'metrics': metrics,
        }

    def _project_topic(item: dict[str, Any], *, truncate_desc: bool = False) -> dict[str, Any]:
        desc_zh = item.get('description_zh')
        desc_en = item.get('description_en')
        if truncate_desc:
            desc_zh = _truncate_text(desc_zh)
            desc_en = _truncate_text(desc_en)
        return {
            'id': item.get('id'),
            'name_zh': item.get('name_zh'),
            'name_en': item.get('name_en'),
            'taxonomy': item.get('taxonomy'),
            'level': item.get('level'),
            'description_zh': desc_zh,
            'description_en': desc_en,
            'image_path': item.get('image_path'),
            'matching_enabled': item.get('matching_enabled'),
            'paper_count': item.get('paper_count'),
        }

    def _project_funding(item: dict[str, Any]) -> dict[str, Any]:
        nav = item.get('navigation_categories')
        return {
            'funding_id': item.get('funding_id'),
            'name': item.get('name'),
            'funding_type': item.get('funding_type'),
            'program_category': item.get('program_category'),
            'navigation_categories': list(nav) if isinstance(nav, list) else None,
            'paper_count': item.get('paper_count'),
        }

    def _cap_results_json(output: dict[str, Any], results: list[dict[str, Any]]) -> str:
        serialized = json.dumps(output, ensure_ascii=False)
        while len(serialized) > 7500 and results:
            results.pop()
            output['omitted'] = output.get('omitted', 0) + 1
            serialized = json.dumps(output, ensure_ascii=False)
        return serialized

    def brief(result: dict[str, Any]) -> dict[str, Any]:
        abstract = result.get('abstract') or ''
        authors = [a.strip() for a in (result.get('authors') or []) if isinstance(a, str) and a.strip()][:8]
        raw_venue = result.get('venue')
        venue = raw_venue.strip() if isinstance(raw_venue, str) and raw_venue.strip() else None
        return {
            'paper_id': result.get('id'), 'title': result.get('title'),
            'abstract': abstract[:ABSTRACT_CHARS] + ('…' if len(abstract) > ABSTRACT_CHARS else ''),
            'authors': authors, 'year': result.get('year'),
            'venue': venue, 'keywords': (result.get('keywords') or [])[:5],
        }

    @tool(name='paper_search',
          description='检索 CS/AI 论文知识库，可按年份、venue 和关键词过滤；换角度检索扩大覆盖。',
          params=SearchArgs, timeout_s=90.0, reference_adapter=paper_search_references)
    async def paper_search(args: SearchArgs) -> ToolOutput:
        payload: dict[str, Any] = {
            'query': args.query, 'topK': max(1, min(args.limit, MAX_SEARCH_LIMIT)),
        }
        if args.year_from is not None:
            payload['yearFrom'] = args.year_from
        if args.year_to is not None:
            payload['yearTo'] = args.year_to
        if args.venue:
            payload['venue'] = [args.venue]
        if args.keyword:
            payload['keyword'] = [args.keyword]
        response = await knowledge.search(payload)
        results = [brief(item) for item in response.get('results', [])]
        output: dict[str, Any] = {
            'results': results,
            'sparse': len(results) < max(1, min(args.limit, MAX_SEARCH_LIMIT)),
        }
        serialized = json.dumps(output, ensure_ascii=False)
        while len(serialized) > 7500 and results:
            results.pop()
            output['omitted'] = output.get('omitted', 0) + 1
            serialized = json.dumps(output, ensure_ascii=False)
        # Keep model-visible briefs/budget unchanged; complete source abstracts
        # travel through the existing ToolOutput metadata, not an extra lookup.
        return paper_search_references(serialized, abstracts={item.get('id'): item.get('abstract')
                                                              for item in response.get('results', [])})

    @tool(name='paper_detail',
          description='按 paper_id 获取论文完整摘要、作者、DOI 和 PDF 地址。',
          params=PaperArgs, timeout_s=90.0, reference_adapter=paper_detail_references)
    async def paper_detail(args: PaperArgs) -> ToolOutput:
        try:
            detail = await knowledge.get_paper(args.paper_id)
        except Exception as exc:
            raise BusinessError(20004, f'知识库无 {args.paper_id} 的详情；可换关键词重查或搜索公开页面') from exc
        payload = brief(vars(detail))
        payload.update({key: getattr(detail, key, None) for key in
                        ('doi', 'pdf_url', 'citation_count', 'reference_count')})
        return paper_detail_references(json.dumps(payload, ensure_ascii=False),
                                       abstracts={args.paper_id: getattr(detail, 'abstract', None)})

    @tool(name='citation_graph',
          description='返回论文引用邻域与主题标签；若没有 CITES 边，改用 paper_search 追后续工作。',
          params=GraphArgs, timeout_s=90.0)
    async def citation_graph(args: GraphArgs) -> str:
        graph = await knowledge.get_graph(args.paper_id, depth=max(1, min(args.depth, 3)))
        nodes = graph.get('nodes') or []
        titles = {node.get('id'): node.get('label', '') for node in nodes}
        cites = [edge for edge in graph.get('edges', [])
                 if str(edge.get('relation', '')).upper() == 'CITES']
        payload = {
            'root_id': graph.get('rootId'), 'citations_available': bool(cites),
            'backward': [{'paper_id': edge.get('targetId'),
                          'title': titles.get(edge.get('targetId'), '')}
                         for edge in cites if edge.get('sourceId') == graph.get('rootId')][:20],
            'forward': [{'paper_id': edge.get('sourceId'),
                         'title': titles.get(edge.get('sourceId'), '')}
                        for edge in cites if edge.get('targetId') == graph.get('rootId')][:20],
            'topics': [node.get('label') for node in nodes
                       if str(node.get('kind', '')).lower() == 'topic'][:10],
        }
        if not cites:
            payload['note'] = '当前知识库不提供引用关系（CITES），请用 paper_search 查询后续与批评工作。'
        return json.dumps(payload, ensure_ascii=False)

    @tool(name='scholar_search',
          description='按姓名、机构或研究方向检索学者知识库，返回学者稳定 scholar_id、单位、主题和学术指标。',
          params=ScholarSearchArgs, timeout_s=90.0)
    async def scholar_search(args: ScholarSearchArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        clamped_offset = max(0, args.offset)
        response = await knowledge.search_scholars(args.query, limit=clamped_limit, offset=clamped_offset)
        results = [_project_scholar(item, truncate_bio=True) for item in response.get('items', [])]
        output: dict[str, Any] = {
            'results': results,
            'sparse': len(results) < clamped_limit,
            'has_more': bool(response.get('has_more', False)),
            'total': response.get('total'),
        }
        return _cap_results_json(output, results)

    @tool(name='scholar_detail',
          description='按 scholar_id 获取学者完整档案，包括中英文姓名、头像路径、全部单位任职、研究主题、简介与学术指标。',
          params=ScholarArgs, timeout_s=90.0)
    async def scholar_detail(args: ScholarArgs) -> str:
        try:
            detail = await knowledge.get_scholar(args.scholar_id)
        except Exception as exc:
            raise BusinessError(20004, f'知识库无 {args.scholar_id} 的学者详情；可换姓名/机构关键词重查或搜索公开页面') from exc
        return json.dumps(_project_scholar(detail, truncate_bio=False), ensure_ascii=False)

    @tool(name='scholar_papers',
          description='按 scholar_id 分页获取学者的论文列表，支持 limit 与 offset 分页。',
          params=ScholarPapersArgs, timeout_s=90.0)
    async def scholar_papers(args: ScholarPapersArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        clamped_offset = max(0, args.offset)
        try:
            response = await knowledge.get_scholar_papers(args.scholar_id, limit=clamped_limit, offset=clamped_offset)
        except Exception as exc:
            raise BusinessError(20004, f'获取学者 {args.scholar_id} 的论文列表失败；请核实 scholar_id 或改用 paper_search') from exc
        results = []
        for item in response.get('items', []):
            entry = brief(item)
            entry['doi'] = item.get('doi')
            entry['citation_count'] = item.get('citation_count')
            results.append(entry)
        output: dict[str, Any] = {
            'scholar_id': args.scholar_id,
            'results': results,
            'has_more': bool(response.get('has_more', False)),
            'total': response.get('total'),
        }
        return _cap_results_json(output, results)

    @tool(name='topic_search',
          description='检索研究主题目录（仅返回具体 topic 节点），支持按中英文名称、描述或分类关键词查询。',
          params=TopicSearchArgs, timeout_s=90.0)
    async def topic_search(args: TopicSearchArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        clamped_offset = max(0, args.offset)
        response = await knowledge.search_topics(args.query, limit=clamped_limit, offset=clamped_offset)
        results = [_project_topic(item, truncate_desc=True) for item in response.get('items', [])]
        output: dict[str, Any] = {
            'results': results,
            'sparse': len(results) < clamped_limit,
            'has_more': bool(response.get('has_more', False)),
            'total': response.get('total'),
        }
        return _cap_results_json(output, results)

    @tool(name='topic_detail',
          description='按 topic_id 获取研究主题完整详情，包含中英文名称、taxonomy、level、完整描述、图片路径与论文数。',
          params=TopicArgs, timeout_s=90.0)
    async def topic_detail(args: TopicArgs) -> str:
        try:
            detail = await knowledge.get_topic(args.topic_id)
        except Exception as exc:
            raise BusinessError(20004, f'知识库无 {args.topic_id} 的主题详情；可换关键词重查') from exc
        return json.dumps(_project_topic(detail, truncate_desc=False), ensure_ascii=False)

    @tool(name='topic_papers',
          description='按 topic_id 分页获取该研究主题下的关联论文列表。',
          params=TopicPapersArgs, timeout_s=90.0)
    async def topic_papers(args: TopicPapersArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        clamped_offset = max(0, args.offset)
        try:
            response = await knowledge.get_topic_papers(args.topic_id, limit=clamped_limit, offset=clamped_offset)
        except Exception as exc:
            raise BusinessError(20004, f'获取主题 {args.topic_id} 的论文列表失败；请核实 topic_id') from exc
        results = [brief(item) for item in response.get('items', [])]
        output: dict[str, Any] = {
            'topic_id': args.topic_id,
            'results': results,
            'has_more': bool(response.get('has_more', False)),
            'total': response.get('total'),
        }
        return _cap_results_json(output, results)

    @tool(name='funding_search',
          description='按基金名称、批准号或资助机构关键词检索科研资助候选实体，返回稳定 funding_id 与关联论文数。',
          params=FundingSearchArgs, timeout_s=90.0)
    async def funding_search(args: FundingSearchArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        clamped_offset = max(0, args.offset)
        response = await knowledge.search_fundings(args.query, limit=clamped_limit, offset=clamped_offset)
        results = [_project_funding(item) for item in response.get('items', [])]
        output: dict[str, Any] = {
            'results': results,
            'sparse': len(results) < clamped_limit,
            'has_more': bool(response.get('has_more', False)),
            'total': response.get('total'),
        }
        return _cap_results_json(output, results)

    @tool(name='funding_papers',
          description='按基金名称或基金编号检索受该基金资助的关联论文列表。',
          params=FundingPapersArgs, timeout_s=90.0)
    async def funding_papers(args: FundingPapersArgs) -> str:
        clamped_limit = max(1, min(args.limit, MAX_SEARCH_LIMIT))
        response = await knowledge.search_by_funding(args.funding, top_k=clamped_limit)
        results = [brief(item) for item in response.get('results', [])]
        output: dict[str, Any] = {
            'funding': args.funding,
            'results': results,
            'sparse': len(results) < clamped_limit,
        }
        return _cap_results_json(output, results)

    return [
        paper_search, paper_detail, citation_graph,
        scholar_search, scholar_detail, scholar_papers,
        topic_search, topic_detail, topic_papers,
        funding_search, funding_papers,
    ]
