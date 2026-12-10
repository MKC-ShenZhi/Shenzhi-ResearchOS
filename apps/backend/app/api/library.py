"""Authenticated unified library queries; mutations stay in existing routes."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.errors import BusinessError
from app.core.identity import RequestIdentity, require_user
from app.core.responses import ok
from app.schemas.library import LibraryQuery
from app.services.knowledge.service import KnowledgeServiceError
from app.services.library.collections import CollectionService

router = APIRouter(prefix='/api/v1/library', tags=['library'])
service = CollectionService()


@router.get('/items')
async def items(params: Annotated[LibraryQuery, Query()], identity: RequestIdentity = Depends(require_user)):
    try:
        response = await service.documents(identity.subject_id, params)
    except KnowledgeServiceError as error:
        raise BusinessError(20004, error.error.message, error.status_code) from error
    return ok(response.model_dump(mode='json'))
