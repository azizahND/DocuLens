import unittest
from types import SimpleNamespace
from unittest.mock import patch

from google.genai.errors import ServerError

import app


class GeminiRetryTests(unittest.TestCase):
    def setUp(self):
        self.original_key = app.GEMINI_API_KEY
        self.original_model = app.GEMINI_MODEL
        self.original_fallback = app.GEMINI_FALLBACK_MODEL
        app.GEMINI_API_KEY = "test-key"
        app.GEMINI_MODEL = "primary-model"
        app.GEMINI_FALLBACK_MODEL = "fallback-model"

    def tearDown(self):
        app.GEMINI_API_KEY = self.original_key
        app.GEMINI_MODEL = self.original_model
        app.GEMINI_FALLBACK_MODEL = self.original_fallback

    @staticmethod
    def unavailable_error():
        return ServerError(
            503,
            {
                "error": {
                    "code": 503,
                    "message": "Temporarily unavailable",
                    "status": "UNAVAILABLE",
                }
            },
        )

    @patch("app.time.sleep")
    @patch("google.genai.Client")
    def test_retries_primary_model_after_503(self, client_class, sleep):
        client = client_class.return_value
        response = SimpleNamespace(text="OK")
        client.models.generate_content.side_effect = [
            self.unavailable_error(),
            response,
        ]

        result = app.generate_gemini("prompt", None)

        self.assertEqual(result[0], response)
        self.assertEqual(result[1], "primary-model")
        self.assertEqual(result[3], 2)
        sleep.assert_called_once()

    @patch("app.time.sleep")
    @patch("google.genai.Client")
    def test_uses_fallback_after_primary_retries(self, client_class, sleep):
        client = client_class.return_value
        response = SimpleNamespace(text="Fallback answer")
        client.models.generate_content.side_effect = [
            self.unavailable_error(),
            self.unavailable_error(),
            response,
        ]

        result = app.generate_gemini("prompt", None)

        self.assertEqual(result[0], response)
        self.assertEqual(result[1], "fallback-model")
        self.assertEqual(result[3], 3)

    @patch("app.time.sleep")
    @patch("google.genai.Client")
    def test_reports_friendly_error_after_all_models_return_503(
        self, client_class, sleep
    ):
        client = client_class.return_value
        client.models.generate_content.side_effect = [
            self.unavailable_error(),
            self.unavailable_error(),
            self.unavailable_error(),
            self.unavailable_error(),
        ]

        with self.assertRaises(app.GeminiUnavailableError) as error:
            app.generate_gemini("prompt", None)

        self.assertIn("Gemini sedang sibuk", str(error.exception))
        self.assertEqual(error.exception.attempts, 4)
