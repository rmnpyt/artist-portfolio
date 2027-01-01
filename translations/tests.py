from unittest import TestCase
from unittest.mock import Mock, patch

import requests
from .providers import (
    ProviderConfig, TranslationError, TranslationRequest, get_provider,
)


class TranslationProviderTests(TestCase):
    def setUp(self):
        self.config = ProviderConfig(
            provider="openai-compatible", base_url="http://localhost:11434/v1",
            model="local-model", allow_http=True,
        )
        self.request = TranslationRequest("سلام", "fa", "fr")

    @patch("translations.providers.requests.post")
    def test_local_adapter_no_key_and_no_network_until_called(self, post):
        provider = get_provider(self.config)
        post.assert_not_called()
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": "Bonjour"}, "finish_reason": "stop"}]
        }
        result = provider.translate(self.request)
        self.assertEqual(result.text, "Bonjour")
        self.assertEqual(result.model, "local-model")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("Authorization", kwargs["headers"])
        self.assertFalse(kwargs["allow_redirects"])

    @patch("translations.providers.requests.post")
    def test_cloud_config_uses_model_and_bearer_key(self, post):
        config = ProviderConfig("openai-compatible", "https://api.example.invalid/v1", "cloud-model", "secret")
        self.assertNotIn("secret", repr(config))
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = {"choices": [{"message": {"content": "Bonjour"}}]}
        self.assertEqual(get_provider(config).translate(self.request).text, "Bonjour")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer secret")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "cloud-model")

    @patch("translations.providers.requests.post")
    def test_timeout_is_redacted(self, post):
        post.side_effect = requests.Timeout("internal URL and details")
        with self.assertRaisesRegex(TranslationError, "^Translation provider unavailable"):
            get_provider(self.config).translate(self.request)

    @patch("translations.providers.requests.post")
    def test_rejects_truncated_and_malformed_answers(self, post):
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": "Bon"}, "finish_reason": "length"}]
        }
        with self.assertRaisesRegex(TranslationError, "incomplete"):
            get_provider(self.config).translate(self.request)
        post.return_value.json.return_value = {}
        with self.assertRaisesRegex(TranslationError, "Invalid"):
            get_provider(self.config).translate(self.request)

    @patch("translations.providers.requests.post")
    def test_invalid_languages_and_unconfigured_provider_fail_before_network(self, post):
        with self.assertRaises(TranslationError):
            get_provider(self.config).translate(TranslationRequest("bonjour", "fr", "fr"))
        with self.assertRaises(TranslationError):
            get_provider(ProviderConfig("unsupported", "", ""))
        with self.assertRaises(TranslationError):
            get_provider(ProviderConfig("openai-compatible", "http://localhost:11434/v1", "model"))
        post.assert_not_called()

    @patch("translations.providers.requests.post")
    def test_structured_translation_segments(self, post):
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": '["Bonjour", "le monde"]'}, "finish_reason": "stop"}]
        }
        result = get_provider(self.config).translate_segments(["سلام", "دنیا"], "fa", "fr")
        self.assertEqual(result.segments, ("Bonjour", "le monde"))
        self.assertEqual(post.call_count, 1)
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": '["Bonjour"]'}}]
        }
        with self.assertRaises(TranslationError):
            get_provider(self.config).translate_segments(["سلام", "دنیا"], "fa", "fr")

    def test_actual_http_contract_on_loopback(self):
        import json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.server.received = (self.path, body)
                result = json.dumps({"choices": [{"message": {"content": "Bonjour"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(result)))
                self.end_headers()
                self.wfile.write(result)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                config = ProviderConfig("openai-compatible", f"http://127.0.0.1:{server.server_port}/v1",
                                        "mock-http", allow_http=True)
                result = get_provider(config).translate(self.request)
                self.assertEqual(result.text, "Bonjour")
                self.assertEqual(server.received[0], "/v1/chat/completions")
                self.assertEqual(server.received[1]["model"], "mock-http")
            finally:
                server.shutdown()
                thread.join()
