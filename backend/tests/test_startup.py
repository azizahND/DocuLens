import unittest
from unittest.mock import patch

import app


class StartupTests(unittest.TestCase):
    def test_rag_initialization_runs_in_a_background_thread(self):
        with patch("app.threading.Thread") as thread_class:
            app.start_rag_initialization()

        thread_class.assert_called_once_with(target=app.init_rag, daemon=True)
        thread_class.return_value.start.assert_called_once_with()

    def test_upload_returns_service_unavailable_while_rag_is_loading(self):
        with patch("app.embedding_model", None), patch("app.collection", None):
            response = app.app.test_client().post(
                "/api/documents/upload",
                data={"file": (b"%PDF", "document.pdf")},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("masih dimuat", response.get_json()["error"])
