import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from app.chatbot_client import (
    ChatbotClientError,
    stage_knowledge_set,
)


class FakeResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.body


def valid_result():
    return {
        "knowledge_set_id": "test-set-123",
        "status": "staged",
        "empty": False,
        "source_count": 1,
        "document_count": 1,
        "chunk_count": 3,
    }


class ChatbotClientTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "CHATBOT_INTERNAL_API_URL": "http://127.0.0.1:8000",
                "ORCHESTRATE_INTERNAL_API_KEY": "test-secret",
                "APP_ENV": "development",
            },
            clear=True,
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    @patch("app.chatbot_client.urlopen")
    def test_successful_staging_sends_authenticated_request(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(valid_result())

        sources = [
            {
                "id": "manual",
                "type": "file",
                "location": "knowledge/guide.md",
                "capabilities": ["application_information"],
            }
        ]

        result = stage_knowledge_set({"sources": sources})

        self.assertEqual(result["status"], "staged")
        self.assertEqual(result["knowledge_set_id"], "test-set-123")

        request = mock_urlopen.call_args.args[0]

        self.assertEqual(
            request.full_url,
            "http://127.0.0.1:8000/api/internal/knowledge/stage",
        )
        self.assertEqual(
            request.get_header("X-internal-api-key"),
            "test-secret",
        )
        self.assertEqual(
            json.loads(request.data),
            {"sources": sources},
        )
        self.assertEqual(mock_urlopen.call_args.kwargs["timeout"], 60)

    @patch("app.chatbot_client.urlopen")
    def test_missing_chatbot_url_is_rejected(self, mock_urlopen):
        os.environ.pop("CHATBOT_INTERNAL_API_URL")

        with self.assertRaisesRegex(
            ChatbotClientError,
            "URL is not configured",
        ):
            stage_knowledge_set({"sources": []})

        mock_urlopen.assert_not_called()

    @patch("app.chatbot_client.urlopen")
    def test_missing_internal_key_is_rejected(self, mock_urlopen):
        os.environ.pop("ORCHESTRATE_INTERNAL_API_KEY")

        with self.assertRaisesRegex(
            ChatbotClientError,
            "authentication is not configured",
        ):
            stage_knowledge_set({"sources": []})

        mock_urlopen.assert_not_called()

    @patch("app.chatbot_client.urlopen")
    def test_chatbot_http_error_is_handled(self, mock_urlopen):
        mock_urlopen.side_effect = HTTPError(
            "http://127.0.0.1:8000/api/internal/knowledge/stage",
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"detail":"Invalid internal API credentials."}'),
        )

        with self.assertRaisesRegex(
            ChatbotClientError,
            "HTTP 401",
        ):
            stage_knowledge_set({"sources": []})

    @patch("app.chatbot_client.urlopen")
    def test_connection_error_is_handled(self, mock_urlopen):
        mock_urlopen.side_effect = URLError("Connection refused")

        with self.assertRaisesRegex(
            ChatbotClientError,
            "Could not reach",
        ):
            stage_knowledge_set({"sources": []})

    @patch("app.chatbot_client.urlopen")
    def test_non_staged_response_is_rejected(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(
            {
                "status": "failed",
                "knowledge_set_id": "test-set-123",
                "empty": False,
            }
        )

        with self.assertRaisesRegex(
            ChatbotClientError,
            "did not confirm",
        ):
            stage_knowledge_set({"sources": []})

    def test_invalid_knowledge_configuration_is_rejected(self):
        with self.assertRaisesRegex(
            ChatbotClientError,
            "must be an object",
        ):
            stage_knowledge_set([])

        with self.assertRaisesRegex(
            ChatbotClientError,
            "must be a list",
        ):
            stage_knowledge_set({"sources": "not-a-list"})


if __name__ == "__main__":
    unittest.main()