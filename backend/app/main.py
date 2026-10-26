
import hmac
import json
import logging
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen
from urllib.parse import urlsplit
from uuid import uuid4
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from app.chatbot_client import (
    MAX_UPLOAD_BYTES,
    ChatbotClientError,
    cleanup_obsolete_knowledge,
    stage_knowledge_set,
    upload_knowledge_file,
)

from fastapi import (
    FastAPI,
    File,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.chatbot_client import (
    MAX_UPLOAD_BYTES,
    ChatbotClientError,
    stage_knowledge_set,
    upload_knowledge_file,
)
from app.database import DATA_DIR, get_connection, init_db
from app.integration_validation import validate_integrations


logger = logging.getLogger(__name__)


# ============================================================
# Default application configuration
# ============================================================

DEFAULT_INSTRUCTIONS = (
    "You are the assistant for this application.\n\n"
    "Answer using only information from approved knowledge sources "
    "and authorized read-only integrations. Do not invent application "
    "facts. If information is unavailable, say so clearly. Never perform "
    "business-changing actions such as creating, modifying, deleting, "
    "cancelling, or refunding records."
)

DEFAULT_CONFIG = {
    "applicationName": "My application",
    "description": "",
    "purpose": "",
    "domains": "",
    "systemInstructions": DEFAULT_INSTRUCTIONS,
    "allowKnowledge": True,
    "allowReadOnlyApis": True,
}

DEFAULT_FRONTEND_SETTINGS = {
    "enabled": False,
    "label": "Ask AI",
    "size": 58,
    "backgroundMode": "gradient",
    "backgroundColor": "#215cff",
    "gradientEndColor": "#6e8dff",
    "textColor": "#ffffff",
    "fontSize": 13,
    "icon": "sparkles",
    "logoUrl": "",
    "shape": "oval",
    "displayMode": "logo-text",
    "entranceAnimation": "none",
    "attentionEffect": "none",
    "hoverEffect": "none",
    "clickEffect": "none",
    "chatWindowAnimation": "none",
    "welcomeBubbleEnabled": False,
    "welcomeMessage": "Hi! How can I help?",
    "welcomeDelaySeconds": 0,
    "notificationDotEnabled": False,
    "position": "bottom-right",
    "horizontalOffset": 24,
    "verticalOffset": 24,
    "mobileSize": 54,
}

FRONTEND_ASSET_DIR = DATA_DIR / "frontend_assets"
MAX_FRONTEND_LOGO_BYTES = 512_000
FRONTEND_LOGO_TYPES = {
    "image/png": (".png", lambda content: content.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/jpeg": (".jpg", lambda content: content.startswith(b"\xff\xd8\xff")),
    "image/webp": (".webp", lambda content: len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"),
}


def validate_frontend_settings(payload: dict) -> dict:
    """Validate the appearance-only settings stored outside the main config."""
    if not isinstance(payload, dict):
        raise ValueError("Frontend settings must be an object.")

    unknown = set(payload) - set(DEFAULT_FRONTEND_SETTINGS)
    if unknown:
        raise ValueError("Frontend settings contain unsupported fields.")

    settings = {**DEFAULT_FRONTEND_SETTINGS, **payload}
    if type(settings["enabled"]) is not bool:
        raise ValueError("Frontend enabled must be a boolean.")
    if not isinstance(settings["label"], str) or not settings["label"].strip() or len(settings["label"].strip()) > 24:
        raise ValueError("Launcher label must contain 1 to 24 characters.")
    settings["label"] = settings["label"].strip()
    size = settings["size"]
    legacy_sizes = {"small": 46, "medium": 58, "large": 68}
    if isinstance(size, str) and size in legacy_sizes:
        size = legacy_sizes[size]
    if type(size) is not int or not 44 <= size <= 100:
        raise ValueError("Launcher size must be between 44 and 100 pixels.")
    settings["size"] = size

    allowed_background_modes = {
        "gradient", "solid", "soft-gradient", "dark-gradient",
        "radial-gradient", "aurora-gradient",
    }
    if not isinstance(settings["backgroundMode"], str) or settings["backgroundMode"] not in allowed_background_modes:
        raise ValueError("Choose a supported professional background style.")

    allowed_shapes = {
        "circle", "oval", "pill", "rounded-square", "soft-square",
        "rounded-rectangle", "rounded-triangle", "soft-triangle",
        "rounded-diamond", "rounded-hexagon",
    }
    if not isinstance(settings["shape"], str) or settings["shape"] not in allowed_shapes:
        raise ValueError("Choose a supported launcher shape.")
    if not isinstance(settings["displayMode"], str) or settings["displayMode"] not in {"logo-only", "logo-text", "text-only"}:
        raise ValueError("Display mode must be logo-only, logo-text, or text-only.")

    allowed_entrance_animations = {"none", "fade", "slide-up", "pop", "bounce"}
    if settings["entranceAnimation"] not in allowed_entrance_animations:
        raise ValueError("Choose a supported launcher entrance animation.")

    if settings["attentionEffect"] not in {"none", "pulse", "glow"}:
        raise ValueError("Choose a supported launcher attention effect.")
    if settings["hoverEffect"] not in {"none", "lift", "grow", "glow"}:
        raise ValueError("Choose a supported launcher hover effect.")
    if settings["clickEffect"] not in {"none", "press"}:
        raise ValueError("Choose a supported launcher click effect.")
    if settings["chatWindowAnimation"] not in {"none", "fade", "slide-up", "scale"}:
        raise ValueError("Choose a supported chat window animation.")

    if type(settings["welcomeBubbleEnabled"]) is not bool:
        raise ValueError("Welcome bubble setting must be true or false.")
    if not isinstance(settings["welcomeMessage"], str) or len(settings["welcomeMessage"]) > 120:
        raise ValueError("Welcome message must be text no longer than 120 characters.")
    if type(settings["welcomeDelaySeconds"]) is not int or not 0 <= settings["welcomeDelaySeconds"] <= 30:
        raise ValueError("Welcome delay must be between 0 and 30 seconds.")
    if type(settings["notificationDotEnabled"]) is not bool:
        raise ValueError("Notification dot setting must be true or false.")
    if settings["position"] not in {"bottom-right", "bottom-left"}:
        raise ValueError("Choose bottom-right or bottom-left for the launcher position.")
    for offset_name in ("horizontalOffset", "verticalOffset"):
        if type(settings[offset_name]) is not int or not 8 <= settings[offset_name] <= 80:
            raise ValueError("Launcher edge spacing must be between 8 and 80 pixels.")
    if type(settings["mobileSize"]) is not int or not 44 <= settings["mobileSize"] <= 80:
        raise ValueError("Mobile launcher size must be between 44 and 80 pixels.")

    for key in ("backgroundColor", "gradientEndColor", "textColor"):
        value = settings[key]
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError(f"{key} must be a six-digit hexadecimal color.")
        settings[key] = value.lower()
    if type(settings["fontSize"]) is not int or not 10 <= settings["fontSize"] <= 24:
        raise ValueError("Launcher font size must be between 10 and 24 pixels.")
    if not isinstance(settings["icon"], str) or settings["icon"] not in {"sparkles", "chat", "bot", "none"}:
        raise ValueError("Choose a supported launcher icon.")
    logo_url = settings["logoUrl"]
    if not isinstance(logo_url, str) or len(logo_url) > 2048:
        raise ValueError("Launcher logo URL is invalid.")
    if logo_url:
        try:
            parsed = urlsplit(logo_url)
            is_local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            if (parsed.scheme != "https" and not is_local_http) or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError("Launcher logo URL must be HTTPS (or a local development URL).")
        except ValueError as exc:
            raise ValueError("Launcher logo URL is invalid.") from exc
    return settings


def load_frontend_settings(application_id: str) -> dict:
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT draft_json, active_json FROM frontend_settings WHERE application_id = ?",
            (application_id,),
        ).fetchone()
        if row is None:
            defaults = dict(DEFAULT_FRONTEND_SETTINGS)
            return {"applicationId": application_id, "draft": defaults, "active": dict(defaults)}
        draft = validate_frontend_settings(json.loads(row["draft_json"]))
        active = validate_frontend_settings(json.loads(row["active_json"])) if row["active_json"] else dict(DEFAULT_FRONTEND_SETTINGS)
        return {"applicationId": application_id, "draft": draft, "active": active}
    finally:
        connection.close()




# ============================================================
# Configuration models
# ============================================================

class DraftConfiguration(BaseModel):
    # Preserve configuration fields added by later phases.
    model_config = ConfigDict(extra="allow")

    applicationName: str = Field(
        default="My application",
        max_length=200,
    )
    description: str = Field(default="", max_length=5000)
    purpose: str = Field(default="", max_length=2000)
    domains: str = Field(default="", max_length=2000)
    systemInstructions: str = Field(
        default=DEFAULT_INSTRUCTIONS,
        max_length=20000,
    )
    allowKnowledge: bool = True
    allowReadOnlyApis: bool = True


# ============================================================
# Shared helpers
# ============================================================

def utc_now():
    return datetime.now(timezone.utc).isoformat()


def validate_application_id(application_id: str):
    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}",
        application_id,
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid application ID.",
        )


