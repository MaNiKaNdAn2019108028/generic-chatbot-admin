import json

import pytest
from fastapi.testclient import TestClient

from app import database, main


client = TestClient(main.app)
APP_ID = "frontend-settings-isolated-test"


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "frontend-settings-test.db")
    database.init_db()
    yield


def test_frontend_settings_default_is_disabled_and_separate(isolated_database):
    response = client.get(f"/api/applications/{APP_ID}/frontend-settings")
    assert response.status_code == 200
    assert response.json()["draft"]["enabled"] is False
    assert response.json()["draft"]["label"] == "Ask AI"


def test_apply_frontend_settings_does_not_touch_main_application_config(isolated_database):
    settings = {
        **main.DEFAULT_FRONTEND_SETTINGS,
        "enabled": True,
        "label": "Chat with us",
        "size": 88,
        "backgroundMode": "aurora-gradient",
        "shape": "rounded-triangle",
        "displayMode": "logo-only",
        "backgroundColor": "#123456",
        "gradientEndColor": "#654321",
        "textColor": "#ffffff",
        "fontSize": 16,
        "icon": "chat",
        "logoUrl": "",
    }
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 200, response.text
    assert response.json()["settings"]["label"] == "Chat with us"

    connection = database.get_connection()
    try:
        assert connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0
        saved = connection.execute("SELECT draft_json, active_json FROM frontend_settings WHERE application_id = ?", (APP_ID,)).fetchone()
        assert json.loads(saved["active_json"])["size"] == 88
        assert json.loads(saved["active_json"])["shape"] == "rounded-triangle"
        assert json.loads(saved["active_json"])["displayMode"] == "logo-only"
        assert json.loads(saved["draft_json"])["label"] == "Chat with us"
    finally:
        connection.close()


def test_invalid_frontend_color_is_rejected(isolated_database):
    settings = {**main.DEFAULT_FRONTEND_SETTINGS, "backgroundColor": "red"}
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 422
    assert "hexadecimal color" in response.json()["detail"]


def test_invalid_font_size_is_rejected(isolated_database):
    settings = {**main.DEFAULT_FRONTEND_SETTINGS, "fontSize": 99}
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 422
    assert "between 10 and 24" in response.json()["detail"]


def test_internal_frontend_settings_requires_internal_key(isolated_database, monkeypatch):
    monkeypatch.setenv("ORCHESTRATE_INTERNAL_API_KEY", "test-internal-key")
    response = client.get(f"/api/internal/applications/{APP_ID}/frontend-settings/active")
    assert response.status_code == 422  # required header is missing
    response = client.get(
        f"/api/internal/applications/{APP_ID}/frontend-settings/active",
        headers={"X-Internal-API-Key": "wrong-key"},
    )
    assert response.status_code == 401



def test_legacy_size_presets_are_migrated_to_slider_values(isolated_database):
    legacy = {**main.DEFAULT_FRONTEND_SETTINGS, "size": "large"}
    connection = database.get_connection()
    try:
        with connection:
            connection.execute(
                "INSERT INTO frontend_settings (application_id, draft_json, active_json, updated_at) VALUES (?, ?, ?, ?)",
                (APP_ID, json.dumps(legacy), json.dumps(legacy), "2026-01-01T00:00:00+00:00"),
            )
    finally:
        connection.close()

    response = client.get(f"/api/applications/{APP_ID}/frontend-settings")
    assert response.status_code == 200
    assert response.json()["draft"]["size"] == 68
    assert response.json()["draft"]["shape"] == "oval"
    assert response.json()["draft"]["displayMode"] == "logo-text"


def test_apply_accepts_additional_shape_and_background_styles(isolated_database):
    settings = {
        **main.DEFAULT_FRONTEND_SETTINGS,
        "enabled": True,
        "size": 92,
        "shape": "rounded-hexagon",
        "displayMode": "logo-only",
        "backgroundMode": "radial-gradient",
    }
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 200, response.text
    saved = response.json()["settings"]
    assert saved["size"] == 92
    assert saved["shape"] == "rounded-hexagon"
    assert saved["backgroundMode"] == "radial-gradient"


def test_invalid_button_size_is_rejected(isolated_database):
    settings = {**main.DEFAULT_FRONTEND_SETTINGS, "size": 120}
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 422
    assert "44 and 100" in response.json()["detail"]


def test_invalid_button_shape_is_rejected(isolated_database):
    settings = {**main.DEFAULT_FRONTEND_SETTINGS, "shape": "sharp-triangle"}
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 422
    assert "supported launcher shape" in response.json()["detail"]



def test_text_only_display_mode_can_be_applied(isolated_database):
    settings = {
        **main.DEFAULT_FRONTEND_SETTINGS,
        "enabled": True,
        "label": "Chat with us",
        "displayMode": "text-only",
    }
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 200, response.text
    assert response.json()["settings"]["displayMode"] == "text-only"



def test_apply_persists_advanced_frontend_motion_settings(isolated_database):
    settings = {
        **main.DEFAULT_FRONTEND_SETTINGS,
        "enabled": True,
        "entranceAnimation": "pop",
        "attentionEffect": "pulse",
        "hoverEffect": "glow",
        "clickEffect": "press",
        "chatWindowAnimation": "scale",
        "welcomeBubbleEnabled": True,
        "welcomeMessage": "Need a hand?",
        "welcomeDelaySeconds": 5,
        "notificationDotEnabled": True,
        "position": "bottom-left",
        "horizontalOffset": 32,
        "verticalOffset": 40,
        "mobileSize": 48,
    }
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 200, response.text
    saved = response.json()["settings"]
    assert saved["entranceAnimation"] == "pop"
    assert saved["chatWindowAnimation"] == "scale"
    assert saved["welcomeMessage"] == "Need a hand?"
    assert saved["position"] == "bottom-left"
    assert saved["horizontalOffset"] == 32
    assert saved["mobileSize"] == 48


def test_invalid_frontend_animation_is_rejected(isolated_database):
    settings = {**main.DEFAULT_FRONTEND_SETTINGS, "entranceAnimation": "explode"}
    response = client.post(f"/api/applications/{APP_ID}/frontend-settings/apply", json=settings)
    assert response.status_code == 422
    assert "entrance animation" in response.json()["detail"]
