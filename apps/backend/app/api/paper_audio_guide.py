"""Authenticated temporary binary TTS endpoint for paper audio guides."""

from fastapi import APIRouter, Depends, Response
from app.core.errors import BusinessError
from app.core.identity import RequestIdentity, require_user
from app.integrations.audio.tts_provider import UnconfiguredTTSProvider
from app.schemas.paper_audio_guide import PaperAudioSpeechRequest
from app.services.paper_audio_guide import PaperAudioGuideService

router = APIRouter(tags=['paper-audio-guide'])
audio_guide_service = PaperAudioGuideService(UnconfiguredTTSProvider())


@router.post('/api/v1/papers/{paper_id}/audio-guide/speech')
async def synthesize_paper_audio_guide(
    paper_id: str,
    payload: PaperAudioSpeechRequest,
    _identity: RequestIdentity = Depends(require_user),
):
    if not paper_id.strip() or len(paper_id) > 512:
        raise BusinessError(20001, '论文标识不合法', 422)
    audio = await audio_guide_service.synthesize(payload)
    return Response(content=audio, media_type='audio/mpeg', headers={
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    })
