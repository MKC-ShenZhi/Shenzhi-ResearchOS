"""Authenticated CRUD and per-page overlay endpoints for paper annotations."""
from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse

from app.core.identity import RequestIdentity, require_user
from app.core.responses import ok
from app.schemas.paper_annotation import AnnotationCreateRequest, AnnotationUpdateRequest
from app.services.library.paper_annotations import PaperAnnotationService


router = APIRouter(tags=['paper-annotations'])
annotation_service = PaperAnnotationService()


@router.get('/api/v1/papers/{paper_id}/annotations')
async def list_annotations(
    paper_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    q: str = Query(default='', max_length=200),
    kind: str = Query(default='all', pattern='^(all|note|highlight)$'),
    identity: RequestIdentity = Depends(require_user),
):
    result = await annotation_service.list(identity.subject_id, paper_id, page=page, page_size=page_size, query=q, kind=kind)
    return ok(result.model_dump(mode='json'))


@router.get('/api/v1/papers/{paper_id}/annotations/overlay')
async def annotation_overlay(
    paper_id: str,
    page_number: int = Query(ge=1),
    identity: RequestIdentity = Depends(require_user),
):
    result = await annotation_service.overlay(identity.subject_id, paper_id, page_number)
    return ok(result.model_dump(mode='json'))


@router.post('/api/v1/papers/{paper_id}/annotations', status_code=201)
async def create_annotation(
    paper_id: str,
    payload: AnnotationCreateRequest,
    identity: RequestIdentity = Depends(require_user),
):
    result = await annotation_service.create(identity.subject_id, paper_id, payload)
    return JSONResponse(status_code=201, content={'code': 0, 'data': result.model_dump(mode='json')})


@router.patch('/api/v1/papers/{paper_id}/annotations/{annotation_id}')
async def update_annotation(
    paper_id: str,
    annotation_id: int,
    payload: AnnotationUpdateRequest,
    identity: RequestIdentity = Depends(require_user),
):
    result = await annotation_service.update(identity.subject_id, paper_id, annotation_id, payload)
    return ok(result.model_dump(mode='json'))


@router.delete('/api/v1/papers/{paper_id}/annotations/{annotation_id}', status_code=204)
async def delete_annotation(
    paper_id: str,
    annotation_id: int,
    expected_version: int = Query(ge=1),
    identity: RequestIdentity = Depends(require_user),
):
    await annotation_service.delete(identity.subject_id, paper_id, annotation_id, expected_version)
    return Response(status_code=204)
