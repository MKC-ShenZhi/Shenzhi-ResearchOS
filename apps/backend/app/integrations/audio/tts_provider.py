"""Provider-neutral TTS contract. A concrete adapter follows vendor selection."""

from abc import ABC, abstractmethod


class TTSProviderError(Exception):
    """Safe provider failure without upstream credentials or response bodies."""


class TTSNotConfiguredError(TTSProviderError):
    """No provider has been selected and configured for this deployment."""


class TTSProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, voice: str | None, audio_format: str) -> bytes:
        """Return encoded audio bytes for validated text."""


class UnconfiguredTTSProvider(TTSProvider):
    async def synthesize(self, text: str, voice: str | None, audio_format: str) -> bytes:
        raise TTSNotConfiguredError('语音合成服务尚未配置')
