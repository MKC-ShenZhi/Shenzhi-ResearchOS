import unittest
from pydantic import ValidationError

from app.core.errors import BusinessError
from app.integrations.audio.tts_provider import TTSProvider, UnconfiguredTTSProvider
from app.schemas.paper_audio_guide import PaperAudioSpeechRequest
from app.services.paper_audio_guide import MAX_AUDIO_BYTES, PaperAudioGuideService


class PaperAudioGuideSchemaTests(unittest.TestCase):
    def test_request_trims_text_and_rejects_unknown_url_fields(self):
        value = PaperAudioSpeechRequest.model_validate({"text": "  导读稿  ", "format": "mp3"})
        self.assertEqual(value.text, "导读稿")
        with self.assertRaises(ValidationError):
            PaperAudioSpeechRequest.model_validate({"text": "稿件", "url": "https://example.invalid"})
        with self.assertRaises(ValidationError):
            PaperAudioSpeechRequest.model_validate({"text": " "})


class PaperAudioGuideServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_unconfigured_provider_fails_closed(self):
        service = PaperAudioGuideService(UnconfiguredTTSProvider())
        with self.assertRaises(BusinessError) as caught:
            await service.synthesize(PaperAudioSpeechRequest(text="论文导读"))
        self.assertEqual(caught.exception.status, 503)

    async def test_provider_bytes_are_bounded(self):
        class Provider(TTSProvider):
            async def synthesize(self, text, voice, audio_format):
                return b"audio"

        result = await PaperAudioGuideService(Provider()).synthesize(PaperAudioSpeechRequest(text="论文导读"))
        self.assertEqual(result, b"audio")

        class OversizeProvider(TTSProvider):
            async def synthesize(self, text, voice, audio_format):
                return b"x" * (MAX_AUDIO_BYTES + 1)

        with self.assertRaises(BusinessError) as caught:
            await PaperAudioGuideService(OversizeProvider()).synthesize(PaperAudioSpeechRequest(text="论文导读"))
        self.assertEqual(caught.exception.status, 502)


if __name__ == "__main__":
    unittest.main()