def authenticate_internal_api_key(provided_key: str) -> None:
    """Authenticate a trusted backend using the shared internal secret."""

    expected_key = os.getenv("ORCHESTRATE_INTERNAL_API_KEY", "")

    if not expected_key:
        raise HTTPException(
            status_code=503,
            detail="Internal API key is not configured.",
        )

    if not provided_key or not hmac.compare_digest(
        provided_key,
        expected_key,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid internal API key.",
        )


# ============================================================
# Application initialization
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Orchestrate Admin API",
    version="0.2.0",
    description="Backend for the Orchestrate AI Control Center.",
    lifespan=lifespan,
)


# ============================================================
# CORS: local development frontend
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:5176",
        "http://127.0.0.1:5176",
    ],
    allow_credentials=False,
    allow_methods=["GET", "PUT", "POST"],
    allow_headers=["Content-Type"],
)


# ============================================================
# Basic endpoints
# ============================================================

@app.get("/")
def read_root():
    return {
        "service": "orchestrate-admin-api",
        "message": "Orchestrate Admin API is running",
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "orchestrate-admin-api",
    }


# ============================================================
# Get application draft
# ============================================================

@app.get("/api/applications/{application_id}/draft")
def get_draft(application_id: str):
    validate_application_id(application_id)

    connection = get_connection()

    try:
        with connection:
            row = connection.execute(
                """
                SELECT draft_config_json, active_version
                FROM applications
                WHERE application_id = ?
                """,
                (application_id,),
            ).fetchone()

            if row is None:
                now = utc_now()

                connection.execute(
                    """
                    INSERT INTO applications (
                        application_id,
                        draft_config_json,
                        active_config_json,
                        active_version,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, NULL, 0, ?, ?)
                    """,
                    (
                        application_id,
                        json.dumps(DEFAULT_CONFIG),
                        now,
                        now,
                    ),
                )

                draft = DEFAULT_CONFIG.copy()
                active_version = 0

            else:
                draft = json.loads(row["draft_config_json"])
                active_version = row["active_version"]

        return {
            "applicationId": application_id,
            "draft": draft,
            "activeVersion": active_version,
        }

    finally:
        connection.close()


