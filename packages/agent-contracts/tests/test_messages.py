"""Only the first-stage message contract is accepted at service boundaries."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from agent_contracts import AIMessage, ExecutionReportWire, PlatformEventWire, validate_history
from agent_contracts.messages import AuthorData, FileBlock, FundingData, ImageBlock, KnowledgeEntityBlock, MarkdownBlock, PaperCard, Reference


def message(**overrides):
    return AIMessage(id='m1', created_at=1.0, **overrides)


@pytest.mark.parametrize('kind', ['paper', 'webpage'])
def test_reference_abstract_optional_and_roundtrip(kind):
    for abstract in (None, '', '真实来源返回的摘要。'):
        reference = Reference(id='ref', type=kind, title='Source', abstract=abstract)
        original = message(references=[reference])
        assert AIMessage.model_validate_json(original.model_dump_json()) == original
    with pytest.raises(ValidationError):
        Reference(id='ref', type=kind, title='Source', abstract=42)


def test_other_reference_types_do_not_accept_abstract():
    with pytest.raises(ValidationError):
        Reference(id='ref', type='author', title='Author', abstract='Not a paper or page')


def test_message_round_trip_and_markdown_discriminator():
    original = message(status='done', blocks=[MarkdownBlock(id='b1', content='结果 [[cite:r1]]')],
                       references=[Reference(id='r1', type='paper', title='A paper', year=2026)])
    assert AIMessage.model_validate_json(original.model_dump_json()) == original
    schema = AIMessage.model_json_schema()
    assert schema['properties']['blocks']['items']['discriminator']['mapping'] == {
        'markdown': '#/$defs/MarkdownBlock',
        'image': '#/$defs/ImageBlock',
        'knowledge_entity': '#/$defs/KnowledgeEntityBlock',
        'file': '#/$defs/FileBlock',
    }


@pytest.mark.parametrize('block_type', ['chart', 'graph', 'custom'])
def test_unimplemented_blocks_are_not_part_of_v1(block_type):
    with pytest.raises(ValidationError):
        message(blocks=[{'id': 'b1', 'type': block_type}])


def test_image_block_preserves_optional_fields_and_reference_links():
    block = ImageBlock(id='image', url='/api/v2/agent/assets/session/images/a.png',
                       alt='Architecture', caption='Figure 1', reference_ids=['r1'])
    original = message(blocks=[block], references=[Reference(id='r1', type='paper', title='Paper')])
    assert AIMessage.model_validate_json(original.model_dump_json()) == original
    with pytest.raises(ValidationError):
        message(blocks=[block])
    with pytest.raises(ValidationError):
        message(blocks=[block, block], references=original.references)


def test_file_roundtrip_and_duplicate_block_ids():
    block = FileBlock(id='file1', filename='研究笔记.csv', mime_type='text/csv',
                      url='/api/v2/agent/session/ses_example/file?path=exports%2Fnotes.csv&download=true')
    original = message(blocks=[block])
    assert AIMessage.model_validate_json(original.model_dump_json()) == original
    with pytest.raises(ValidationError):
        message(blocks=[block, block])


@pytest.mark.parametrize('updates', [
    {'id': ' '}, {'filename': ''}, {'filename': '../secret.csv'}, {'filename': 'C:\\notes.csv'},
    {'filename': 'bad\n.csv'}, {'mime_type': 'pdf'}, {'mime_type': '*/*'},
    {'mime_type': 'text/csv; charset=utf-8'}, {'mime_type': 'text/ csv'}, {'mime_type': None},
    {'url': 'file:///srv/secret.csv'}, {'url': 'C:/secret.csv'}, {'url': 'https://example.org/notes.csv'},
    {'url': '//example.org/notes.csv'}, {'url': '/srv/notes.csv'}, {'url': '/api/v2/agent/session/s/file'},
    {'url': '/api/v2/agent/session/s/file?path=../secret.csv'},
    {'url': '/api/v2/agent/session/s/file?path=%2Fetc%2Fpasswd'},
    {'url': '/api/v2/agent/session/s/file?path=C%3A%5Csecret.csv'},
    {'url': '/api/v2/agent/session/s/file?path=a.csv&path=b.csv'},
    {'url': '/api/v2/agent/session/s/file?path=a.csv&owner_id=other'},
    {'url': '/api/v2/agent/session/s/file?path=a.csv#fragment'}, {'size': 12},
])
def test_invalid_file_fields_and_unprotected_urls_rejected(updates):
    with pytest.raises(ValidationError):
        FileBlock.model_validate({'id': 'f', 'type': 'file', 'filename': 'notes.csv', 'mime_type': 'text/csv',
                                  'url': '/api/v2/agent/session/s/file?path=notes.csv', **updates})


def test_paper_card_optional_data_and_roundtrip():
    base = dict(id='paper', entity_type='paper', entity_id='paper:opaque/%2F?x=1', title='A paper')
    for data in (None, {}, {'authors': ['A', 'B'], 'year': 2025, 'venue': 'CoRL', 'abstract': 'Summary'}):
        block = KnowledgeEntityBlock(**base, data=data, reference_ids=['r1'])
        assert data is None or isinstance(block.data, PaperCard)
        original = message(blocks=[block], references=[Reference(id='r1', type='paper', title='A paper')])
        assert AIMessage.model_validate_json(original.model_dump_json()) == original
        with pytest.raises(ValidationError):
            message(blocks=[block])
    assert KnowledgeEntityBlock(**base).data is None


def test_author_data_selection_nulls_zero_and_roundtrip():
    base = dict(id='author', entity_type='author', entity_id='scholar:opaque/%2F?x=1', title='林知远')
    for data in (None, {}, {'name_zh': '林知远', 'name_en': 'Zhi-Yuan Lin',
                           'avatar_path': '/api/v1/knowledge/scholar-avatar?path=portrait.png',
                           'affiliations': [{'institution': '第一机构', 'position': None}, {'position': '教授'}],
                           'topics': ['A', 'B', 'C'], 'bio_zh': None, 'bio_en': 'Biography',
                           'metrics': {'source_work_count': 0, 'citation_count': None, 'h_index': 31}}):
        block = KnowledgeEntityBlock(**base, data=data)
        assert data is None or isinstance(block.data, AuthorData)
        assert 'reference_ids' not in block.model_dump()
        original = message(blocks=[block])
        assert AIMessage.model_validate_json(original.model_dump_json()) == original
    assert KnowledgeEntityBlock(**base).data is None


@pytest.mark.parametrize('reference_ids', [None, [], ['r1']])
def test_author_does_not_define_references_even_if_reference_exists(reference_ids):
    with pytest.raises(ValidationError):
        message(blocks=[dict(id='author', type='knowledge_entity', entity_type='author',
                             entity_id='scholar:opaque', title='Scholar', reference_ids=reference_ids)],
                references=[Reference(id='r1', type='author', title='Scholar')])


@pytest.mark.parametrize('data', [
    {'authors': ['Paper author']}, {'name_zh': 12}, {'affiliations': ['University']},
    {'affiliations': [{'institution': 'University', 'department': 'Unknown'}]},
    {'metrics': {'paper_count': 10}}, {'topics': ['A', 'B', 'C', 'D']}, {'topics': [12]},
    *({'metrics': {key: value}} for key in ('source_work_count', 'citation_count', 'h_index', 'i10_index')
      for value in (-1, 1.5, True, '12')),
    *({'avatar_path': url} for url in ('', 'file:///srv/a.png', 'C:\\a.png', 'javascript:alert(1)',
                                     '//example.org/a.png', 'https://user:pass@example.org/a.png')),
])
def test_invalid_author_data_rejected(data):
    with pytest.raises(ValidationError):
        KnowledgeEntityBlock(id='a', entity_type='author', entity_id='scholar:opaque', title='Scholar', data=data)


def test_funding_data_selection_nulls_zero_and_roundtrip():
    base = dict(id='funding', entity_type='funding', entity_id='funding:opaque/%2F?x=1', title='基金')
    for data in (None, {}, {'funding_type': '上游原始类型', 'program_category': None,
                           'navigation_categories': ['分类', '分类'], 'paper_count': 0},
                 {'paper_count': None}, {'funding_type': '基金项目'}):
        block = KnowledgeEntityBlock(**base, data=data)
        assert data is None or isinstance(block.data, FundingData)
        assert 'reference_ids' not in block.model_dump()
        assert block.model_dump(exclude_unset=True)['data'] == data
        original = message(blocks=[block])
        assert AIMessage.model_validate_json(original.model_dump_json()) == original
    assert KnowledgeEntityBlock(**base).data is None
    assert 'data' not in KnowledgeEntityBlock(**base).model_dump(exclude_unset=True)


@pytest.mark.parametrize('reference_ids', [None, [], ['r1']])
def test_funding_does_not_define_references(reference_ids):
    with pytest.raises(ValidationError):
        message(blocks=[dict(id='funding', type='knowledge_entity', entity_type='funding',
                             entity_id='funding:opaque', title='基金', reference_ids=reference_ids)],
                references=[Reference(id='r1', type='funding', title='基金')])


@pytest.mark.parametrize('data', [
    {'paper_count': -1}, {'paper_count': True}, {'paper_count': '12'}, {'paper_count': 1.5},
    {'funding_type': 1}, {'program_category': []}, {'navigation_categories': '分类'},
    {'navigation_categories': [None]}, {'navigation_categories': [12]},
    {'amount': 10}, {'period': '2025-2026'}, {'principal': '负责人'}, {'reference_ids': []},
    {'authors': []}, {'name_zh': '学者'},
])
def test_invalid_funding_data_rejected(data):
    with pytest.raises(ValidationError):
        KnowledgeEntityBlock(id='f', entity_type='funding', entity_id='funding:opaque', title='基金', data=data)


def test_entity_data_cannot_cross_entity_types():
    for kind, data in [('paper', {'name_en': 'Scholar'}), ('funding', {'name_en': 'Scholar'}), ('topic', {}),
                       ('author', PaperCard()), ('paper', AuthorData()), ('funding', PaperCard()),
                       ('author', FundingData()), ('paper', FundingData())]:
        with pytest.raises(ValidationError):
            KnowledgeEntityBlock(id='entity', entity_type=kind, entity_id='opaque', title='Entity', data=data)


@pytest.mark.parametrize('updates', [
    {'entity_id': ''}, {'entity_id': 123}, {'title': ' '}, {'id': ' '}, {'entity_type': 'unknown'},
    {'data': {'authors': ['A', ' ']}}, {'data': {'authors': 'A'}}, {'data': {'year': True}},
    {'data': {'year': '2025'}}, {'data': {'year': 2025.5}}, {'data': {'year': 999}},
    {'data': {'year': 9999}}, {'data': {'venue': ' '}}, {'data': {'abstract': 3}},
    {'data': {'url': 'https://example.org'}}, {'extra': 1},
    {'entity_type': 'author', 'data': {'authors': ['A']}},
])
def test_invalid_knowledge_entity_data_rejected(updates):
    with pytest.raises(ValidationError):
        KnowledgeEntityBlock.model_validate({
            'id': 'p', 'type': 'knowledge_entity', 'entity_type': 'paper',
            'entity_id': 'paper:opaque', 'title': 'Paper', **updates})


@pytest.mark.parametrize('url', ['', 'javascript:alert(1)', 'data:image/png;base64,AA', 'file:///tmp/a.png',
                                '//example.test/a.png', 'https://', 'https://user:pass@example.test/a.png',
                                'https://example.test/a b.png', '/\\example.test/a.png'])
def test_unsafe_image_resource_urls_are_rejected(url):
    with pytest.raises(ValidationError):
        ImageBlock(id='image', url=url)


@pytest.mark.parametrize('overrides', [
    {'status': 'invented'}, {'schema_version': 2}, {'created_at': float('nan')},
    {'metadata': []}, {'unexpected': 'value'},
    {'blocks': [MarkdownBlock(id='b1'), MarkdownBlock(id='b1')]},
    {'blocks': [MarkdownBlock(id='b1', content='[[cite:missing]]')]},
    {'blocks': [MarkdownBlock(id='b1', content='[[cite:]]')]},
    {'references': [Reference(id='r1', type='webpage', title='a'),
                    Reference(id='r1', type='webpage', title='b')]},
])
def test_invalid_message_rejected(overrides):
    payload = {'id': 'm1', 'created_at': 1.0, **overrides}
    with pytest.raises(ValidationError):
        AIMessage.model_validate(payload)


@pytest.mark.parametrize('content', [
    '`[[cite:example]]`', '```text\n[[cite:example]]\n```',
    '~~~text\n[[cite:example]]\n~~~', '    [[cite:example]]',
    '$[[cite:example]]$', r'\([[cite:example]]\)', r'\[[cite:example]]',
])
def test_literal_citation_examples_do_not_require_sources(content):
    original = message(status='done', blocks=[MarkdownBlock(id='b', content=content)])
    assert AIMessage.model_validate_json(original.model_dump_json()) == original


def test_structured_events_and_reports_validated_without_rejecting_legacy_data():
    envelope = dict(task_id='t1', run_id='r1', seq=1, turn=1, occurred_at=datetime.now(timezone.utc))
    PlatformEventWire(**envelope, name='delta', data={'text': 'old event'})
    PlatformEventWire(**envelope, name='message_end', data={'message': message(status='done').model_dump()})
    with pytest.raises(ValidationError):
        PlatformEventWire(**envelope, name='message_end', data={'message': message().model_dump()})
    with pytest.raises(ValidationError):
        PlatformEventWire(**envelope, name='block_delta', data={'delta': 'missing identity'})
    ExecutionReportWire(task_id='t1', run_id='r1', status='completed', result={'final_text': 'old'})
    with pytest.raises(ValidationError):
        ExecutionReportWire(task_id='t1', run_id='r1', status='completed', result={'message': {}})
    validate_history([{'kind': 'tool', 'call_id': 'c1', 'name': 'echo', 'content': 'old'}])
    with pytest.raises(ValidationError):
        validate_history([{'kind': 'tool', 'call_id': 'c1', 'name': 'echo', 'content': 'new',
                           'references': [{'title': 'invalid'}]}])


def test_internal_block_candidates_are_optional_strict_history_evidence():
    from agent_contracts.block_candidates import BlockCandidate
    candidate = BlockCandidate(id='candidate_example', kind='author', key='scholar:opaque', title='学者',
                               data={'scholar_id': 'scholar:opaque', 'bio_zh': None, 'metrics': {'h_index': 0}})
    payload = {'kind': 'tool', 'call_id': 's', 'name': 'scholar_search', 'content': 'summary',
               'block_candidates': [candidate.model_dump()]}
    assert validate_history([payload]) == [payload]
    assert BlockCandidate.model_validate_json(candidate.model_dump_json()) == candidate
    for invalid in (None, {}, [{'id': 'missing_fields'}], [{**candidate.model_dump(), 'unexpected': 1}],
                    [{**candidate.model_dump(), 'data': 'not an object'}]):
        with pytest.raises(ValueError):
            validate_history([{**payload, 'block_candidates': invalid}])
