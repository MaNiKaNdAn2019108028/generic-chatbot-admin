
from fastapi.testclient import TestClient

from app import main


client = TestClient(main.app)


def test_upload_endpoint_forwards_file_and_returns_metadata(monkeypatch):
    captured = {}

    def fake_upload(filename, content):
        captured["filename"] = filename
        captured["content"] = content

        return {
            "id": "generated-file-id",
            "type": "file",
            "name": filename,
            "location": "knowledge/uploads/generated-file-id.txt",
            "size": len(content),
            "status": "Uploaded",
        }

    monkeypatch.setattr(
        main,
        "upload_knowledge_file",
        fake_upload,
    )

    response = client.post(
        "/api/applications/demo-partner-app/knowledge/upload",
        files={
            "file": (
                "guide.txt",
                b"Partner knowledge content",
                "text/plain",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["applicationId"] == "demo-partner-app"
    assert response.json()["source"]["id"] == "generated-file-id"
    assert captured["filename"] == "guide.txt"
    assert captured["content"] == b"Partner knowledge content"


def test_upload_endpoint_rejects_unsupported_format(monkeypatch):
    def unexpected_upload(**kwargs):
        raise AssertionError("Unsupported files must not be forwarded.")

    monkeypatch.setattr(
        main,
        "upload_knowledge_file",
        unexpected_upload,
    )

    response = client.post(
        "/api/applications/demo-partner-app/knowledge/upload",
        files={
            "file": (
                "old-manual.doc",
                b"Legacy Word content",
                "application/msword",
            )
        },
    )

    assert response.status_code == 422


def test_upload_endpoint_rejects_oversized_file(monkeypatch):
    def unexpected_upload(**kwargs):
        raise AssertionError("Oversized files must not be forwarded.")

    monkeypatch.setattr(
        main,
        "upload_knowledge_file",
        unexpected_upload,
    )

    response = client.post(
        "/api/applications/demo-partner-app/knowledge/upload",
        files={
            "file": (
                "large.txt",
                b"x" * (main.MAX_UPLOAD_BYTES + 1),
                "text/plain",
            )
        },
    )

    assert response.status_code == 413


def test_upload_endpoint_rejects_empty_file(monkeypatch):
    def unexpected_upload(**kwargs):
        raise AssertionError("Empty files must not be forwarded.")

    monkeypatch.setattr(
        main,
        "upload_knowledge_file",
        unexpected_upload,
    )

    response = client.post(
        "/api/applications/demo-partner-app/knowledge/upload",
        files={
            "file": ("empty.txt", b"", "text/plain"),
        },
    )

    assert response.status_code == 422


def test_upload_endpoint_handles_chatbot_unavailable(monkeypatch):
    def fail_upload(filename, content):
        raise main.ChatbotClientError("Could not reach the chatbot.")

    monkeypatch.setattr(
        main,
        "upload_knowledge_file",
        fail_upload,
    )

    response = client.post(
        "/api/applications/demo-partner-app/knowledge/upload",
        files={
            "file": ("guide.txt", b"Knowledge content", "text/plain"),
        },
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The chatbot upload service could not accept the file."
    )


def test_upload_endpoint_rejects_invalid_application_id():
    response = client.post(
        "/api/applications/invalid%20id/knowledge/upload",
        files={
            "file": ("guide.txt", b"Knowledge content", "text/plain"),
        },
    )

    assert response.status_code == 400