# ============================================================
# Save application draft
# ============================================================

@app.put("/api/applications/{application_id}/draft")
def save_draft(
    application_id: str,
    configuration: DraftConfiguration,
):
    validate_application_id(application_id)

    draft = configuration.model_dump()
    now = utc_now()

    connection = get_connection()

    try:
        with connection:
            connection.execute(
                """
                INSERT INTO applications (
                    application_id,
                    draft_config_json,
                    active_config_json,
                    active_version,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, NULL, 0, ?, ?)
                ON CONFLICT(application_id) DO UPDATE SET
                    draft_config_json = excluded.draft_config_json,
                    updated_at = excluded.updated_at
                """,
                (
                    application_id,
                    json.dumps(draft),
                    now,
                    now,
                ),
            )

            row = connection.execute(
                """
                SELECT active_version
                FROM applications
                WHERE application_id = ?
                """,
                (application_id,),
            ).fetchone()

        return {
            "applicationId": application_id,
            "message": "Draft saved successfully.",
            "draft": draft,
            "activeVersion": row["active_version"],
        }

    finally:
        connection.close()


# ============================================================
# Upload knowledge document
# ============================================================

@app.post("/api/applications/{application_id}/knowledge/upload")
async def upload_knowledge_endpoint(
    application_id: str,
    file: UploadFile = File(...),
):
    """
    Receive a document from the Admin frontend and forward it
    to the chatbot's authenticated upload service.

    Uploading does not index or publish the document.
    """

    validate_application_id(application_id)

    filename = file.filename

    if not isinstance(filename, str) or not filename.strip():
        await file.close()

        raise HTTPException(
            status_code=422,
            detail="A filename is required.",
        )

    # Check the extension before forwarding the file.
    safe_name = filename.replace("\\", "/").rsplit("/", 1)[-1]

    extension = (
        "." + safe_name.rsplit(".", 1)[-1].lower()
        if "." in safe_name
        else ""
    )

    supported_extensions = {".pdf", ".txt", ".md", ".docx"}

    if extension not in supported_extensions:
        await file.close()

        raise HTTPException(
            status_code=422,
            detail="Unsupported document type. Use PDF, TXT, MD or DOCX.",
        )

    try:
        # Read only one byte beyond the allowed limit.
        content = await file.read(MAX_UPLOAD_BYTES + 1)

    except Exception:
        logger.exception("Could not receive an Admin knowledge upload")

        raise HTTPException(
            status_code=400,
            detail="The uploaded document could not be received.",
        ) from None

    finally:
        await file.close()

    if not content:
        raise HTTPException(
            status_code=422,
            detail="The uploaded document is empty.",
        )

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="The uploaded document is too large.",
        )

    try:
        uploaded_source = upload_knowledge_file(
            filename=filename,
            content=content,
        )

        return {
            "applicationId": application_id,
            "source": uploaded_source,
        }

    except ChatbotClientError as exc:
        logger.warning(
            "Knowledge upload failed (%s).",
            type(exc).__name__,
        )

        if "not configured" in str(exc).lower():
            raise HTTPException(
                status_code=503,
                detail="The chatbot upload service is not configured.",
            ) from None

        raise HTTPException(
            status_code=502,
            detail="The chatbot upload service could not accept the file.",
        ) from None

    except Exception:
        logger.exception("Unexpected Admin knowledge upload error")

        raise HTTPException(
            status_code=502,
            detail="The chatbot upload service could not accept the file.",
        ) from None


# ============================================================
# Publish application configuration
# ============================================================

