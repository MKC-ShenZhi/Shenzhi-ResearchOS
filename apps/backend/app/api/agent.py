"""Agent HTTP 入口：产品会话、SSE run、运行配置、Web 工作区与产物文件。"""
import json
import logging
import asyncio
import os
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from agent_contracts import (
    KnowledgeFundingSearchResponseWire, KnowledgeFundingWire,
    KnowledgeGraphQueryWire, KnowledgePaperDetailWire, KnowledgePaperGraphWire,
    KnowledgePaperResultWire, KnowledgeScholarPapersResponseWire,
    KnowledgeScholarProfileWire, KnowledgeScholarSearchResponseWire,
    KnowledgeSearchRequestWire, KnowledgeSearchResponseWire,
    KnowledgeTopicPapersResponseWire, KnowledgeTopicSearchResponseWire,
    KnowledgeTopicWire, validate_history,
)
from agent_contracts.canonical import digest
from agent_contracts.v2 import V2

from app.api._support.upload_reader import read_upload
from app.core.config import MAX_FILES, UPLOAD_ACCEPT
from app.core.errors import BusinessError
from app.core.idempotency import request_fingerprint, validate_idempotency_key
from app.core.identity import request_owner, require_agent_service, require_bff
from app.core.responses import ok
from app.schemas.agent import (
    AgentRunBody, AgentSessionCreate, AgentSessionRun, AgentSessionUpdate,
    LegacyAgentSessionImport, SteerBody,
)
from app.services.agent_sessions.repository import agent_session_repository
from app.services.agent_sessions.live import LiveRun, get_live, subscribe
from app.services.agent_sessions.service import (
    get_session_detail, resume_session_run, start_session_run,
)
from app.services.agent_sessions import export as agent_export
from app.services.agent_gateway.client import read_run_update
from app.services.agent_attachments import resolve_agent_attachments
from app.services.agent_uploads import agent_upload_store
from app.services.uploads.parser import parse_document
from app.schemas.knowledge import (
    FundingSearchRequest, KnowledgeSearchRequest, ScholarProfile, ScholarSearchRequest,
)
from app.schemas.topic import OpenAlexTopic
from app.api.agent_control import V2Route

router = APIRouter(prefix='/api/v2/agent', tags=['agent'])
product_router = APIRouter(route_class=V2Route)
logger = logging.getLogger(__name__)


def submission_gateway():
    """Create the only execution Gateway used by product Agent traffic."""
    from app.services.agent_gateway.gateway import AgentGateway
    return AgentGateway()


def _client_request_digest(body: AgentRunBody) -> str:
    """Freeze the parsed product request before expiring upload slots are read."""
    serialized = json.dumps(body.model_dump(mode='json'), sort_keys=True, ensure_ascii=False,
                            allow_nan=False, separators=(',', ':'))
    return digest(serialized)


class ProductRun(AgentRunBody, V2):
    """JSON adapter for the same stateless V2 submission accepted by SSE."""


def _product_client_request_digest(body: ProductRun) -> str:
    serialized = json.dumps(body.model_dump(mode='json'), sort_keys=True, ensure_ascii=False,
                            allow_nan=False, separators=(',', ':'))
    return digest(serialized)


async def _recover_stateless_submission(gateway, owner: str, key: str,
                                        body: AgentRunBody, *, client_digest: str | None = None) -> tuple[dict | None, str | None]:
    """Recover a previously admitted V2 request before resolving short-lived uploads."""
    from sqlalchemy import select
    from app.core.database import database_url, session_scope
    from app.models.agent_entitlements import SubmissionRow, ObservationAdmissionRow

    client_digest = client_digest if client_digest is not None else _client_request_digest(body)
    if not database_url():
        return None, client_digest
    async with session_scope() as db:
        row = await db.scalar(select(SubmissionRow).where(
            SubmissionRow.owner_id == owner, SubmissionRow.client_key == key))
        if row is None:
            row = await db.scalar(select(ObservationAdmissionRow).where(
                ObservationAdmissionRow.owner_id == owner, ObservationAdmissionRow.client_key == key))
        stored_client_digest = row.client_request_digest if row is not None else None
    if row is None:
        # Fresh requests create an admission during submit; persist their source
        # fingerprint so later retries can recover before resolving uploads.
        return None, client_digest
    if stored_client_digest is None:
        # Preserve retries for rows created before product fingerprints were
        # recorded; their normalized Task request is still checked by V2 submit.
        return None, None
    if stored_client_digest != client_digest:
        raise BusinessError(20009, 'Idempotency-Key 已用于不同请求', 409)
    return await gateway.recover_submission(owner, key), client_digest


