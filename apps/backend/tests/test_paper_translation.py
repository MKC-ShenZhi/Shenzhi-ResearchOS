import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.core.config import PaperTranslationConfig, paper_translation_config
from app.core.errors import BusinessError
from app.integrations.translation.baidu import BaiduTranslationProvider, _baidu_language_code
from app.integrations.translation.microsoft import MicrosoftTranslationProvider
from app.integrations.translation.provider import ProviderTranslation, TranslationProviderError
from app.integrations.translation.youdao import YoudaoTranslationProvider, _youdao_input, _youdao_sign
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
    def test_selects_microsoft_from_paper_translation_provider(self):
        values = {
            "PAPER_TRANSLATION_ENABLED": "true",
            "PAPER_TRANSLATION_PROVIDER": "microsoft",
            "MICROSOFT_TRANSLATION_API_KEY": "microsoft-key",
            "MICROSOFT_TRANSLATION_REGION": "eastus",
            "MICROSOFT_TRANSLATION_MONTHLY_CHAR_LIMIT": "1800000",
            "MICROSOFT_TRANSLATION_CHARS_PER_MINUTE": "30000",
        }
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertEqual(config.provider, 'microsoft')
        self.assertTrue(config.configured)
        self.assertEqual(config.active_monthly_character_limit, 1_800_000)
        self.assertEqual(config.active_characters_per_minute, 30_000)

    def test_rejects_untrusted_microsoft_endpoint(self):
        values = {
            "PAPER_TRANSLATION_ENABLED": "true",
            "PAPER_TRANSLATION_PROVIDER": "microsoft",
            "MICROSOFT_TRANSLATION_API_KEY": "microsoft-key",
            "MICROSOFT_TRANSLATION_REGION": "eastus",
            "MICROSOFT_TRANSLATION_ENDPOINT": "https://attacker.example/redirect",
        }
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertFalse(config.configured)

    def test_accepts_official_microsoft_geographic_endpoint(self):
        values = {
            "PAPER_TRANSLATION_ENABLED": "true",
            "PAPER_TRANSLATION_PROVIDER": "microsoft",
            "MICROSOFT_TRANSLATION_API_KEY": "microsoft-key",
            "MICROSOFT_TRANSLATION_REGION": "eastasia",
            "MICROSOFT_TRANSLATION_ENDPOINT": "https://api-apc.cognitive.microsofttranslator.com",
        }
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertTrue(config.configured)
        self.assertEqual(config.microsoft_endpoint_kind, 'global')

    def test_selects_youdao_from_server_environment_without_changing_baidu_defaults(self):
        values = {
            "PAPER_TRANSLATION_ENABLED": "true",
            "PAPER_TRANSLATION_PROVIDER": "youdao",
            "YOUDAO_TRANSLATION_APP_KEY": "youdao-app",
            "YOUDAO_TRANSLATION_APP_SECRET": "youdao-secret",
        }
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertEqual(config.provider, "youdao")
        self.assertTrue(config.configured)
        self.assertEqual(config.youdao_app_key, "youdao-app")
        self.assertEqual(config.active_max_request_chars, 5000)

    def test_selected_youdao_without_credentials_is_not_configured(self):
        values = {"PAPER_TRANSLATION_ENABLED": "true", "PAPER_TRANSLATION_PROVIDER": "youdao"}
        for key in ("YOUDAO_TRANSLATION_APP_KEY", "YOUDAO_TRANSLATION_APP_SECRET"):
            values[key] = ""
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertFalse(config.configured)

    def test_invalid_provider_is_not_configured(self):
        values = {"PAPER_TRANSLATION_ENABLED": "true", "PAPER_TRANSLATION_PROVIDER": "unknown"}
        with patch.dict("os.environ", values, clear=False):
            config = paper_translation_config()
        self.assertFalse(config.configured)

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

    def test_zero_microsoft_request_limit_uses_safe_default(self):
        with patch.dict("os.environ", {"MICROSOFT_TRANSLATION_MAX_REQUEST_CHARS": "0"}, clear=False):
            config = paper_translation_config()
        self.assertEqual(config.microsoft_max_request_chars, 6000)

    def test_daily_character_limit_allows_90000_for_local_testing(self):
        with patch.dict("os.environ", {"PAPER_TRANSLATION_DAILY_CHARACTER_LIMIT": "90000"}, clear=False):
            config = paper_translation_config()
        self.assertEqual(config.daily_character_limit, 90_000)


