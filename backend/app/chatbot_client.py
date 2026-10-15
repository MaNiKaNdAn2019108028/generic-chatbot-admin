
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4


MAX_UPLOAD_BYTES = 2_000_000

UPLOAD_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    ),
}


class ChatbotClientError(RuntimeError):
    """Raised when the Admin backend cannot reach the chatbot service."""


def _get_chatbot_settings() -> tuple[str, str]:
    """Read the chatbot URL and shared secret from backend settings."""

    base_url = os.getenv("CHATBOT_INTERNAL_API_URL", "").strip().rstrip("/")
    api_key = os.getenv("ORCHESTRATE_INTERNAL_API_KEY", "").strip()

    if not base_url:
        raise ChatbotClientError(
            "Chatbot internal API URL is not configured."
        )

    if not api_key:
        raise ChatbotClientError(
            "Internal API authentication is not configured."
        )

    parsed = urlsplit(base_url)

    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ChatbotClientError(
            "Chatbot internal API URL is invalid."
        )

    if (
        os.getenv("APP_ENV", "development").lower() == "production"
        and parsed.scheme != "https"
    ):
        raise ChatbotClientError(
            "Production chatbot connections must use HTTPS."
        )

    return base_url, api_key


def _read_json_response(response_body: str) -> dict:
    """Parse and validate a JSON object returned by the chatbot."""

    try:
        result = json.loads(response_body)
    except json.JSONDecodeError:
        raise ChatbotClientError(
            "Chatbot returned an invalid response."
        ) from None

    if not isinstance(result, dict):
        raise ChatbotClientError(
            "Chatbot returned an invalid response."
        )

    return result


