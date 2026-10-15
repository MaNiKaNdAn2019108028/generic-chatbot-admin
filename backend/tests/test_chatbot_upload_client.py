
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import URLError

from app.chatbot_client import (
    ChatbotClientError,
    upload_knowledge_file,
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


def valid_upload_result(size):
    return {
        "id": "generated-id",
        "type": "file",
        "name": "guide.txt",
        "location": "knowledge/uploads/generated-id.txt",
        "size": size,
        "status": "Uploaded",
    }


class ChatbotUploadClientTests(unittest.TestCase):
    def setUp(self):
        env_patch = patch.dict(
            os.environ,
            {
                "CHATBOT_INTERNAL_API_URL": "http://127.0.0.1:8000",
                "ORCHESTRATE_INTERNAL_API_KEY": "test-secret",
                "APP_ENV": "development",
            },
            clear=True,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    @patch("app.chatbot_client.urlopen")
    def test_upload_sends_file_bytes_and_internal_key(self, mock_urlopen):
        content = b"Example knowledge content"
        mock_urlopen.return_value = FakeResponse(
            valid_upload_result(len(content))
        )

        result = upload_knowledge_file("guide.txt", content)

        request = mock_urlopen.call_args.args[0]

        self.assertEqual(result["status"], "Uploaded")
        self.assertEqual(result["id"], "generated-id")
        self.assertEqual(
            request.full_url,
            "http://127.0.0.1:8000/api/internal/knowledge/upload",
        )
        self.assertEqual(
            request.get_header("X-internal-api-key"),
            "test-secret",
        )
        self.assertIn(b'name="file"', request.data)
        self.assertIn(b'filename="guide.txt"', request.data)
        self.assertIn(content, request.data)

    @patch("app.chatbot_client.urlopen")
    def test_unsupported_extension_is_rejected(self, mock_urlopen):
        with self.assertRaisesRegex(
            ChatbotClientError,
            "Unsupported document type",
        ):
            upload_knowledge_file("legacy.doc", b"content")

        mock_urlopen.assert_not_called()

    @patch("app.chatbot_client.urlopen")
    def test_oversized_file_is_rejected(self, mock_urlopen):
        content = b"x" * (
            __import__("app.chatbot_client", fromlist=["MAX_UPLOAD_BYTES"])
            .MAX_UPLOAD_BYTES
            + 1
        )

        with self.assertRaisesRegex(
            ChatbotClientError,
            "too large",
        ):
            upload_knowledge_file("guide.txt", content)

        mock_urlopen.assert_not_called()

    @patch("app.chatbot_client.urlopen")
    def test_empty_file_is_rejected(self, mock_urlopen):
        with self.assertRaisesRegex(
            ChatbotClientError,
            "empty",
        ):
            upload_knowledge_file("guide.txt", b"")

        mock_urlopen.assert_not_called()

    @patch("app.chatbot_client.urlopen")
    def test_connection_failure_is_handled(self, mock_urlopen):
        mock_urlopen.side_effect = URLError("Connection refused")

        with self.assertRaisesRegex(
            ChatbotClientError,
            "Could not reach",
        ):
            upload_knowledge_file("guide.txt", b"Content")

    @patch("app.chatbot_client.urlopen")
    def test_unconfirmed_upload_response_is_rejected(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(
            {
                "status": "failed",
                "id": "generated-id",
                "type": "file",
                "location": "knowledge/uploads/generated-id.txt",
                "size": 7,
            }
        )

        with self.assertRaisesRegex(
            ChatbotClientError,
            "did not confirm",
        ):
            upload_knowledge_file("guide.txt", b"Content")


if __name__ == "__main__":
    unittest.main()