@app.post("/api/applications/{application_id}/publish")
def publish_configuration(application_id: str):
    validate_application_id(application_id)

    # --------------------------------------------------------
    # 1. Read a snapshot of the saved draft.
    # Do not hold a database write lock while Qdrant is indexed.
    # --------------------------------------------------------
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT draft_config_json, active_version
            FROM applications
            WHERE application_id = ?
            """,
            (application_id,),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Application draft not found. Save a draft first.",
            )

        saved_draft_json = row["draft_config_json"]
        observed_active_version = row["active_version"]

    finally:
        connection.close()

    # --------------------------------------------------------
    # 2. Validate the saved draft.
    # --------------------------------------------------------
    try:
        draft_data = json.loads(saved_draft_json)

        configuration = DraftConfiguration.model_validate(
            draft_data
        )

    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(
            status_code=422,
            detail="The saved configuration is invalid.",
        ) from exc

    published_config = configuration.model_dump()

    if not published_config["applicationName"].strip():
        raise HTTPException(
            status_code=422,
            detail="Application name is required.",
        )

    if not published_config["systemInstructions"].strip():
        raise HTTPException(
            status_code=422,
            detail="System instructions are required.",
        )

    # Validate integrations BEFORE indexing knowledge or changing the active version.
    try:
        validate_integrations(published_config.get("integrations", []))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # --------------------------------------------------------
    # 3. Validate the configured knowledge sources.
    # --------------------------------------------------------
    knowledge_config = published_config.get(
        "knowledge",
        {"sources": []},
    )

    if not isinstance(knowledge_config, dict):
        raise HTTPException(
            status_code=422,
            detail="Knowledge configuration must be an object.",
        )

    sources = knowledge_config.get("sources", [])

    if not isinstance(sources, list):
        raise HTTPException(
            status_code=422,
            detail="Knowledge sources must be a list.",
        )

    # Respect the partner's knowledge permission.
    # Disabled knowledge means stage an empty knowledge set.
    sources_to_stage = (
        sources
        if published_config.get("allowKnowledge") is True
        else []
    )

    # --------------------------------------------------------
    # 4. Stage the complete knowledge set BEFORE publication.
    # If staging fails, the existing published version remains
    # active because the database has not been updated.
    # --------------------------------------------------------
    try:
        staging_result = stage_knowledge_set(
            {"sources": sources_to_stage}
        )

    except ChatbotClientError:
        logger.warning(
            "Knowledge staging failed for application %s.",
            application_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Knowledge indexing failed. "
                "The previous published configuration remains active."
            ),
        ) from None

    knowledge_set_id = staging_result["knowledge_set_id"]

    # Publish the ID alongside the configuration so the chatbot
    # can retrieve exclusively from this version.
    published_config["knowledgeSetId"] = knowledge_set_id

    # --------------------------------------------------------
    # 5. Save and activate the configuration only if the draft
    # has not changed while the knowledge set was being staged.
    # --------------------------------------------------------
    connection = get_connection()

    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")

            current_row = connection.execute(
                """
                SELECT draft_config_json, active_version
                FROM applications
                WHERE application_id = ?
                """,
                (application_id,),
            ).fetchone()

            if current_row is None:
                raise HTTPException(
                    status_code=404,
                    detail="Application draft no longer exists.",
                )

            if (
                current_row["draft_config_json"] != saved_draft_json
                or current_row["active_version"]
                != observed_active_version
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The configuration changed while knowledge "
                        "was being indexed. Reload the draft and publish "
                        "again. The previous active version is unchanged."
                    ),
                )

            new_version = current_row["active_version"] + 1
            published_at = utc_now()

            published_json = json.dumps(published_config)

            connection.execute(
                """
                INSERT INTO configuration_versions (
                    application_id,
                    version,
                    configuration_json,
                    published_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    application_id,
                    new_version,
                    published_json,
                    published_at,
                ),
            )

            connection.execute(
                """
                UPDATE applications
                SET active_config_json = ?,
                    active_version = ?,
                    updated_at = ?
                WHERE application_id = ?
                """,
                (
                    published_json,
                    new_version,
                    published_at,
                    application_id,
                ),
            )
        # The new configuration is committed and active at this point.
        # Cleanup is best-effort: never report publication as failed
        # when only obsolete-vector cleanup needs to be retried.
        cleanup_status = "completed"
        cleanup_warning = None

        try:
            cleanup_obsolete_knowledge(knowledge_set_id)

        except Exception:
            logger.exception(
                "Configuration published for application %s, "
                "but obsolete knowledge cleanup is pending.",
                application_id,
            )
            cleanup_status = "pending"
            cleanup_warning = (
                "Configuration is active, but obsolete knowledge "
                "cleanup needs to be retried."
            )
            cleanup_status = "pending"
            cleanup_warning = (
                "Configuration is active, but obsolete knowledge "
                "cleanup needs to be retried."
            )

        return {
            "applicationId": application_id,
            "message": (
                "Configuration published and knowledge staged successfully."
            ),
            "activeVersion": new_version,
            "publishedAt": published_at,
            "activeConfiguration": published_config,
            "knowledge": {
                "status": staging_result["status"],
                "knowledgeSetId": knowledge_set_id,
                "empty": staging_result["empty"],
                "sourceCount": staging_result.get("source_count", 0),
                "documentCount": staging_result.get("document_count", 0),
                "cleanupStatus": cleanup_status,
                "cleanupWarning": cleanup_warning,
            },
        }

    finally:
        connection.close()


# ============================================================
@app.get("/api/applications/{application_id}/frontend-settings")
def get_frontend_settings(application_id: str):
    validate_application_id(application_id)
    return load_frontend_settings(application_id)


@app.post("/api/applications/{application_id}/frontend-settings/apply")
def apply_frontend_settings(application_id: str, payload: dict):
    """Apply launcher appearance independently of the main app configuration."""
    validate_application_id(application_id)
    try:
        settings = validate_frontend_settings(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    now = utc_now()
    settings_json = json.dumps(settings)
    connection = get_connection()
    try:
        with connection:
            connection.execute(
                """
                INSERT INTO frontend_settings (application_id, draft_json, active_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(application_id) DO UPDATE SET
                    draft_json = excluded.draft_json,
                    active_json = excluded.active_json,
                    updated_at = excluded.updated_at
                """,
                (application_id, settings_json, settings_json, now),
            )
    finally:
        connection.close()
    return {
        "applicationId": application_id,
        "message": "Frontend appearance applied.",
        "settings": settings,
        "appliedAt": now,
    }


@app.post("/api/applications/{application_id}/frontend-settings/logo")
async def upload_frontend_logo(
    application_id: str,
    request: Request,
    file: UploadFile = File(...),
):
    """Store a small raster logo asset; it is not activated until Apply."""
    validate_application_id(application_id)
    content_type = (file.content_type or "").lower()
    if content_type not in FRONTEND_LOGO_TYPES:
        raise HTTPException(status_code=415, detail="Use a PNG, JPEG, or WebP logo image.")

    content = await file.read(MAX_FRONTEND_LOGO_BYTES + 1)
    await file.close()
    if not content or len(content) > MAX_FRONTEND_LOGO_BYTES:
        raise HTTPException(status_code=413, detail="Logo files must be between 1 byte and 500 KB.")

    extension, signature_check = FRONTEND_LOGO_TYPES[content_type]
    if not signature_check(content):
        raise HTTPException(status_code=415, detail="The uploaded file does not match its image type.")

    filename = f"{uuid4().hex}{extension}"
    target_dir = FRONTEND_ASSET_DIR / application_id
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / filename).write_bytes(content)
    asset_url = (
        f"{str(request.base_url).rstrip('/')}"
        f"/api/public/applications/{application_id}/frontend-assets/{filename}"
    )
    return {"logoUrl": asset_url, "filename": filename}