def stage_knowledge_set(knowledge_config: dict) -> dict:
    """
    Ask the chatbot to stage a complete knowledge set.

    This does not activate knowledge or publish Admin configuration.
    """

    if not isinstance(knowledge_config, dict):
        raise ChatbotClientError(
            "Knowledge configuration must be an object."
        )

    sources = knowledge_config.get("sources", [])

    if not isinstance(sources, list):
        raise ChatbotClientError(
            "Knowledge sources must be a list."
        )

    base_url, api_key = _get_chatbot_settings()

    payload = json.dumps({"sources": sources}).encode("utf-8")

    request = Request(
        f"{base_url}/api/internal/knowledge/stage",
        data=payload,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Internal-API-Key": api_key,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=60) as response:
            response_body = response.read().decode("utf-8")

    except HTTPError as exc:
        exc.close()
        raise ChatbotClientError(
            f"Chatbot rejected the staging request (HTTP {exc.code})."
        ) from None

    except (URLError, TimeoutError, OSError):
        raise ChatbotClientError(
            "Could not reach the chatbot staging service."
        ) from None

    except UnicodeDecodeError:
        raise ChatbotClientError(
            "Chatbot returned an invalid response."
        ) from None

    result = _read_json_response(response_body)

    knowledge_set_id = result.get("knowledge_set_id")

    if (
        result.get("status") != "staged"
        or not isinstance(knowledge_set_id, str)
        or not knowledge_set_id.strip()
        or not isinstance(result.get("empty"), bool)
    ):
        raise ChatbotClientError(
            "Chatbot did not confirm successful knowledge staging."
        )

    return result


def cleanup_obsolete_knowledge(knowledge_set_id: str) -> dict:
    """
    Ask the chatbot to remove obsolete vectors after publication.

    The chatbot verifies that this knowledge set is currently active
    before it deletes anything.
    """
    if (
        not isinstance(knowledge_set_id, str)
        or not knowledge_set_id.strip()
    ):
        raise ChatbotClientError(
            "An active knowledge-set ID is required for cleanup."
        )

    knowledge_set_id = knowledge_set_id.strip()
    base_url, api_key = _get_chatbot_settings()

    payload = json.dumps(
        {"knowledge_set_id": knowledge_set_id}
    ).encode("utf-8")

    request = Request(
        f"{base_url}/api/internal/knowledge/cleanup",
        data=payload,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Internal-API-Key": api_key,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=60) as response:
            response_body = response.read().decode("utf-8")

    except HTTPError as exc:
        status_code = exc.code
        exc.close()
        raise ChatbotClientError(
            "Chatbot could not confirm obsolete knowledge cleanup "
            f"(HTTP {status_code})."
        ) from None

    except (URLError, TimeoutError, OSError):
        raise ChatbotClientError(
            "Could not reach the chatbot cleanup service."
        ) from None

    except UnicodeDecodeError:
        raise ChatbotClientError(
            "Chatbot returned an invalid cleanup response."
        ) from None

    result = _read_json_response(response_body)

    if (
        result.get("status") != "cleaned"
        or result.get("active_knowledge_set_id") != knowledge_set_id
    ):
        raise ChatbotClientError(
            "Chatbot did not confirm cleanup of the active knowledge set."
        )

    return result



def _safe_multipart_filename(filename: str, extension: str) -> str:
    """Create a safe ASCII filename for the multipart request header."""

    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]

    # Replace unsafe characters instead of placing user-controlled header
    # characters, such as quotes or line breaks, into the multipart header.
    safe_name = "".join(
        character
        if (
            character.isascii()
            and (character.isalnum() or character in "._- ")
        )
        else "_"
        for character in basename
    ).strip(" .")

    if not safe_name:
        safe_name = f"upload{extension}"

    if not safe_name.lower().endswith(extension):
        safe_name = f"upload{extension}"

    return safe_name[:200]


def upload_knowledge_file(filename: str, content: bytes) -> dict:
    """
    Forward a real document to the chatbot's authenticated upload endpoint.

    Only supported document types and bounded file contents are sent.
    """

    if not isinstance(filename, str) or not filename.strip():
        raise ChatbotClientError("A filename is required.")

    if not isinstance(content, bytes) or not content:
        raise ChatbotClientError("The uploaded document is empty.")

    if len(content) > MAX_UPLOAD_BYTES:
        raise ChatbotClientError("The uploaded document is too large.")

    extension = (
        filename.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[-1]
    )

    if "." not in filename.replace("\\", "/").rsplit("/", 1)[-1]:
        raise ChatbotClientError(
            "Unsupported document type. Use PDF, TXT, MD or DOCX."
        )

    extension = f".{extension.lower()}"

    content_type = UPLOAD_CONTENT_TYPES.get(extension)

    if content_type is None:
        raise ChatbotClientError(
            "Unsupported document type. Use PDF, TXT, MD or DOCX."
        )

    base_url, api_key = _get_chatbot_settings()

    boundary = f"----OrchestrateUpload{uuid4().hex}"
    safe_filename = _safe_multipart_filename(filename, extension)

    # Construct one bounded multipart request without adding another
    # HTTP dependency to the Admin backend.
    header = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; '
        f'filename="{safe_filename}"\r\n'
        f"Content-Type: {content_type}\r\n"
        "\r\n"
    ).encode("ascii")

    closing_boundary = f"\r\n--{boundary}--\r\n".encode("ascii")
    body = header + content + closing_boundary

    request = Request(
        f"{base_url}/api/internal/knowledge/upload",
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Internal-API-Key": api_key,
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=60) as response:
            response_body = response.read().decode("utf-8")

    except HTTPError as exc:
        exc.close()
        raise ChatbotClientError(
            f"Chatbot rejected the upload (HTTP {exc.code})."
        ) from None

    except (URLError, TimeoutError, OSError):
        raise ChatbotClientError(
            "Could not reach the chatbot upload service."
        ) from None

    except UnicodeDecodeError:
        raise ChatbotClientError(
            "Chatbot returned an invalid upload response."
        ) from None

    result = _read_json_response(response_body)

    if (
        result.get("status") != "Uploaded"
        or result.get("type") != "file"
        or not isinstance(result.get("id"), str)
        or not result["id"].strip()
        or not isinstance(result.get("location"), str)
        or not result["location"].startswith("knowledge/uploads/")
        or result.get("size") != len(content)
    ):
        raise ChatbotClientError(
            "Chatbot did not confirm a valid uploaded document."
        )

    return result