async def _submit_stateless_request(gateway, owner: str, key: str, body: AgentRunBody,
                                   *, client_digest: str | None = None):
    """Share fingerprint recovery, attachment resolution and V2 submission across product adapters."""
    recovered, submit_digest = await _recover_stateless_submission(
        gateway, owner, key, body, client_digest=client_digest)
    if recovered is not None:
        return recovered, [], None
    attachment_text, warnings, files = await resolve_agent_attachments(body.attachments, owner)
    payload = {
        'owner_id': owner, 'prompt': body.prompt + attachment_text,
        'session_id': body.session_id, 'mode': body.mode, 'model': body.model,
        'workspace_id': body.workspace_id, 'skills': body.skills, 'history': body.history,
        'idempotency_key': key,
    }
    task = await gateway.submit(payload, client_request_digest=submit_digest)
    return task, warnings, files


@product_router.post('/submissions')
async def run_product(body: ProductRun, owner: str = Depends(request_owner),
                      client_key: str = Header(alias='Idempotency-Key', min_length=1, max_length=200)):
    client_key = validate_idempotency_key(client_key)
    if client_key is None:
        raise BusinessError(20001, 'Idempotency-Key 必填', 422)
    if body.session_id is not None:
        raise BusinessError(20001, 'USE_SESSION_RUN_ENDPOINT', 422)
    try:
        validate_history(body.history)
    except ValueError as exc:
        raise BusinessError(20001, '历史消息格式无效', 400) from exc
    gateway = submission_gateway()
    task, warnings, files = await _submit_stateless_request(
        gateway, owner, client_key, body, client_digest=_product_client_request_digest(body))
    if files:
        try:
            await agent_upload_store.consume(owner, list(files))
        except Exception:
            logger.exception('Failed to consume Agent attachments after submit')
    return dict(schema_version=1, task=task, warnings=warnings)


router.include_router(product_router)


async def gateway_for_run(run_id, owner):
    """Resolve an existing Run through the V2 execution Gateway."""
    gateway = submission_gateway()
    return gateway, await gateway.run(run_id, owner)


# Workspace bytes are untrusted documents, including HTML and SVG. Apply this
# to both download/preview routes, regardless of the filename or MIME type.
ARTIFACT_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"


@router.post('/internal/knowledge/search', dependencies=[Depends(require_agent_service)])
async def agent_knowledge_search(body: KnowledgeSearchRequestWire):
    """Agent-only adapter; Knowledge models and upstream credentials stay in Backend."""
    from app.api.knowledge import service as knowledge_service

    request = KnowledgeSearchRequest.model_validate(body.model_dump(mode='json', by_alias=True))
    result = await knowledge_service.search(request)
    return KnowledgeSearchResponseWire.model_validate(
        # Product topic navigation is not part of the Agent wire contract.
        result.model_dump(mode='json', by_alias=True, exclude={'results': {'__all__': {'topics'}}}),
    ).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/papers/{paper_id:path}',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_paper(paper_id: str):
    from app.api.knowledge import service as knowledge_service

    result = await knowledge_service.get_paper(paper_id)
    return KnowledgePaperDetailWire.model_validate(
        result.model_dump(mode='json', by_alias=True, exclude={'topics'}),
    ).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/graph/{paper_id:path}',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_graph(paper_id: str, depth: int = Query(default=1, ge=1, le=3)):
    from app.api.knowledge import service as knowledge_service

    query = KnowledgeGraphQueryWire(depth=depth)
    result = await knowledge_service.get_graph(paper_id, depth=query.depth)
    return KnowledgePaperGraphWire.model_validate(
        result.model_dump(mode='json', by_alias=True),
    ).model_dump(mode='json', by_alias=True)


