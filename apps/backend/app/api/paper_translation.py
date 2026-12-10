"""Authenticated on-demand paper text translation endpoint."""

from fastapi import APIRouter, Depends, Request

from app.core.errors import BusinessError
from app.core.identity import RequestIdentity, require_user
from app.core.responses import ok
from app.schemas.paper_translation import PaperTranslationRequest
from app.services.paper_translation import PaperTranslationService


router = APIRouter(tags=['paper-translation'])


@router.post('/api/v1/papers/{paper_id}/translation')
async def translate_paper_text(
    paper_id: str,
    payload: PaperTranslationRequest,
    request: Request,
    identity: RequestIdentity = Depends(require_user),
):
    if not paper_id.strip() or len(paper_id) > 512:
        raise BusinessError(20001, '论文标识不合法', 422)
    service: PaperTranslationService | None = getattr(request.app.state, 'paper_translation_service', None)
    if service is None:
        raise BusinessError(20004, '翻译服务暂不可用', 503)
    result = await service.translate(identity.subject_id, payload)
    response = ok(result.model_dump())
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
