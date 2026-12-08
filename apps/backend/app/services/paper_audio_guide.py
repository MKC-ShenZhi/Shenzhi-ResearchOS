"""Bounded orchestration for ephemeral paper-guide audio."""

import asyncio

from app.core.errors import BusinessError
from app.integrations.audio.tts_provider import TTSNotConfiguredError, TTSProvider, TTSProviderError
from app.schemas.paper_audio_guide import PaperAudioSpeechRequest

MAX_AUDIO_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 12_000
PROVIDER_TIMEOUT_SECONDS = 60


class PaperAudioGuideService:
    def __init__(self, provider: TTSProvider) -> None:
        self.provider = provider

    async def synthesize(self, request: PaperAudioSpeechRequest) -> bytes:
        text = request.text.strip()
        if not text or len(text) > MAX_TEXT_CHARS:
            raise BusinessError(20001, '导读稿长度不符合要求', 422)
        try:
            async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
                audio = await self.provider.synthesize(text, request.voice, request.format)
        except TimeoutError:
            raise BusinessError(20004, '语音合成请求超时', 504) from None
        except TTSNotConfiguredError:
            raise BusinessError(20004, '语音合成服务尚未配置', 503) from None
        except TTSProviderError:
            raise BusinessError(20004, '语音合成暂时不可用', 502) from None
        if not audio:
            raise BusinessError(20004, '语音合成服务未返回音频', 502)
        if len(audio) > MAX_AUDIO_BYTES:
            raise BusinessError(20004, '生成的音频超过允许大小', 502)
        return audio
