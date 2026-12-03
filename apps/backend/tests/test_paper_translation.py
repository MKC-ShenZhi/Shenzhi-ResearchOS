import unittest
from unittest.mock import AsyncMock, patch

from app.core.config import PaperTranslationConfig
from app.core.errors import BusinessError
from app.integrations.translation.provider import ProviderTranslation
from app.integrations.translation.provider import TranslationProviderError
from app.schemas.paper_translation import PaperTranslationRequest
from app.services.paper_translation import PaperTranslationService
from app.services.translation_chunking import split_translation_text
from app.services.translation_protection import protect_translation_text


class TranslationProtectionTests(unittest.TestCase):
    def test_formula_and_scholarly_citations_restore_exactly(self):
        source = r"The value $W_i = AB$ follows \citep{smith2024}; see [Qiu et al., 2023]."

        protected = protect_translation_text(source)

        self.assertNotEqual(protected.text, source)
        self.assertEqual(protected.restore(protected.text), source)

    def test_modified_protection_token_fails_closed(self):
        protected = protect_translation_text(r"Equation $x^2$ is important.")
        token, _ = protected.replacements[0]

        with self.assertRaises(TranslationProviderError) as caught:
            protected.restore(protected.text.replace(token, "changed-token"))
        self.assertEqual(caught.exception.code, "PROTECTED_CONTENT_LOST")


class TranslationChunkingTests(unittest.TestCase):
    def test_hard_boundary_never_splits_a_protected_token(self):
        token = "ZXQABC1230000QXZ"
        source = "A" * 19 + " " + token + "B" * 40

        chunks = split_translation_text(source, max_chars=24)

        self.assertTrue(any(token in chunk for chunk, _ in chunks))
        self.assertTrue(all(len(chunk) <= 24 for chunk, _ in chunks))
        self.assertEqual("".join(chunk + separator for chunk, separator in chunks), source)


class PaperTranslationQuotaTests(unittest.IsolatedAsyncioTestCase):
    async def test_daily_character_usage_counts_only_text_sent_to_provider(self):
        class EchoProvider:
            def __init__(self):
                self.chunks = []

            async def translate(self, text, source_language, target_language):
                self.chunks.append(text)
                return ProviderTranslation(text, "en")

        provider = EchoProvider()
        service = PaperTranslationService(
            PaperTranslationConfig(
                enabled=True,
                provider="baidu",
                app_id="test-app",
                api_key="test-key",
                max_request_chars=24,
            ),
            provider,
        )
        request = PaperTranslationRequest(
            source_text="A" * 20 + " " + "B" * 20,
            target_language="中文（简体）",
            source="selection",
        )

        with (
            patch("app.services.paper_translation.database_url", return_value=False),
            patch("app.services.paper_translation.reserve_baidu_qps_slot", new_callable=AsyncMock, return_value=0.0),
        ):
            result = await service.translate("reader-1", request)

        self.assertEqual(result.translated_text, request.source_text)
        self.assertEqual(service._daily_characters["reader-1"][1], sum(map(len, provider.chunks)))
        self.assertLess(service._daily_characters["reader-1"][1], len(request.source_text))

    async def test_too_small_chunk_limit_returns_actionable_client_error(self):
        class NeverCalledProvider:
            async def translate(self, text, source_language, target_language):
                raise AssertionError("provider must not receive a split protection token")

        service = PaperTranslationService(
            PaperTranslationConfig(
                enabled=True,
                provider="baidu",
                app_id="test-app",
                api_key="test-key",
                max_request_chars=8,
            ),
            NeverCalledProvider(),
        )
        request = PaperTranslationRequest(
            source_text=r"$x^2$ matters.",
            target_language="中文（简体）",
            source="selection",
        )

        with self.assertRaises(BusinessError) as caught:
            await service.translate("reader-1", request)

        self.assertEqual(caught.exception.status, 422)
        self.assertIn("BAIDU_TRANSLATION_MAX_REQUEST_CHARS", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