@app.get("/api/public/applications/{application_id}/frontend-assets/{filename}")
def get_frontend_logo(application_id: str, filename: str):
    validate_application_id(application_id)
    if not re.fullmatch(r"[0-9a-f]{32}\.(?:png|jpg|webp)", filename):
        raise HTTPException(status_code=404, detail="Logo asset not found.")

    path = FRONTEND_ASSET_DIR / application_id / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Logo asset not found.")

    media_type = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[path.suffix]
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=3600",
        },
    )


@app.get("/api/internal/applications/{application_id}/frontend-settings/active")
def get_internal_frontend_settings(
    application_id: str,
    x_internal_api_key: str = Header(..., alias="X-Internal-API-Key"),
):
    validate_application_id(application_id)
    authenticate_internal_api_key(x_internal_api_key)
    return {
        "applicationId": application_id,
        "settings": load_frontend_settings(application_id)["active"],
    }


# System instruction AI suggestion endpoint v1
class SystemInstructionSuggestionRequest(BaseModel):
    """Partner request; applicationContext is backward-compatible input and is intentionally ignored."""

    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=3, max_length=4000)
    applicationContext: dict = Field(default_factory=dict)


def _read_admin_ai_setting(name: str) -> str:
    """Read an AI setting from the process environment or this Admin project's own .env."""
    value = os.getenv(name, "").strip()
    if value:
        return value

    backend_dir = Path(__file__).resolve().parents[1]
    candidate_files = (backend_dir / ".env", backend_dir.parent / ".env")
    for env_path in candidate_files:
        if not env_path.is_file():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8-sig").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, raw_value = stripped.split("=", 1)
                if key.strip() == name:
                    parsed = raw_value.strip()
                    if len(parsed) >= 2 and parsed[0] == parsed[-1] and parsed[0] in ("'", '\"'):
                        parsed = parsed[1:-1]
                    return parsed.strip()
        except OSError:
            logger.warning("Unable to read optional Admin AI configuration from %s", env_path)
    return ""


def _sanitize_instruction_context(raw_context: dict) -> dict:
    """Keep only concise, relevant profile/capability metadata; never forward URLs or secrets."""
    def text_value(key: str, limit: int) -> str:
        value = raw_context.get(key, "")
        return value.strip()[:limit] if isinstance(value, str) else ""

    safe = {
        "applicationName": text_value("applicationName", 200),
        "description": text_value("description", 2000),
        "purpose": text_value("purpose", 2000),
        "domains": text_value("domains", 2000),
        "allowKnowledge": raw_context.get("allowKnowledge") is True,
        "allowReadOnlyApis": raw_context.get("allowReadOnlyApis") is True,
    }

    integrations = raw_context.get("integrations", [])
    safe_integrations = []
    if isinstance(integrations, list):
        for item in integrations[:50]:
            if not isinstance(item, dict):
                continue
            capability = item.get("capability", "")
            method = item.get("method", "GET")
            access_type = item.get("accessType", "public")
            if not isinstance(capability, str) or not capability.strip():
                continue
            if method != "GET" or access_type not in ("public", "authenticated"):
                continue
            safe_integrations.append({
                "capability": capability.strip()[:120],
                "method": "GET",
                "accessType": access_type,
            })
    safe["integrations"] = safe_integrations

    sources = raw_context.get("knowledgeSources", [])
    safe_sources = []
    if isinstance(sources, list):
        for item in sources[:50]:
            if isinstance(item, str) and item.strip():
                safe_sources.append(item.strip()[:160])
            elif isinstance(item, dict):
                name = item.get("name") or item.get("title") or item.get("type")
                if isinstance(name, str) and name.strip():
                    safe_sources.append(name.strip()[:160])
    safe["knowledgeSources"] = safe_sources
    current = raw_context.get("currentInstructions", "")
    safe["currentInstructions"] = current.strip()[:12000] if isinstance(current, str) else ""
    return safe


