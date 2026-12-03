"""External bibliography extraction and final References; no real network/model calls."""
import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from agent_app import AgentRuntime, Finish, StopReason, TextDelta, ToolCallEvent
from agent_app.capabilities.fetch_url import fetch_url_tool
from agent_app.capabilities.html import html_metadata, text_abstract
from agent_app.capabilities.reference_adapters import paper_detail_references, paper_search_references, web_search_references
from agent_app.execution.references import ReferenceRegistry, source_reference
from agent_app.capabilities.read_paper import read_paper_tool
from agent_app.execution.message_stream import MessageStream
from agent_app.execution.tools import ToolRegistry
from agent_app.execution.types import ToolCall
from agent_app.integrations.paper_resource.agent_sources import arxiv_abstract_url
from agent_app.integrations.public_web import security
from tests.unit.test_agent import FakeProvider


ABSTRACT_URL = 'https://arxiv.org/abs/1706.03762'
PDF_URL = 'https://arxiv.org/pdf/1706.03762v7'
ABSTRACT = b'''<html><head><meta charset="utf-8">
<title>Generic browser title</title>
<meta name="citation_title" content="Attention Is All You Need">
<meta name="citation_author" content="First Author">
<meta name="citation_author" content="Second Author">
<meta name="citation_author" content="First Author">
<meta name="citation_date" content="2017/06/12">
<meta name="citation_doi" content="https://doi.org/10.1234/fixture">
<meta name="citation_abstract" content="A declared abstract from the original paper.">
</head><body><main>Abstract evidence.</main></body></html>'''
ADDRESSES = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP,
              '', ('203.0.113.10', 443))]


