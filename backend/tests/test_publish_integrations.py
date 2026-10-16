import json

import pytest
from fastapi.testclient import TestClient

from app import database, main


client = TestClient(main.app)
APPLICATION_ID = "integration-validation-test-app"


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    """Use a temporary SQLite database; never touch the developer's demo DB."""
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "orchestrate-test.db")
    database.init_db()
    yield


def make_public_integration():
    return {
        "id": "test-public-catalog",
        "capability": "public_catalog",
        "url": "https://api.example.test/catalog",
        "method": "GET",
        "accessType": "public",
    }


def make_configuration(integrations):
    return {
        "applicationName": "Integration Test Application",
        "description": "Isolated integration publication tests",
        "purpose": "Test public read-only integrations",
        "domains": "",
        "systemInstructions": "Use approved information and never perform business-changing actions.",
        "allowKnowledge": False,
        "allowReadOnlyApis": True,
        "knowledge": {"sources": []},
        "integrations": integrations,
    }


def save_draft(integrations):
    response = client.put(
        f"/api/applications/{APPLICATION_ID}/draft",
        json=make_configuration(integrations),
    )
    assert response.status_code == 200, response.text


def mock_knowledge_staging(monkeypatch, calls):
    def fake_stage(configuration):
        calls.append(configuration)
        return {
            "knowledge_set_id": f"test-knowledge-set-{len(calls)}",
            "status": "staged",
            "empty": True,
            "source_count": 0,
            "document_count": 0,
        }

    monkeypatch.setattr(main, "stage_knowledge_set", fake_stage)
    monkeypatch.setattr(
        main,
        "cleanup_obsolete_knowledge",
        lambda *args, **kwargs: {"status": "cleaned"},
    )


def read_application_row():
    connection = database.get_connection()
    try:
        return connection.execute(
            "SELECT active_config_json, active_version FROM applications WHERE application_id = ?",
            (APPLICATION_ID,),
        ).fetchone()
    finally:
        connection.close()


def test_public_get_integration_can_be_published(
    isolated_database, monkeypatch
):
    stage_calls = []
    mock_knowledge_staging(monkeypatch, stage_calls)
    save_draft([make_public_integration()])

    response = client.post(f"/api/applications/{APPLICATION_ID}/publish")

    assert response.status_code == 200, response.text
    assert response.json()["activeVersion"] == 1
    assert len(stage_calls) == 1

    row = read_application_row()
    assert row["active_version"] == 1
    published = json.loads(row["active_config_json"])
    assert published["integrations"] == [make_public_integration()]


def test_authenticated_integration_is_rejected_before_staging_and_preserves_active_config(
    isolated_database, monkeypatch
):
    stage_calls = []
    mock_knowledge_staging(monkeypatch, stage_calls)

    # First publish a supported configuration to establish a known active version.
    save_draft([make_public_integration()])
    first_publish = client.post(f"/api/applications/{APPLICATION_ID}/publish")
    assert first_publish.status_code == 200, first_publish.text
    active_before = read_application_row()
    active_json_before = active_before["active_config_json"]
    active_version_before = active_before["active_version"]
    assert len(stage_calls) == 1

    authenticated_integration = {
        "id": "test-authenticated-profile",
        "capability": "customer_profile",
        "url": "https://api.example.test/me",
        "method": "GET",
        "accessType": "authenticated",
    }
    save_draft([authenticated_integration])

    response = client.post(f"/api/applications/{APPLICATION_ID}/publish")

    assert response.status_code == 422
    assert "Authenticated API integrations are not supported yet" in response.json()["detail"]
    # Rejection happens before knowledge staging; no new active version is written.
    assert len(stage_calls) == 1
    active_after = read_application_row()
    assert active_after["active_version"] == active_version_before
    assert active_after["active_config_json"] == active_json_before


def test_non_get_integration_is_rejected_before_staging(
    isolated_database, monkeypatch
):
    stage_calls = []
    mock_knowledge_staging(monkeypatch, stage_calls)
    invalid_integration = {
        **make_public_integration(),
        "method": "POST",
    }
    save_draft([invalid_integration])

    response = client.post(f"/api/applications/{APPLICATION_ID}/publish")

    assert response.status_code == 422
    assert "Only GET API integrations are supported" in response.json()["detail"]
    assert stage_calls == []
    assert read_application_row()["active_version"] == 0