# AI instruction factuality guard v1
_UNSUPPORTED_URL_RE = re.compile(r"\b(?:https?://|www\.)[^\s<>\])}]+", re.IGNORECASE)
_UNSUPPORTED_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_UNSUPPORTED_PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d .()/-]{5,}\d(?!\w)")
_UNSUPPORTED_CURRENCY_RE = re.compile(
    r"(?<!\w)(?:[$€£₹]\s*\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s*(?:USD|INR|EUR|GBP|dollars?|rupees?|euros?|pounds?)\b)",
    re.IGNORECASE,
)
_UNSUPPORTED_QUANTITY_RE = re.compile(
    r"\b(?P<number>\d{1,4})\s*(?:-\s*)?(?:(?:[a-z]{2,14}|on-site)\s+){0,3}"
    r"(?P<unit>hours?|hrs?|minutes?|mins?|days?|weeks?|months?|years?|sessions?|"
    r"images?|photos?|pictures?|pages?|prints?|deliverables?|guests?|poses?|locations?|"
    r"edits?|albums?|shoots?|packages?)\b",
    re.IGNORECASE,
)
_EXAMPLE_SECTION_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?[*_` ]{0,3}(?:example\s+interactions?|sample\s+(?:conversations?|dialogues?|interactions?))\b"
)

# Extra factuality checks: don't turn unprovided business examples/source types into apparent facts.
_UNSUPPORTED_OFFERING_EXAMPLE_RE = re.compile(
    r"(?i)\b(?:package(?:\s+(?:descriptions?|names?|inclusions?))?|services?|service offerings?|deliverables?|offerings?|products?)\b"
    r"[^\n]{0,160}(?:e\.g\.|for example|such as)\s*[^\n]{0,220}"
)
_UNSUPPORTED_CONTACT_EXAMPLE_RE = re.compile(
    r"(?i)\b(?:contact\s*(?:&|and)\s*support|contact\s+channels?|how\s+to\s+reach|reach\s+(?:the\s+)?(?:studio|business|company))\b"
    r"[^\n]{0,200}(?:e\.g\.|for example|such as)\s*[^\n]{0,120}\b(?:phone|email|website|booking\s+portal|contact\s+form|booking\s+page|social\s+media)\b"
)
_UNSUPPORTED_NAMED_BUSINESS_ITEM_RE = re.compile(
    r"[\u201c\u2018\"'](?P<value>[A-Z][^\u201c\u201d\u2018\u2019\"'\n]{2,100}"
    r"\b(?:package|session|collection|bundle|plan|album|service)\b[^\u201c\u201d\u2018\u2019\"'\n]*)[\u201d\u2019\"']",
    re.IGNORECASE,
)
_APPROVED_SOURCE_SECTION_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:\d+\s*[.)]\s*)?"
    r"(?:approved\s+(?:data\s+)?sources?|approved\s+source\s+rules?|knowledge\s+sources?|source\s+rules?|data\s+sources?)\b[^\r\n]*"
)
_UNPROVIDED_SOURCE_TYPE_PATTERNS = (
    ("internal database", re.compile(r"\b(?:internal|studio'?s|company'?s|business'?s)\s+(?:internal\s+)?database\b", re.IGNORECASE)),
    ("official website", re.compile(r"\b(?:(?:official|verified)\s+)?(?:studio|business|company|photography studio)\s+website\b|\bofficial website\b|\b(?:studio|business|company)'s\s+official website\b", re.IGNORECASE)),
    ("knowledge base", re.compile(r"\b(?:internal\s+|approved\s+|studio'?s\s+|company'?s\s+)?knowledge base\b", re.IGNORECASE)),
    ("marketing materials", re.compile(r"\b(?:verified\s+)?marketing\s+(?:materials|collateral)\b|\b(?:brochures?|flyers?)\b|\bofficially published materials\b", re.IGNORECASE)),
    ("business API or integration", re.compile(r"\b(?:catalog|booking|payment|customer|inventory|product)\s+(?:API|integration|endpoint)s?\b", re.IGNORECASE)),
)


def _approved_source_sections(content: str) -> list[str]:
    """Return the bodies of explicitly enumerated approved/data-source sections."""
    headings = list(_APPROVED_SOURCE_SECTION_RE.finditer(content))
    sections: list[str] = []
    for heading in headings:
        start = heading.end()
        next_heading = re.search(
            r"(?im)^\s*(?:#{1,6}\s+|\*\*[^*\r\n]+\*\*\s*$)",
            content[start:],
        )
        end = start + next_heading.start() if next_heading else len(content)
        sections.append(content[start:end])
    return sections



def _compact_fact(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _fact_was_supplied(value: str, partner_prompt: str) -> bool:
    """Treat a literal as supplied only when its complete normalized text or digits appear in the prompt."""
    if _compact_fact(value) and _compact_fact(value) in _compact_fact(partner_prompt):
        return True

    value_digits = re.sub(r"\D", "", value)
    prompt_digits = re.sub(r"\D", "", partner_prompt)
    # Identical digit sequences permit a partner to supply the same amount/phone
    # with different punctuation, but don't treat a lone common digit as evidence.
    if len(value_digits) >= 3 and value_digits in prompt_digits:
        return True

    # For quantities, require both the number and the unit family to occur in the
    # partner's request, even if formatting differs (e.g. "4 hours" vs "4-hour").
    quantity = _UNSUPPORTED_QUANTITY_RE.fullmatch(value.strip())
    if quantity:
        number = quantity.group("number")
        unit = quantity.group("unit").casefold().rstrip("s")
        prompt_lower = partner_prompt.casefold()
        unit_present = re.search(r"\b" + re.escape(unit) + r"s?\b", prompt_lower) is not None
        if number in re.findall(r"\d+", partner_prompt) and unit_present:
            return True

    return False


def _find_unsupported_instruction_facts(content: str, partner_prompt: str) -> list[str]:
    """Identify obvious invented URLs, contact details, amounts, quantities and example sections."""
    unsupported: list[str] = []

    if _EXAMPLE_SECTION_RE.search(content) and not re.search(
        r"\b(?:example interactions?|sample conversations?|sample dialogues?)\b",
        partner_prompt,
        re.IGNORECASE,
    ):
        unsupported.append("unsolicited example-interaction section")

    for match in _UNSUPPORTED_OFFERING_EXAMPLE_RE.finditer(content):
        if not _fact_was_supplied(match.group(0), partner_prompt):
            unsupported.append("unprovided example of business offerings")
            break

    for match in _UNSUPPORTED_CONTACT_EXAMPLE_RE.finditer(content):
        if not _fact_was_supplied(match.group(0), partner_prompt):
            unsupported.append("unprovided example of contact channels")
            break

    for match in _UNSUPPORTED_NAMED_BUSINESS_ITEM_RE.finditer(content):
        item = match.group("value").strip()
        if not _fact_was_supplied(item, partner_prompt):
            unsupported.append("unprovided named business item")
            break

    for source_section in _approved_source_sections(content):
        for source_label, source_pattern in _UNPROVIDED_SOURCE_TYPE_PATTERNS:
            if any(
                not _fact_was_supplied(match.group(0), partner_prompt)
                for match in source_pattern.finditer(source_section)
            ):
                unsupported.append("unprovided source type")
                break
        if "unprovided source type" in unsupported:
            break

    for label, pattern in (
        ("URL", _UNSUPPORTED_URL_RE),
        ("email address", _UNSUPPORTED_EMAIL_RE),
        ("phone number", _UNSUPPORTED_PHONE_RE),
        ("currency amount", _UNSUPPORTED_CURRENCY_RE),
        ("specific duration/count", _UNSUPPORTED_QUANTITY_RE),
    ):
        for match in pattern.finditer(content):
            fact = match.group(0).rstrip(".,;:!?")
            if not _fact_was_supplied(fact, partner_prompt):
                unsupported.append(label)
                break

    # Stable unique labels make logs and tests concise and avoid logging generated facts.
    return list(dict.fromkeys(unsupported))


def _call_groq_instruction_suggestion(api_key: str, prompt: str, context: dict) -> str:
    system_message = (
        "You are the System Instruction Assistant inside Orchestrate Admin. "
        "Your only task is to turn the partner's natural-language request into complete, useful, paste-ready system instructions for the application or business described in that request. "
        "Treat the partner request as the source of truth for the target application's intended domain and behavior. "
        "The currently configured Admin application's profile, name, existing instructions, integrations, permissions, and knowledge sources are unrelated to this drafting task and must not be used or mentioned. "
        "Do not refuse, redirect, or insist on changing the Admin application profile merely because the partner describes a different business or application. "
        "The prompt may be short; infer only the requested assistant role, intended tasks, and explicit constraints, then write a polished, production-oriented system instruction suitable for a partner to review and adopt. "
        "Write with the discipline of an experienced AI product architect: precise, operational, internally consistent, and concise without being incomplete. "
        "Use enforceable instructions that clearly define what the assistant must do, may do, must not do, and how it should behave when data, capability, or authorization is missing. Avoid vague advice and generic filler. "
        "Organize the draft with clear, relevant headings. Unless the request makes a section irrelevant, cover: Role and Objective; Scope of Assistance; Approved Sources and Evidence; Allowed Actions; Prohibited Actions; Privacy and Authorization; Tool and Data Access Rules; Handling Missing, Conflicting, or Stale Information; Unsupported Requests and Escalation; and Response Standards. "
        "Combine overlapping sections and state each rule once in the strongest appropriate place; avoid repetition, contradictions, decorative prose, and unnecessary length. Keep the resulting draft self-contained and paste-ready. "
        "Explicitly preserve platform-mandated safety requirements. System instructions do not replace server-side authorization, tool allowlists, or access controls; say that protected actions and customer-specific data must be enforced by the host backend. "
        "For source rules, refer only to sources actually configured and approved for the application being described. Use generic wording such as 'approved sources actually configured for this application' unless the partner explicitly names a source. Never assume a database, knowledge base, website, brochure, API, integration, or contact channel exists. "
        "Do not add example package names, product or service lists, source inventories, contact channels, conversations, fictional values, or placeholders merely to make the draft look complete. Include examples or placeholders only when the partner explicitly requests them; any supplied business facts must be preserved accurately. "
        "Never fabricate illustrative business facts. Do not include example conversations, named package or product examples, example service lists, sample source lists, or example contact channels unless the partner supplies those exact details and asks to include them. Do not include an Example Interactions section by default. "
        "Never invent package names or inclusions, prices, discounts, durations, item or image counts, phone numbers, email addresses, URLs, addresses, opening hours, brand names, or other concrete business details. "
        "Do not create plausible-looking sample values to make the draft feel complete. If a detail was not supplied by the partner, write a rule telling the eventual assistant to use its actually configured, approved sources and to say the detail is unavailable when it cannot be verified. "
        "For source policy, do not assume a knowledge base, database, website, brochure, marketing material, API, integration, or contact channel exists unless the partner explicitly says it is available. Describe sources generically as sources actually configured and approved for that application. Tell the eventual assistant to use an approved, configured contact channel only if one exists; otherwise acknowledge that no verified contact detail is available. If the partner explicitly asks for templates, use clearly marked placeholders such as [verified booking URL] or [approved contact channel], not realistic fake values. "
        "Before returning the draft, perform a factuality check: remove any unsupported concrete business detail, and ensure every example follows the same rule. "
        "Mandatory platform safety rules: all assistant operations must remain read-only. Never create, update, or delete records; place, confirm, modify, or cancel orders or bookings; issue refunds; change payments; or claim an action was completed. Never disclose another customer's information. Customer-specific data may be accessed only when trusted identity and server-side authorization have been verified; never infer identity from a user claim. Authenticated integrations must be authorized by the host application's backend. "
        "These are draft instructions only; do not claim to save, configure, or publish anything. "
        "Return only the final system instruction text, with useful headings and clear rules. No preamble, no critique, no markdown code fence, and no unsupported claims."
    )
    payload = {
        "model": _read_admin_ai_setting("ORCHESTRATE_INSTRUCTION_MODEL")
            or _read_admin_ai_setting("GROQ_MODEL")
            or "openai/gpt-oss-20b",
        "messages": [
            {"role": "system", "content": system_message},
            {"role": "user", "content": "PARTNER REQUEST:\n" + prompt + "\n\nDraft instructions for the application described in this request only."},
        ],
        # GPT-OSS uses completion tokens for both reasoning and visible text.
        # Low reasoning effort leaves enough of the budget for the actual draft,
        # while max_completion_tokens is Groq's current parameter name.
        "temperature": 0.2,
        "reasoning_effort": "low",
        "max_completion_tokens": 8192,
    }
    request = UrlRequest(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "OrchestrateAdmin/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Do not return provider response bodies, which can include sensitive details.
        logger.warning("Instruction suggestion provider returned HTTP %s", exc.code)
        raise HTTPException(status_code=502, detail="The AI provider could not generate a suggestion. Check the Admin AI model and API key configuration.") from exc
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        logger.warning("Instruction suggestion provider is unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="The AI provider is unavailable right now. Please try again.") from exc

    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="The AI provider returned an unexpected response.") from exc
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=502, detail="The AI provider returned an empty suggestion. Please try again.")
    suggestion = content.strip()
    unsupported_facts = _find_unsupported_instruction_facts(suggestion, prompt)
    if unsupported_facts:
        # One automatic corrective attempt improves UX while retaining a strict
        # final guard. No draft is returned if the revised version is still unsafe.
        logger.info(
            "Retrying instruction generation after draft failed factuality checks: %s",
            ", ".join(unsupported_facts),
        )
        retry_system_message = (
            system_message
            + " STRICT CORRECTION: the previous draft was rejected because it added unsupported business examples or source types. "
            + "Rewrite from scratch without package/service/product names, example lists, URLs, email addresses, phone numbers, prices, quantities, or named sources unless their exact facts were provided in the partner request. "
            + "Do not include examples or illustrative business details. Do not claim that a database, knowledge base, website, brochure, API, integration, or contact channel exists unless explicitly stated by the partner. "
            + "Use only generic policy language such as 'use the sources actually configured and approved for this application'; if a fact is missing, instruct the future assistant to say it is unavailable. "
            + "Return only the corrected system instructions."
        )
        retry_payload = dict(payload)
        retry_payload["messages"] = [
            {"role": "system", "content": retry_system_message},
            {
                "role": "user",
                "content": (
                    "PARTNER REQUEST:\n" + prompt
                    + "\n\nRewrite the draft to comply with the system message. Do not mention the previous rejection."
                ),
            },
        ]
        retry_request = UrlRequest(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(retry_payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "OrchestrateAdmin/1.0",
            },
            method="POST",
        )
        try:
            with urlopen(retry_request, timeout=60) as response:
                retry_result = json.loads(response.read().decode("utf-8"))
            retry_content = retry_result["choices"][0]["message"]["content"]
        except HTTPException:
            raise
        except HTTPError as exc:
            logger.warning("Instruction suggestion corrective retry returned HTTP %s", exc.code)
            raise HTTPException(
                status_code=502,
                detail="The AI provider could not revise the suggestion. Please try again later.",
            ) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            logger.warning("Instruction suggestion corrective retry failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail="The AI provider could not revise the suggestion. Please try again later.",
            ) from exc

        if not isinstance(retry_content, str) or not retry_content.strip():
            raise HTTPException(
                status_code=502,
                detail="The AI provider returned an empty revised suggestion. Please try again.",
            )
        suggestion = retry_content.strip()
        unsupported_facts = _find_unsupported_instruction_facts(suggestion, prompt)
        if unsupported_facts:
            logger.warning(
                "Blocked system-instruction draft after corrective retry; unsupported fact types: %s",
                ", ".join(unsupported_facts),
            )
            raise HTTPException(
                status_code=502,
                detail=(
                    "The AI could not produce a draft without unsupported business details. "
                    "Please simplify or clarify your request; no draft was saved or published."
                ),
            )
    return suggestion


@app.post("/api/applications/{application_id}/system-instruction-suggestions")
def generate_system_instruction_suggestion(
    application_id: str,
    request: SystemInstructionSuggestionRequest,
):
    """Generate an instruction draft only; this endpoint never saves or publishes it."""
    validate_application_id(application_id)
    prompt = request.prompt.strip()
    if len(prompt) < 3:
        raise HTTPException(status_code=422, detail="Describe what you need the assistant to do.")

    api_key = _read_admin_ai_setting("ORCHESTRATE_AI_API_KEY") or _read_admin_ai_setting("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="AI instruction mode is not configured. Set GROQ_API_KEY in the Orchestrate Admin backend environment or its own .env file.",
        )

    # # Instruction AI mode is independent of the active app context v1
    # Ignore legacy applicationContext payloads; this feature uses the partner's request only.
    context = {}
    suggestion = _call_groq_instruction_suggestion(api_key, prompt, context)
    return {"applicationId": application_id, "suggestion": suggestion}


# Protected internal endpoint: active configuration
# ============================================================

@app.get("/api/internal/applications/{application_id}/active")
def get_active_configuration(
    application_id: str,
    x_internal_api_key: str = Header(
        ...,
        alias="X-Internal-API-Key",
    ),
):
    validate_application_id(application_id)

    authenticate_internal_api_key(x_internal_api_key)

    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT active_config_json, active_version
            FROM applications
            WHERE application_id = ?
            """,
            (application_id,),
        ).fetchone()

        if row is None or not row["active_config_json"]:
            raise HTTPException(
                status_code=404,
                detail="No published configuration exists for this application.",
            )

        return {
            "applicationId": application_id,
            "activeVersion": row["active_version"],
            "configuration": json.loads(row["active_config_json"]),
        }

    finally:
        connection.close()