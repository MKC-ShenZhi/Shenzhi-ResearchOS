import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.core.config import PaperTranslationConfig, paper_translation_config
from app.core.errors import BusinessError
from app.integrations.translation.baidu import BaiduTranslationProvider, _baidu_language_code
from app.integrations.translation.provider import ProviderTranslation, TranslationProviderError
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


class PaperTranslationConfigTests(unittest.TestCase):
    def test_deadlines_and_qps_are_environment_configurable_with_safe_caps(self):
        values = {
            "PAPER_TRANSLATION_ENABLED": "true",
            "BAIDU_TRANSLATION_APP_ID": "app",
            "BAIDU_TRANSLATION_API_KEY": "key",
            "PAPER_TRANSLATION_TOTAL_TIMEOUT_SECONDS": "120",
            "BAIDU_TRANSLATION_QPS": "0.5",
            "PAPER_TRANSLATION_MAX_QUEUE_SECONDS": "4",
            "PAPER_TRANSLATION_HOURLY_REQUEST_LIMIT": "12",
            "PAPER_TRANSLATION_DAILY_CHARACTER_LIMIT": "24000",
        }
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertEqual(config.total_timeout_seconds, 90.0)
        self.assertEqual(config.qps, 0.5)
        self.assertEqual(config.max_queue_seconds, 4.0)
        self.assertEqual(config.hourly_request_limit, 12)
        self.assertEqual(config.daily_character_limit, 24_000)


class TranslationChunkingTests(unittest.TestCase):
    def test_hard_boundary_never_splits_a_protected_token(self):
        token = "ZXQABC1230000QXZ"
        source = "A" * 19 + " " + token + "B" * 40

        chunks = split_translation_text(source, max_chars=24)

        self.assertTrue(any(token in chunk for chunk, _ in chunks))
        self.assertTrue(all(len(chunk) <= 24 for chunk, _ in chunks))
        self.assertEqual("".join(chunk + separator for chunk, separator in chunks), source)


class BaiduProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_transport_sends_credentials_and_parses_translation(self):
        observed = {}

        async def handler(request):
            observed["authorization"] = request.headers["Authorization"]
            observed["payload"] = json.loads(request.content)
            return httpx.Response(200, json={"error_code": "52000", "from": "en", "trans_result": [{"dst": "你好"}]})

        config = PaperTranslationConfig(True, "baidu", "app-id", "secret")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = BaiduTranslationProvider(config, client)
            result = await provider.translate("hello", "auto", "中文（简体）")

        self.assertEqual(observed["authorization"], "Bearer secret")
        self.assertEqual(observed["payload"]["appid"], "app-id")
        self.assertEqual(observed["payload"]["to"], "zh")
        self.assertEqual(result.translated_text, "你好")
        self.assertEqual(result.source_language, "en")

    async def test_invalid_language_code_is_rejected(self):
        with self.assertRaises(TranslationProviderError):
            _baidu_language_code("hello")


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

    async def test_in_flight_provider_timeout_is_conservatively_charged(self):
        class WaitingProvider:
            async def translate(self, text, source_language, target_language):
                await asyncio.Event().wait()

        service = PaperTranslationService(
            PaperTranslationConfig(
                enabled=True, provider="baidu", app_id="test-app", api_key="test-key",
                total_timeout_seconds=0.01,
            ),
            WaitingProvider(),
        )
        request = PaperTranslationRequest(source_text="uncertain", target_language="zh", source="selection")
        with patch("app.services.paper_translation.database_url", return_value=False), \
             patch("app.services.paper_translation.reserve_baidu_qps_slot", new_callable=AsyncMock, return_value=0.0):
            with self.assertRaises(BusinessError) as caught:
                await service.translate("reader-timeout", request)

        self.assertEqual(caught.exception.status, 504)
        self.assertEqual(service._daily_characters["reader-timeout"][1], len(request.source_text))

    async def test_cancelled_provider_call_keeps_attempted_characters_reserved(self):
        started = asyncio.Event()

        class WaitingProvider:
            async def translate(self, text, source_language, target_language):
                started.set()
                await asyncio.Event().wait()

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key"),
            WaitingProvider(),
        )
        request = PaperTranslationRequest(source_text="cancel me", target_language="zh", source="selection")
        with patch("app.services.paper_translation.database_url", return_value=False), \
             patch("app.services.paper_translation.reserve_baidu_qps_slot", new_callable=AsyncMock, return_value=0.0):
            task = asyncio.create_task(service.translate("reader-cancel", request))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(service._daily_characters["reader-cancel"][1], len(request.source_text))

    async def test_invalid_language_is_rejected_before_quota_reservation(self):
        class NeverCalledProvider:
            async def translate(self, text, source_language, target_language):
                raise AssertionError("invalid language must not reach provider")

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key"),
            NeverCalledProvider(),
        )
        request = PaperTranslationRequest(source_text="text", target_language="hello", source="selection")
        with patch("app.services.paper_translation.database_url", return_value=False), \
             patch.object(service, "_reserve_user_quota", new_callable=AsyncMock) as reserve:
            with self.assertRaises(BusinessError) as caught:
                await service.translate("reader-invalid", request)
        self.assertEqual(caught.exception.status, 422)
        reserve.assert_not_awaited()

    async def test_provider_timeout_persists_attempt_before_dispatch_and_settles_uncertain_usage(self):
        class FailingProvider:
            async def translate(self, text, source_language, target_language):
                raise TranslationProviderError("TIMEOUT")

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key", qps=0.5),
            FailingProvider(),
        )
        request = PaperTranslationRequest(source_text="provider timeout", target_language="zh", source="selection")
        with (
            patch("app.services.paper_translation.database_url", return_value=True),
            patch("app.services.paper_translation.reserve_translation_usage", new_callable=AsyncMock, return_value="reservation") as reserve_usage,
            patch("app.services.paper_translation.record_translation_attempt", new_callable=AsyncMock) as record_attempt,
            patch("app.services.paper_translation.record_translation_success", new_callable=AsyncMock) as record_success,
            patch("app.services.paper_translation.settle_translation_usage", new_callable=AsyncMock) as settle,
            patch("app.services.paper_translation.reserve_baidu_qps_slot", new_callable=AsyncMock, return_value=0.0) as reserve_slot,
        ):
            with self.assertRaises(BusinessError):
                await service.translate("reader-timeout", request)

        reserve_slot.assert_awaited_once_with(qps=0.5, max_queue_seconds=2.0)
        reserve_usage.assert_awaited_once_with(
            "reader-timeout", len(request.source_text),
            hourly_request_limit=10, daily_character_limit=30_000,
        )
        record_attempt.assert_awaited_once_with("reservation", len(request.source_text))
        settle.assert_awaited_once_with(
            "reservation", attempted_characters=len(request.source_text),
            succeeded_characters=0, succeeded=False,
        )
        record_success.assert_not_awaited()

    async def test_successful_provider_chunk_records_attempted_and_succeeded_usage(self):
        class EchoProvider:
            async def translate(self, text, source_language, target_language):
                return ProviderTranslation(text, "en")

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key"),
            EchoProvider(),
        )
        request = PaperTranslationRequest(source_text="hello", target_language="zh", source="selection")
        with (
            patch("app.services.paper_translation.database_url", return_value=True),
            patch("app.services.paper_translation.reserve_translation_usage", new_callable=AsyncMock, return_value="reservation"),
            patch("app.services.paper_translation.record_translation_attempt", new_callable=AsyncMock) as record_attempt,
            patch("app.services.paper_translation.record_translation_success", new_callable=AsyncMock) as record_success,
            patch("app.services.paper_translation.settle_translation_usage", new_callable=AsyncMock) as settle,
            patch("app.services.paper_translation.reserve_baidu_qps_slot", new_callable=AsyncMock, return_value=0.0),
        ):
            result = await service.translate("reader-success", request)

        self.assertEqual(result.translated_text, "hello")
        record_attempt.assert_awaited_once_with("reservation", len(request.source_text))
        record_success.assert_awaited_once_with(
            "reservation", len(request.source_text), len(request.source_text),
        )
        settle.assert_awaited_once_with(
            "reservation", attempted_characters=len(request.source_text),
            succeeded_characters=len(request.source_text), succeeded=True,
        )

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