class HtmlMetadataTests(unittest.TestCase):
    def test_abstract_meta_priority_and_labelled_body_fallback(self):
        self.assertEqual(html_metadata(b'<meta name="og:description" content="OG"><meta name="DC.Description" content="DC"><meta name="citation_abstract" content="Citation">')['abstract'], 'Citation')
        self.assertEqual(html_metadata(b'<meta property="og:description" content="OG"><meta name="DC.Description" content="DC">')['abstract'], 'DC')
        self.assertEqual(html_metadata(b'<meta property="og:description" content="OG">')['abstract'], 'OG')
        self.assertEqual(html_metadata(b'<meta name="citation_abstract" content="&lt;p&gt;&lt;/p&gt;"><section id="abstract">Body fallback.</section>')['abstract'], 'Body fallback.')
        self.assertEqual(html_metadata(b'<meta name="citation_title" content="Paper"><section id="abstract"><h2>Abstract</h2><p>A labelled body abstract.</p></section>')['abstract'], 'A labelled body abstract.')
        self.assertEqual(html_metadata(b'<h2>Abstract</h2><p>First abstract paragraph.</p><p>Second paragraph.</p><h2>Introduction</h2><p>Not abstract.</p>')['abstract'], 'First abstract paragraph. Second paragraph.')
        self.assertNotIn('abstract', html_metadata(b'<meta name="citation_title" content="Paper"><article><p>Introduction without an abstract.</p></article>'))
        excerpt = 'An actual leading article paragraph used as the webpage excerpt, without generating a new summary.'
        self.assertEqual(html_metadata(f'<main><p>{excerpt}</p></main>'.encode())['abstract'], excerpt)
        self.assertEqual(text_abstract('Title\nAbstract\nA PDF abstract across\ntwo lines.\n1 Introduction\nNot abstract.'), 'A PDF abstract across two lines.')
        self.assertEqual(text_abstract('This document has no abstract heading.'), '')

    def test_library_and_search_adapters_preserve_abstract(self):
        item = {'paper_id': 'paper:opaque', 'title': 'Paper', 'abstract': 'Library abstract'}
        for result in (paper_detail_references(json.dumps(item)), paper_search_references(json.dumps({'results': [item]}))):
            self.assertEqual(result.references[0].abstract, 'Library abstract')
        result = web_search_references(json.dumps([{'title': 'Page', 'url': 'https://example.org/page', 'snippet': 'Search excerpt'}]))
        self.assertEqual(result.references[0].abstract, 'Search excerpt')
        self.assertEqual(result.references[0].type, 'webpage')

    def test_empty_or_external_abstract_does_not_erase_library_abstract(self):
        known = source_reference(type='paper', title='Known', entity_id='paper:opaque', url=PDF_URL, abstract='Library abstract')
        registry = ReferenceRegistry([known])
        for abstract in ('', '  ', 'External abstract'):
            result, _ = registry.upsert(source_reference(type='paper', title='Known', url=PDF_URL, abstract=abstract))
            self.assertEqual(result.abstract, 'Library abstract')

    def test_declared_bibliography_takes_priority_over_browser_title(self):
        metadata = html_metadata(ABSTRACT)
        self.assertEqual(metadata, {
            'title': 'Attention Is All You Need', 'authors': ['First Author', 'Second Author'],
            'year': 2017, 'doi': '10.1234/fixture', 'document_type': 'paper',
            'abstract': 'A declared abstract from the original paper.',
        })
        self.assertNotIn('venue', metadata)  # Never infer a conference from a preprint.

    def test_dublin_core_and_optional_fields(self):
        metadata = html_metadata(b'''<head><meta name="DC.Title" content="Declared title">
            <meta name="DC.Creator" content="Surname, Firstname">
            <meta name="DC.Date" content="2025-03-01">
            <meta name="citation_conference_title" content="Fixture Conference">
            <meta name="DC.Identifier" content="arxiv:1234.56789">
            <meta name="DC.Identifier" content="doi:10.1234/valid"></head>''')
        self.assertEqual(metadata['title'], 'Declared title')
        self.assertEqual(metadata['authors'], ['Surname, Firstname'])
        self.assertEqual(metadata['year'], 2025)
        self.assertEqual(metadata['venue'], 'Fixture Conference')
        self.assertEqual(metadata['doi'], '10.1234/valid')

    def test_title_fallback_and_invalid_or_missing_fields(self):
        metadata = html_metadata(b'''<title> Page &amp; title </title>
            <meta name="citation_date" content="unknown">
            <meta name="citation_doi" content="not-a-doi">''')
        self.assertEqual(metadata, {'title': 'Page & title'})
        self.assertEqual(html_metadata(b''), {})
        self.assertEqual(html_metadata(b'<main>Body author: do not infer</main>'), {})

    def test_arxiv_identity_accepts_only_official_document_paths(self):
        for url in (PDF_URL, PDF_URL + '.pdf', ABSTRACT_URL,
                    'https://export.arxiv.org/pdf/1706.03762v2.pdf?download=1'):
            self.assertEqual(arxiv_abstract_url(url), ABSTRACT_URL)
        self.assertEqual(arxiv_abstract_url('https://arxiv.org/pdf/hep-th/9901001v3.pdf'),
                         'https://arxiv.org/abs/hep-th/9901001')
        for url in ('https://arxiv.org.example.test/pdf/1706.03762',
                    'https://example.test/arxiv.org/pdf/1706.03762',
                    'https://user@arxiv.org/abs/1706.03762',
                    'ftp://arxiv.org/pdf/1706.03762', 'https://arxiv.org/help',
                    'https://arxiv.org:9000/pdf/1706.03762'):
            self.assertIsNone(arxiv_abstract_url(url))


class ExternalReferenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_pdf_abstract_without_html_metadata_and_outside_requested_pages(self):
        registry = ToolRegistry([read_paper_tool(transport=httpx.MockTransport(lambda request:
            httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'PDF fixture')))])
        pages = ['Title\nAbstract\nA real PDF abstract.\n1 Introduction\nBody.', 'Methods evidence.']
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('Paper', pages, 2)):
            result = await registry.dispatch(ToolCall('pdf', 'read_paper', {'url': 'https://papers.example/paper.pdf', 'page_from': 2}))
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(result.references[0].abstract, 'A real PDF abstract.')
        self.assertIn('Methods evidence.', json.loads(result.content)['text'])

    async def dispatch(self, registry, url, name='read_paper'):
        return await registry.dispatch(ToolCall('read', name, {'url': url}))

    async def test_html_tools_expose_real_bibliography_as_reference_fields(self):
        for factory in (fetch_url_tool, read_paper_tool):
            with self.subTest(tool=factory.__name__):
                tool = factory(transport=httpx.MockTransport(lambda request:
                    httpx.Response(200, headers={'content-type': 'text/html'}, content=ABSTRACT)))
                registry = ToolRegistry([tool])
                with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES):
                    result = await self.dispatch(registry, 'https://papers.example/article', tool.spec.name)
                self.assertFalse(result.is_error, result.content)
                reference = result.references[0]
                self.assertEqual(reference.type, 'paper')
                self.assertEqual(reference.title, 'Attention Is All You Need')
                self.assertEqual(reference.authors, ['First Author', 'Second Author'])
                self.assertEqual(reference.year, 2017)
                self.assertEqual(reference.doi, '10.1234/fixture')
                self.assertIsNone(reference.entity_id)
                self.assertIsNone(reference.venue)
                self.assertEqual(reference.abstract, 'A declared abstract from the original paper.')

    async def test_abstract_then_pdf_reuses_metadata_and_one_reference(self):
        requested = []

        def handler(request):
            requested.append(str(request.url))
            return httpx.Response(200, headers={'content-type': 'application/pdf' if '/pdf/' in request.url.path else 'text/html'},
                                  content=b'fixture PDF' if '/pdf/' in request.url.path else ABSTRACT)

        registry = ToolRegistry([read_paper_tool(transport=httpx.MockTransport(handler))])
        stream = MessageStream(lambda *_: None, model='mock')
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
            abstract = await self.dispatch(registry, ABSTRACT_URL)
            pdf = await self.dispatch(registry, PDF_URL)
        self.assertEqual(requested, [ABSTRACT_URL, PDF_URL])
        for result in (abstract, pdf):
            self.assertFalse(result.is_error, result.content)
            stream.register_candidates(result.references)
            stream.append(f'结论 [[cite:{result.references[0].id}]]。')
        message = stream.finish('done', duration_ms=1)
        self.assertEqual(len(message.references), 1)
        self.assertEqual(message.references[0].title, 'Attention Is All You Need')
        self.assertEqual(message.references[0].year, 2017)
        self.assertIn('PDF evidence', json.loads(pdf.content)['text'])

    async def test_direct_pdf_gets_metadata_once_then_reuses_it(self):
        requested = []

        def handler(request):
            requested.append(str(request.url))
            return httpx.Response(200, headers={'content-type': 'text/html' if '/abs/' in request.url.path else 'application/pdf'},
                                  content=ABSTRACT if '/abs/' in request.url.path else b'fixture PDF')

        registry = ToolRegistry([read_paper_tool(transport=httpx.MockTransport(handler))])
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
            first = await self.dispatch(registry, PDF_URL)
            second = await self.dispatch(registry, PDF_URL)
        self.assertEqual(requested, [PDF_URL, ABSTRACT_URL, PDF_URL])
        self.assertEqual(first.references, second.references)
        self.assertEqual(first.references[0].title, 'Attention Is All You Need')

    async def test_known_library_metadata_needs_no_abstract_request(self):
        class Knowledge:
            calls = 0

            async def get_paper(self, identifier):
                self.calls += 1
                return SimpleNamespace(title='Library title', authors=['Library author'], year=2017,
                                       venue='Library venue', pdf_url=PDF_URL)

        requested = []

        def handler(request):
            requested.append(str(request.url))
            return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'fixture PDF')

        knowledge = Knowledge()
        registry = ToolRegistry([read_paper_tool(knowledge=knowledge, transport=httpx.MockTransport(handler))])
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
            result = await registry.dispatch(ToolCall('known', 'read_paper', {'paper_id': 'paper:known'}))
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(requested, [PDF_URL])
        self.assertEqual(knowledge.calls, 1)
        self.assertEqual(result.references[0].entity_id, 'paper:known')
        self.assertEqual(result.references[0].title, 'Library title')
        self.assertEqual(result.references[0].venue, 'Library venue')

    async def test_runtime_final_message_keeps_external_metadata_without_model_json(self):
        from agent_app.execution.references import source_reference
        source = source_reference(type='paper', title='Attention Is All You Need', url=PDF_URL,
                                  authors=['First Author', 'Second Author'], year=2017, doi='10.1234/fixture',
                                  abstract='A declared abstract from the original paper.')
        provider = FakeProvider([
            [ToolCallEvent(ToolCall('pdf', 'read_paper', {'url': PDF_URL})), Finish(StopReason.TOOL_CALLS)],
            [TextDelta(f'正文 [[cite:{source.id}]]。再次引用 [[cite:{source.id}]]。'), Finish(StopReason.STOP)],
        ])

        def handler(request):
            return httpx.Response(200, headers={'content-type': 'text/html' if '/abs/' in request.url.path else 'application/pdf'},
                                  content=ABSTRACT if '/abs/' in request.url.path else b'fixture PDF')

        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
            result = await AgentRuntime(provider=provider, tools=[read_paper_tool(
                transport=httpx.MockTransport(handler))]).run('Read the external paper')
        self.assertEqual(result.message.references, [source])
        self.assertEqual(len(provider.requests), 2)  # Ordinary tool/result cycle; no metadata LLM call.
        self.assertNotIn('invalid_citations', result.message.metadata)

    async def test_empty_library_fields_do_not_erase_external_enrichment(self):
        class Knowledge:
            async def get_paper(self, identifier):
                return SimpleNamespace(title='Library title', authors=[], year=None, pdf_url=PDF_URL)

        def handler(request):
            return httpx.Response(200, headers={'content-type': 'text/html' if '/abs/' in request.url.path else 'application/pdf'},
                                  content=ABSTRACT if '/abs/' in request.url.path else b'fixture PDF')

        registry = ToolRegistry([read_paper_tool(knowledge=Knowledge(), transport=httpx.MockTransport(handler))])
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
            result = await registry.dispatch(ToolCall('known', 'read_paper', {'paper_id': 'paper:known'}))
        self.assertFalse(result.is_error, result.content)
        self.assertEqual(result.references[0].title, 'Library title')
        self.assertEqual(result.references[0].authors, ['First Author', 'Second Author'])
        self.assertEqual(result.references[0].year, 2017)

    async def test_optional_enrichment_failure_keeps_pdf_evidence(self):
        for failure in ('timeout', 'http', 'invalid_metadata', 'oversize', 'blocked_redirect'):
            with self.subTest(failure=failure):
                def handler(request):
                    if '/pdf/' in request.url.path:
                        return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'fixture PDF')
                    if failure == 'timeout':
                        raise httpx.ReadTimeout('mock timeout', request=request)
                    if failure == 'http':
                        return httpx.Response(503)
                    if failure == 'oversize':
                        return httpx.Response(200, headers={'content-length': '1000001'}, content=b'oversize')
                    if failure == 'blocked_redirect':
                        return httpx.Response(302, headers={'location': 'http://127.0.0.1/private'})
                    return httpx.Response(200, content=b'<title>Access denied</title>')

                registry = ToolRegistry([read_paper_tool(transport=httpx.MockTransport(handler))])
                with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                        patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('', ['PDF evidence'], 1)):
                    result = await self.dispatch(registry, PDF_URL)
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(result.references[0].title, PDF_URL)
                self.assertIsNone(result.references[0].authors)
                self.assertIn('PDF evidence', json.loads(result.content)['text'])

    async def test_non_arxiv_pdf_does_not_trigger_external_metadata_requests(self):
        requested = []

        def handler(request):
            requested.append(str(request.url))
            return httpx.Response(200, headers={'content-type': 'application/pdf'}, content=b'fixture PDF')

        registry = ToolRegistry([read_paper_tool(transport=httpx.MockTransport(handler))])
        with patch.object(security.socket, 'getaddrinfo', return_value=ADDRESSES), \
                patch('agent_app.capabilities.read_paper._pdf_pages', return_value=('Actual PDF title', ['Evidence'], 1)):
            result = await self.dispatch(registry, 'https://papers.example/paper.pdf')
        self.assertEqual(requested, ['https://papers.example/paper.pdf'])
        self.assertEqual(result.references[0].title, 'Actual PDF title')

    async def test_rich_existing_reference_survives_a_later_url_fallback(self):
        from agent_app.execution.references import source_reference
        stream = MessageStream(lambda *_: None, model='mock')
        rich = source_reference(type='paper', title='Real title', authors=['Known author'], year=2017, url=ABSTRACT_URL)
        sparse = source_reference(type='paper', title=PDF_URL, url=PDF_URL)
        stream.register_candidates([rich, sparse])
        stream.append(f'正文 [[cite:{sparse.id}]]')
        self.assertEqual(stream.finish('done', duration_ms=1).references[0].title, 'Real title')