def _project_scholar_wire(profile: ScholarProfile) -> dict:
    """Project ScholarProfile strictly to J's AuthorData-aligned wire fields."""
    raw = profile.model_dump(mode='json', by_alias=True)
    metrics = raw.get('metrics')
    projected_metrics = None
    if isinstance(metrics, dict):
        projected_metrics = {
            key: metrics.get(key)
            for key in ('source_work_count', 'citation_count', 'h_index', 'i10_index')
        }
    return KnowledgeScholarProfileWire.model_validate({
        'scholar_id': raw['scholar_id'],
        'name_zh': raw.get('name_zh'),
        'name_en': raw.get('name_en'),
        'avatar_path': raw.get('avatar_path'),
        'affiliations': raw.get('affiliations'),
        'topics': raw.get('topics') or [],
        'bio_zh': raw.get('bio_zh'),
        'bio_en': raw.get('bio_en'),
        'metrics': projected_metrics,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/scholars/search',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_scholars_search(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    from app.api.knowledge import service as knowledge_service

    page = await knowledge_service.search_scholar_profiles(
        ScholarSearchRequest(query=q, limit=limit, offset=offset),
    )
    return KnowledgeScholarSearchResponseWire.model_validate({
        'items': [_project_scholar_wire(item) for item in page.items],
        'limit': page.limit,
        'offset': page.offset,
        'total': page.total,
        'has_more': page.has_more,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/scholar-papers',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_scholar_papers(
    scholarId: str = Query(..., min_length=1),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    from app.api.knowledge import service as knowledge_service

    page = await knowledge_service.get_scholar_papers(scholarId, limit=limit, offset=offset)
    items = [
        KnowledgePaperDetailWire.model_validate(
            item.model_dump(mode='json', by_alias=True, exclude={'topics', 'platform_detail'}),
        ).model_dump(mode='json', by_alias=True)
        for item in page.items
    ]
    return KnowledgeScholarPapersResponseWire.model_validate({
        'items': items,
        'limit': page.limit,
        'offset': page.offset,
        'total': page.total,
        'has_more': page.offset + len(items) < page.total,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/scholars/{scholar_id:path}',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_scholar(scholar_id: str):
    from app.api.knowledge import service as knowledge_service

    profile = await knowledge_service.get_scholar_profile(scholar_id)
    return _project_scholar_wire(profile)


def _project_topic_wire(topic: OpenAlexTopic) -> dict:
    """Project OpenAlexTopic strictly to J's TopicData-aligned wire fields."""
    return KnowledgeTopicWire.model_validate({
        'id': topic.id,
        'name_zh': topic.name_zh.strip() or None if topic.name_zh else None,
        'name_en': topic.name_en.strip() or None if topic.name_en else None,
        'taxonomy': 'openalex',
        'level': 'topic',
        'description_zh': topic.description_zh.strip() or None if topic.description_zh else None,
        'description_en': topic.description_en.strip() or None if topic.description_en else None,
        'image_path': topic.image_path,
        'matching_enabled': topic.enabled,
        'paper_count': topic.paper_count,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/topics/search',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_topics_search(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    from app.services.topics.openalex import openalex_topics

    catalog = await openalex_topics.list_topics()
    needle = q.strip().casefold()
    tokens = [tok for tok in needle.split() if tok]
    scored: list[tuple[tuple[int, int, int], dict]] = []
    for item in catalog.items:
        name_text = ' '.join(part for part in (item.name_zh, item.name_en) if part).casefold()
        full_text = ' '.join(
            part for part in (
                item.id, item.name_zh, item.name_en,
                item.description_zh, item.description_en, item.category_name,
            )
            if part
        ).casefold()
        if not tokens:
            continue
        hits = sum(1 for tok in tokens if tok in full_text)
        if hits == 0:
            continue
        all_match = 1 if hits == len(tokens) else 0
        if len(tokens) > 1 and not all_match and hits * 2 < len(tokens):
            continue
        exact_name = 1 if (needle in name_text or any(tok in name_text for tok in tokens)) else 0
        scored.append(((all_match, hits, exact_name), _project_topic_wire(item)))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    matched = [wire for _, wire in scored]
    total = len(matched)
    page_items = matched[offset:offset + limit]
    return KnowledgeTopicSearchResponseWire.model_validate({
        'items': page_items,
        'limit': limit,
        'offset': offset,
        'total': total,
        'has_more': offset + len(page_items) < total,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/topics/{topic_id}/papers',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_topic_papers(
    topic_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    from app.services.topics.openalex import openalex_topics

    page = await openalex_topics.papers(topic_id, limit=limit, offset=offset)
    items = [
        KnowledgePaperResultWire.model_validate(
            item.model_dump(mode='json', by_alias=True, exclude={'topics'}),
        ).model_dump(mode='json', by_alias=True)
        for item in page.results
    ]
    return KnowledgeTopicPapersResponseWire.model_validate({
        'items': items,
        'limit': page.limit,
        'offset': page.offset,
        'total': page.total,
        'has_more': page.offset + len(items) < page.total,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/topics/{topic_id}',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_topic(topic_id: str):
    from app.services.topics.openalex import openalex_topics

    topic = await openalex_topics.get_topic(topic_id)
    return _project_topic_wire(topic)


def _project_funding_wire(item) -> dict:
    """Project FundingSummary strictly to J's FundingData-aligned wire fields."""
    return KnowledgeFundingWire.model_validate({
        'funding_id': item.id,
        'name': item.name,
        'funding_type': getattr(item, 'funding_type', None),
        'program_category': getattr(item, 'program_category', None),
        'navigation_categories': getattr(item, 'navigation_categories', None),
        'paper_count': item.paper_count,
    }).model_dump(mode='json', by_alias=True)


def _project_nsfc_project_wire(proj) -> dict:
    """Project NSFC ProjectSummary strictly to J's FundingData-aligned wire fields."""
    return KnowledgeFundingWire.model_validate({
        'funding_id': proj.award_number,
        'name': proj.name,
        'funding_type': 'nsfc',
        'program_category': proj.program or None,
        'navigation_categories': None,
        'paper_count': proj.paper_count,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/fundings/search',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_fundings_search(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
):
    from app.api.knowledge import service as knowledge_service
    from app.services.knowledge.service import KnowledgeServiceError

    nsfc_res, funding_res = await asyncio.gather(
        knowledge_service.search_nsfc_projects(q.strip(), limit, offset),
        knowledge_service.search_fundings(FundingSearchRequest(query=q, limit=limit, offset=offset)),
        return_exceptions=True,
    )
    nsfc_page = None if isinstance(nsfc_res, BaseException) else nsfc_res
    funding_page = None if isinstance(funding_res, BaseException) else funding_res
    if nsfc_page is None and funding_page is None:
        first_err = nsfc_res if isinstance(nsfc_res, KnowledgeServiceError) else funding_res
        if isinstance(first_err, BaseException):
            raise first_err

    seen: set[str] = set()
    merged: list[dict] = []
    if nsfc_page is not None:
        for proj in nsfc_page.items:
            wire = _project_nsfc_project_wire(proj)
            if wire['funding_id'] not in seen:
                seen.add(wire['funding_id'])
                merged.append(wire)
    funding_items: list[dict] = []
    if funding_page is not None:
        for item in funding_page.results:
            wire = _project_funding_wire(item)
            if wire['funding_id'] not in seen:
                seen.add(wire['funding_id'])
                funding_items.append(wire)
    merged.extend(funding_items)
    items = merged[:limit]
    total = nsfc_page.total if nsfc_page is not None and not funding_items else None
    has_more = (
        offset + len(items) < nsfc_page.total
        if nsfc_page is not None and nsfc_page.total is not None and not funding_items
        else len(items) == limit
    )
    return KnowledgeFundingSearchResponseWire.model_validate({
        'items': items,
        'limit': limit,
        'offset': offset,
        'total': total,
        'has_more': has_more,
    }).model_dump(mode='json', by_alias=True)


@router.get('/internal/knowledge/funding-papers',
            dependencies=[Depends(require_agent_service)])
async def agent_knowledge_funding_papers(
    funding: str = Query(..., min_length=1, max_length=200),
    topK: int = Query(default=10, ge=1, le=50),
):
    from app.api.knowledge import service as knowledge_service

    response = await knowledge_service.search_by_funding(funding, top_k=topK)
    return KnowledgeSearchResponseWire.model_validate(
        response.model_dump(mode='json', by_alias=True, exclude={'results': {'__all__': {'topics'}}}),
    ).model_dump(mode='json', by_alias=True)


async def _annotate_config_skills(request: Request, raw_skills: list[dict]) -> list[dict]:
    from app.core.database import database_url, session_scope
    from app.core.identity import _valid_user_id
    from app.core.time import utc_now
    from app.models.agent_entitlements import EntitlementPolicyRow, OwnerEntitlementRow
    from app.services.agent_entitlements.lifecycle import basic_release
    from app.services.agent_entitlements.policy import EntitlementPolicy
    from app.services.agent_entitlements.service import entitlement_active

    user_id = request.headers.get('x-shenzhi-user-id')
    allowed_skill_versions: dict[str, str] | None = None
    default_reason = '当前套餐暂未开放该能力'

    if (
        os.getenv('AGENT_V2_ADMISSION', 'disabled') == 'authorized'
        and user_id is not None
        and _valid_user_id(user_id)
        and database_url()
    ):
        owner_id = f'user:{user_id}'
        async with session_scope() as db:
            owner_row = await db.get(OwnerEntitlementRow, owner_id)
            revision: str | None = None
            if owner_row is not None:
                if not entitlement_active(owner_row):
                    allowed_skill_versions = {}
                    default_reason = '当前账号权益暂不可用'
                elif (
                    owner_row.plan_id in ('pro', 'research')
                    and owner_row.expires_at is not None
                    and utc_now() >= owner_row.expires_at
                ):
                    revision = await basic_release(db)
                else:
                    revision = owner_row.policy_revision
            else:
                revision = await basic_release(db)

            if allowed_skill_versions is None:
                policy_row = await db.get(EntitlementPolicyRow, revision) if revision is not None else None
                if policy_row is not None and policy_row.approved and not policy_row.test_only:
                    policy = EntitlementPolicy.model_validate(policy_row.payload)
                    allowed_skill_versions = {
                        cap.capability_id: cap.capability_version
                        for cap in policy.permission_snapshot.capabilities
                        if cap.capability_id.startswith('skill:')
                    }
                else:
                    allowed_skill_versions = {}
                    default_reason = '当前账号套餐尚未生效'

    annotated: list[dict] = []
    for item in raw_skills:
        name = item.get('name', '')
        cap_id = f'skill:{name}'
        current_version = item.get('capability_version')
        if allowed_skill_versions is None:
            available = True
            reason = None
        elif cap_id not in allowed_skill_versions:
            available = False
            reason = default_reason
        elif not current_version:
            available = False
            reason = '能力版本缺失，请重新生成并发布套餐包'
        elif allowed_skill_versions[cap_id] != current_version:
            available = False
            reason = '能力版本尚未发布，请重新生成并发布套餐包'
        else:
            available = True
            reason = None
        annotated.append({
            'name': name,
            'label': item.get('label') or name,
            'description': item.get('description', ''),
            'capability_version': current_version,
            'available': available,
            'unavailable_reason': reason,
        })
    return annotated


@router.get('/config')
async def config(request: Request, _credential: None = Depends(require_bff)):
    """运行配置：可选模型、技能清单（含展示名与套餐可用态）、附件限制。"""
    config_data = await submission_gateway().config()
    skills = await _annotate_config_skills(request, list(config_data.get('skills', [])))
    return ok({
        'models': config_data.get('models', []),
        'default_model': config_data.get('default_model'),
        'skills': skills,
        'upload': {'max_size_mb': 20, 'max_files': MAX_FILES, 'accept': UPLOAD_ACCEPT},
    })


@router.post('/run')
async def run(body: AgentRunBody, owner: str = Depends(request_owner),
              idempotency_key: str | None = Header(default=None, alias='Idempotency-Key')):
    gateway = submission_gateway()
    key = validate_idempotency_key(idempotency_key)
    # The V2 execution boundary requires a stable retry key for submission.
    if key is None:
        raise BusinessError(20001, 'Idempotency-Key 必填', 422)
    try:
        validate_history(body.history)
    except ValueError as exc:
        raise BusinessError(20001, '历史消息格式无效', 400) from exc
    task, warnings, files = await _submit_stateless_request(gateway, owner, key, body)
    if files:
        try:
            await agent_upload_store.consume(owner, list(files))
        except Exception:
            logger.exception('Failed to consume Agent attachments after submit')
    return StreamingResponse(_agent_task_stream(owner, task, warnings, gateway=gateway), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache, no-transform',
                                      'X-Accel-Buffering': 'no'})


async def _agent_task_stream(owner: str, task: dict, warnings: list[str], *, gateway=None):
    from app.services.agent_sessions.messages import MessageCapture

    gateway = gateway or submission_gateway()
    task_id = task['task_id']
    run_id = task['current_run_id']
    after_seq = 0
    capture = MessageCapture()
    if warnings:
        yield f"event: meta\ndata: {json.dumps({'warnings': warnings}, ensure_ascii=False)}\n\n"
    yield f"event: run_start\ndata: {json.dumps({'run_id': run_id}, ensure_ascii=False)}\n\n"
    heartbeat_at = asyncio.get_running_loop().time()
    while True:
        run, events = await read_run_update(gateway, run_id, owner, after_seq)
        for event in events:
            capture.event(event['name'], event['data'])
            after_seq = max(after_seq, int(event['seq']))
            event_id = f"id: {after_seq}\n"
            yield (f"{event_id}event: {event['name']}\n"
                   f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n")
        task_state = await gateway.task(task_id, owner)
        current_run_id = task_state.get('current_run_id')
        report = run.get('report')
        if report and current_run_id and current_run_id != run_id:
            run_id, after_seq = current_run_id, 0
            capture.event('run_start', {})
            yield f"event: run_start\ndata: {json.dumps({'run_id': run_id}, ensure_ascii=False)}\n\n"
            continue
        if report:
            result_data = report.get('result') or {}
            status = {'completed': 'done', 'failed': 'failed', 'cancelled': 'stopped',
                      'timed_out': 'timeout', 'awaiting_input': 'awaiting_input'}.get(
                          report.get('status'), 'failed')
            result = {
                'status': status, 'stop_reason': result_data.get('stop_reason') or 'error',
                'final_text': result_data.get('final_text', ''),
                'message': capture.result(result_data, status=status),
                'output': result_data.get('output'), 'question': result_data.get('question'),
                'turns': result_data.get('turns', 0),
                'duration_ms': result_data.get('duration_ms', 0),
                'prompt_tokens': result_data.get('prompt_tokens', 0),
                'completion_tokens': result_data.get('completion_tokens', 0),
                'truncated': result_data.get('truncated', False),
                'error': ({'code': report.get('error_code'),
                           'message': report.get('error_message')}
                          if report.get('error_code') else None),
            }
            yield f"event: result\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"
            return
        now = asyncio.get_running_loop().time()
        if now - heartbeat_at >= 15:
            yield ': ping\n\n'
            heartbeat_at = now
        await asyncio.sleep(0.5)


@router.post('/uploads')
async def upload_agent_attachment(request: Request, owner: str = Depends(request_owner)):
    filename, data = await read_upload(request)
    parsed = await run_in_threadpool(parse_document, data, filename)
    return ok(await agent_upload_store.save(owner, filename, parsed))


@router.get('/uploads/{file_id}')
async def get_agent_attachment(file_id: str, owner: str = Depends(request_owner)):
    item = await agent_upload_store.get(owner, file_id)
    return ok({key: value for key, value in item.items() if key not in ('text', 'owner', 'expires_at')})


@router.post('/run/{run_id}/steer')
async def steer(run_id: str, body: SteerBody, owner: str = Depends(request_owner)):
    """运行中插话：下一模型请求前注入（不打断当前工具批）。"""
    if not body.text.strip():
        raise BusinessError(20001, '插话内容不能为空')
    gateway, _ = await gateway_for_run(run_id, owner)
    await gateway.steer(run_id, owner, body.text.strip())
    return ok({'injected': True})


@router.post('/run/{run_id}/stop')
async def stop(run_id: str, owner: str = Depends(request_owner)):
    """Cleanly stop the active run so its partial result remains recoverable."""
    gateway, run = await gateway_for_run(run_id, owner)
    task = await gateway.cancel(run['task_id'], owner)
    return ok({'stopping': task.get('cancel_requested', False)})


@router.post('/sessions')
async def create_agent_session(body: AgentSessionCreate, owner: str = Depends(request_owner)):
    settings = {
        'model': body.model, 'mode': body.mode,
        'skills': body.skills, 'workspace_id': body.workspace_id,
    }
    session = await agent_session_repository.create(
        owner, body.prompt, settings, branched_from=body.branched_from,
    )
    return ok(session.summary())


@router.get('/sessions')
async def list_agent_sessions(
    limit: int = Query(default=10, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=500),
    owner: str = Depends(request_owner),
):
    page = await agent_session_repository.list_page(owner, limit, cursor)
    return ok({**page, 'ephemeral': not agent_session_repository.is_durable})


@router.post('/sessions/import')
async def import_agent_session(
    body: LegacyAgentSessionImport, owner: str = Depends(request_owner),
):
    session = await agent_session_repository.import_legacy(owner, body.model_dump())
    return ok(session.summary())


@router.get('/sessions/{session_id}')
async def get_agent_session(session_id: str, owner: str = Depends(request_owner)):
    return ok((await get_session_detail(session_id, owner)).public())


@router.patch('/sessions/{session_id}')
async def update_agent_session(
    session_id: str, body: AgentSessionUpdate, owner: str = Depends(request_owner),
):
    session = await agent_session_repository.update_title(session_id, owner, body.title)
    return ok(session.summary())


@router.delete('/sessions/{session_id}')
async def delete_agent_session(session_id: str, owner: str = Depends(request_owner)):
    # Workspace removal is intentionally not recursive here. Database rows cascade; the bounded
    # workspace lifecycle needs a separate retention job rather than deleting model-provided paths.
    await agent_session_repository.delete(session_id, owner)
    return ok({'ok': True})


@router.post('/sessions/{session_id}/run')
async def run_agent_session(
    session_id: str, body: AgentSessionRun,
    idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
    owner: str = Depends(request_owner),
):
    key = validate_idempotency_key(idempotency_key)
    gateway = submission_gateway()
    # The V2 execution boundary requires a stable retry key for submission.
    if key is None:
        raise BusinessError(20001, 'Idempotency-Key 必填', 422)
    live = await start_session_run(
        owner=owner, session_id=session_id, prompt=body.prompt, model=body.model,
        mode=body.mode, attachments=body.attachments, workspace_id=body.workspace_id,
        skills=body.skills, allow_shell=False, idempotency_key=key,
        idempotency_fingerprint=(request_fingerprint(body.model_dump(mode='json'))
                                 if key is not None else None),
        gateway=gateway,
    )

    return session_run_stream(live)


def session_run_stream(live: LiveRun, after: int = 0) -> StreamingResponse:
    async def generate():
        async for event in subscribe(live, after):
            if event is None:
                yield ': ping\n\n'
            else:
                index, name, data = event
                yield f'id: {index}\nevent: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n'

    return StreamingResponse(generate(), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache, no-transform',
                                      'X-Accel-Buffering': 'no'})


@router.get('/sessions/{session_id}/run/stream')
async def attach_agent_session_run(
    session_id: str, after: int = Query(default=0, ge=0),
    owner: str = Depends(request_owner),
):
    # A cached stream is not an authorization record: deletion and anonymous
    # claim can revoke access while its ten-minute buffer is still alive.
    session = await agent_session_repository.get(session_id, owner)
    live = get_live(session_id, owner)
    if live is None or not session.turns or live.turn_id != session.turns[-1].id:
        live = await resume_session_run(session_id, owner)
    return session_run_stream(live, after)


@router.get('/session/{session_id}/file')
async def session_file(session_id: str, path: str, download: bool = False,
                       owner: str = Depends(request_owner)):
    """会话工作区文件（agent 产物）：inline 预览或 attachment 下载。"""
    # Do not let a retained workspace directory recreate access after its DB
    # session has been deleted.  The existence/owner check is deliberately at
    # the HTTP boundary, before resolving the physical path.
    await agent_session_repository.get(session_id, owner)
    content, media_type = await submission_gateway().read_session_file(owner, session_id, path)
    filename = PurePosixPath(path).name or 'file'
    disposition = 'attachment' if download else 'inline'
    return Response(
        content, media_type=media_type,
        headers={
            'Content-Disposition': f"{disposition}; filename*=UTF-8''{quote(filename)}",
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
            'Content-Security-Policy': ARTIFACT_CSP,
        })


@router.get('/assets/{session_id}/{path:path}')
async def session_asset(session_id: str, path: str, owner: str = Depends(request_owner)):
    """会话工作区图片产物（报告内嵌图）：稳定 URL，供报告 markdown 直接 <img src> 引用。

    与 /session/{id}/file 的差别只在 URL 形态：产物路径进 path 段而非 query，同一张图恒定
    一个 URL，浏览器（及将来的 CDN 回源）可以按 URL 命中缓存。owner 隔离与路径禁闭不在此
    重做，仍由 read_session_file 收口（session_id 正则 + Workspace.resolve 双 resolve 后
    必须仍在工作区内），本层只定响应头。

    所有工作区产物统一附 sandbox CSP，避免直接打开 HTML/SVG 时获得站点权限。
    图片继续 inline 展示；只放行图形所需的内联样式和 data 图片。
    """
    await agent_session_repository.get(session_id, owner)
    content, media_type = await submission_gateway().read_session_file(owner, session_id, path)
    filename = PurePosixPath(path).name or 'asset'
    headers = {
        # Deletion must take effect for a previously copied URL as well; a
        # browser cache must not keep serving a retained session artifact.
        'Cache-Control': 'private, no-store',
        'Content-Disposition': f"inline; filename*=UTF-8''{quote(filename)}",
        # media_type 只看后缀（read_session_file 不做字节嗅探），禁掉嗅探避免伪装后缀被当活动内容执行
        'X-Content-Type-Options': 'nosniff',
    }
    headers['Content-Security-Policy'] = ARTIFACT_CSP
    return Response(content, media_type=media_type, headers=headers)


class ExportBody(BaseModel):
    title: str = Field(default='ShenzhiAi 会话', max_length=200)
    messages: list[dict] = Field(max_length=2_000)
    format: Literal['html', 'jsonl'] = 'html'


@router.post('/session/export')
def export_session(body: ExportBody, _credential: None = Depends(require_bff)):
    """会话导出（pi session-export）：前端 POST 本地会话数据，返回 HTML 报告或 JSONL。"""
    if body.format == 'jsonl':
        return Response(agent_export.export_jsonl(body.messages), media_type='application/jsonl',
                        headers={'Content-Disposition': "attachment; filename*=UTF-8''session.jsonl"})
    return Response(agent_export.export_html(body.title, body.messages), media_type='text/html',
                    headers={'Content-Disposition': "attachment; filename*=UTF-8''session.html"})


@router.post('/workspace')
async def create_workspace(owner: str = Depends(request_owner)):
    return ok(await submission_gateway().create_workspace(owner))


@router.post('/workspace/{workspace_id}/files')
async def upload_workspace_file(workspace_id: str, request: Request,
                                owner: str = Depends(request_owner)):
    """multipart 单文件上传；path 字段携带浏览器侧相对路径（webkitRelativePath）。"""
    form = await request.form()
    upload = form.get('file')
    relative_path = str(form.get('path') or '')
    if not isinstance(upload, UploadFile) or not relative_path:
        raise BusinessError(20001, '需要 file 与 path 字段')
    data = await upload.read()
    return ok(await submission_gateway().write_workspace_file(workspace_id, owner, relative_path, data))
