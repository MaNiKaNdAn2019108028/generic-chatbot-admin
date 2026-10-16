
import hmac
import json
import logging
import os
import re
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
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.chatbot_client import (
    MAX_UPLOAD_BYTES,
    ChatbotClientError,
    stage_knowledge_set,
    upload_knowledge_file,
)
from app.database import get_connection, init_db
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