class TranslationChunkingTests(unittest.TestCase):
    def test_hard_boundary_never_splits_a_protected_token(self):
        token = "ZXQABC1230000QXZ"
        source = "A" * 19 + " " + token + "B" * 40

        chunks = split_translation_text(source, max_chars=24)

        self.assertTrue(any(token in chunk for chunk, _ in chunks))
        self.assertTrue(all(len(chunk) <= 24 for chunk, _ in chunks))
        self.assertEqual("".join(chunk + separator for chunk, separator in chunks), source)

    def test_billable_character_counter_controls_chunk_boundaries(self):
        count = lambda value: len(value) + sum(ord(character) > 0xFFFF for character in value)
        chunks = split_translation_text("A😀BC", 3, character_count=count)
        self.assertEqual([chunk for chunk, _ in chunks], ["A😀", "BC"])


class MicrosoftProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_2026_api_request_uses_selected_config_and_parses_detection(self):
        observed = {}

        async def handler(request):
            observed['url'] = str(request.url)
            observed['key'] = request.headers['Ocp-Apim-Subscription-Key']
            observed['region'] = request.headers['Ocp-Apim-Subscription-Region']
            observed['payload'] = json.loads(request.content)
            return httpx.Response(200, json={'value': [{
                'detectedLanguage': {'language': 'en', 'score': 0.99},
                'translations': [{'text': '你好', 'language': 'zh-Hans'}],
            }]})

        config = PaperTranslationConfig(
            True, 'microsoft', '', '', microsoft_api_key='secret-key',
            microsoft_region='eastus',
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await MicrosoftTranslationProvider(config, client).translate(
                'hello', 'auto', '中文（简体）',
            )

        self.assertIn('/translate?api-version=2026-06-06', observed['url'])
        self.assertEqual(observed['key'], 'secret-key')
        self.assertEqual(observed['region'], 'eastus')
        self.assertEqual(observed['payload']['inputs'][0]['targets'], [
            {'language': 'zh-Hans', 'deploymentName': 'general'},
        ])
        self.assertNotIn('language', observed['payload']['inputs'][0])
        self.assertEqual(result.translated_text, '你好')
        self.assertEqual(result.source_language, 'en')

    async def test_billable_characters_count_supplementary_code_points_twice(self):
        provider = MicrosoftTranslationProvider(PaperTranslationConfig(
            True, 'microsoft', '', '', microsoft_api_key='key', microsoft_region='region',
        ), httpx.AsyncClient())
        try:
            self.assertEqual(provider.billable_characters('A😀'), 3)
        finally:
            await provider.client.aclose()

    async def test_auth_failure_does_not_expose_response_body(self):
        async def handler(request):
            return httpx.Response(401, text='secret diagnostic detail')

        config = PaperTranslationConfig(
            True, 'microsoft', '', '', microsoft_api_key='key', microsoft_region='region',
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(TranslationProviderError) as caught:
                await MicrosoftTranslationProvider(config, client).translate('hi', 'auto', 'en')
        self.assertEqual(caught.exception.code, 'MICROSOFT_AUTH_FAILED')
        self.assertNotIn('secret diagnostic detail', str(caught.exception))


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


class YoudaoProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_v3_signature_and_input_length_boundaries(self):
        self.assertEqual(_youdao_input("中" * 20), "中" * 20)
        self.assertEqual(_youdao_input("中" * 21), "中" * 10 + "21" + "中" * 10)
        self.assertEqual(
            _youdao_sign("key", "secret", "hello", "salt", "123"),
            __import__("hashlib").sha256(b"keyhellosalt123secret").hexdigest(),
        )
        self.assertEqual(len(_youdao_input("😀" * 21)), 22)

    async def test_mock_transport_sends_form_and_parses_result(self):
        observed = {}

        async def handler(request):
            observed["content_type"] = request.headers["content-type"]
            observed["form"] = httpx.QueryParams(request.content.decode())
            return httpx.Response(200, json={"errorCode": "0", "translation": ["你好"]})

        config = PaperTranslationConfig(
            True, "youdao", "", "", youdao_app_key="app-key", youdao_app_secret="app-secret",
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await YoudaoTranslationProvider(config, client).translate("hello", "auto", "中文（简体）")

        self.assertIn("application/x-www-form-urlencoded", observed["content_type"])
        self.assertEqual(observed["form"]["q"], "hello")
        self.assertEqual(observed["form"]["appKey"], "app-key")
        self.assertEqual(observed["form"]["from"], "auto")
        self.assertEqual(observed["form"]["to"], "zh-CHS")
        self.assertEqual(observed["form"]["signType"], "v3")
        self.assertEqual(result.translated_text, "你好")
        self.assertEqual(result.source_language, "auto")

    async def test_business_error_is_normalized_without_exposing_upstream_body(self):
        async def handler(request):
            return httpx.Response(200, json={"errorCode": "202", "errorMessage": "private detail"})

        config = PaperTranslationConfig(
            True, "youdao", "", "", youdao_app_key="app-key", youdao_app_secret="app-secret",
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaises(TranslationProviderError) as caught:
                await YoudaoTranslationProvider(config, client).translate("hello", "auto", "en")
        self.assertEqual(caught.exception.code, "YOUDAO_SIGNATURE_INVALID")
        self.assertNotIn("private detail", str(caught.exception))


class PaperTranslationQuotaTests(unittest.IsolatedAsyncioTestCase):
    async def test_detected_source_language_is_reused_for_later_chunks(self):
        class DetectingProvider:
            def __init__(self):
                self.source_languages = []

            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

            async def translate(self, text, source_language, target_language):
                self.source_languages.append(source_language)
                return ProviderTranslation(text, "en")

        provider = DetectingProvider()
        service = PaperTranslationService(
            PaperTranslationConfig(True, "baidu", "app", "key", max_request_chars=8),
            provider,
        )
        request = PaperTranslationRequest(
            source_text="first chunk second chunk",
            target_language="中文（简体）",
            source="abstract",
        )

        with (
            patch("app.services.paper_translation.database_url", return_value=False),
            patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0),
        ):
            await service.translate("reader-language", request)

        self.assertGreater(len(provider.source_languages), 1)
        self.assertEqual(provider.source_languages, ["auto", *(["en"] * (len(provider.source_languages) - 1))])

    async def test_daily_character_usage_counts_only_text_sent_to_provider(self):
        class EchoProvider:
            def __init__(self):
                self.chunks = []

            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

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
            patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0),
        ):
            result = await service.translate("reader-1", request)

        self.assertEqual(result.translated_text, request.source_text)
        self.assertEqual(service._daily_characters["reader-1"][1], sum(map(len, provider.chunks)))
        self.assertLess(service._daily_characters["reader-1"][1], len(request.source_text))

    async def test_in_flight_provider_timeout_is_conservatively_charged(self):
        class WaitingProvider:
            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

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
             patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0):
            with self.assertRaises(BusinessError) as caught:
                await service.translate("reader-timeout", request)

        self.assertEqual(caught.exception.status, 504)
        self.assertEqual(service._daily_characters["reader-timeout"][1], len(request.source_text))

    async def test_cancelled_provider_call_keeps_attempted_characters_reserved(self):
        started = asyncio.Event()

        class WaitingProvider:
            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

            async def translate(self, text, source_language, target_language):
                started.set()
                await asyncio.Event().wait()

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key"),
            WaitingProvider(),
        )
        request = PaperTranslationRequest(source_text="cancel me", target_language="zh", source="selection")
        with patch("app.services.paper_translation.database_url", return_value=False), \
             patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0):
            task = asyncio.create_task(service.translate("reader-cancel", request))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(service._daily_characters["reader-cancel"][1], len(request.source_text))

    async def test_invalid_language_is_rejected_before_quota_reservation(self):
        class NeverCalledProvider:
            def validate_target_language(self, language):
                if language == 'hello':
                    raise TranslationProviderError('UNSUPPORTED_LANGUAGE')

            def billable_characters(self, text):
                return len(text)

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
            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

            async def translate(self, text, source_language, target_language):
                raise TranslationProviderError("TIMEOUT")

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key", qps=0.5),
            FailingProvider(),
        )
        request = PaperTranslationRequest(source_text="provider timeout", target_language="zh", source="selection")
        with (
            patch("app.services.paper_translation.database_url", return_value=True),
            patch("app.services.paper_translation.reserve_translation_provider_usage", new_callable=AsyncMock, return_value="provider-reservation"),
            patch("app.services.paper_translation.record_translation_provider_attempt", new_callable=AsyncMock),
            patch("app.services.paper_translation.record_translation_provider_success", new_callable=AsyncMock),
            patch("app.services.paper_translation.settle_translation_provider_usage", new_callable=AsyncMock),
            patch("app.services.paper_translation.reserve_translation_usage", new_callable=AsyncMock, return_value="reservation") as reserve_usage,
            patch("app.services.paper_translation.record_translation_attempt", new_callable=AsyncMock) as record_attempt,
            patch("app.services.paper_translation.record_translation_success", new_callable=AsyncMock) as record_success,
            patch("app.services.paper_translation.settle_translation_usage", new_callable=AsyncMock) as settle,
            patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0) as reserve_slot,
        ):
            with self.assertRaises(BusinessError):
                await service.translate("reader-timeout", request)

        reserve_slot.assert_awaited_once_with(
            provider='baidu', characters=len(request.source_text), characters_per_minute=0,
            qps=0.5, max_queue_seconds=2.0,
        )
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
            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

            async def translate(self, text, source_language, target_language):
                return ProviderTranslation(text, "en")

        service = PaperTranslationService(
            PaperTranslationConfig(enabled=True, provider="baidu", app_id="test-app", api_key="test-key"),
            EchoProvider(),
        )
        request = PaperTranslationRequest(source_text="hello", target_language="zh", source="selection")
        with (
            patch("app.services.paper_translation.database_url", return_value=True),
            patch("app.services.paper_translation.reserve_translation_provider_usage", new_callable=AsyncMock, return_value="provider-reservation"),
            patch("app.services.paper_translation.record_translation_provider_attempt", new_callable=AsyncMock),
            patch("app.services.paper_translation.record_translation_provider_success", new_callable=AsyncMock),
            patch("app.services.paper_translation.settle_translation_provider_usage", new_callable=AsyncMock),
            patch("app.services.paper_translation.reserve_translation_usage", new_callable=AsyncMock, return_value="reservation"),
            patch("app.services.paper_translation.record_translation_attempt", new_callable=AsyncMock) as record_attempt,
            patch("app.services.paper_translation.record_translation_success", new_callable=AsyncMock) as record_success,
            patch("app.services.paper_translation.settle_translation_usage", new_callable=AsyncMock) as settle,
            patch("app.services.paper_translation.reserve_translation_qps_slot", new_callable=AsyncMock, return_value=0.0),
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
            def validate_target_language(self, language):
                return None

            def billable_characters(self, text):
                return len(text)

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
        self.assertIn("翻译配置", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
