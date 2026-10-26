from fastapi.testclient import TestClient

from app import main


def test_system_instruction_suggestion_returns_draft_without_publishing(monkeypatch):
    captured = {}

    def fake_provider(api_key, prompt, context):
        captured["api_key"] = api_key
        captured["prompt"] = prompt
        captured["context"] = context
        return "# Assistant role\nUse approved information only."

    monkeypatch.setattr(main, "_read_admin_ai_setting", lambda name: "test-key" if name in ("ORCHESTRATE_AI_API_KEY", "GROQ_API_KEY") else "")
    monkeypatch.setattr(main, "_call_groq_instruction_suggestion", fake_provider)

    payload = {
        "prompt": "Write system instructions for my photography studio application.",
        "applicationContext": {
            "applicationName": "FreshBasket Grocery Demo",
            "purpose": "Help shoppers discover products",
            "allowKnowledge": True,
            "allowReadOnlyApis": True,
            "integrations": [
                {"capability": "catalog_search", "method": "GET", "accessType": "public", "url": "https://example.test/?token=must-not-be-sent"},
                {"capability": "unsafe_write", "method": "POST", "accessType": "public"},
            ],
            "knowledgeSources": [{"name": "Product guide"}],
        },
    }
    client = TestClient(main.app)
    response = client.post("/api/applications/demo-partner-app/system-instruction-suggestions", json=payload)

    assert response.status_code == 200, response.text
    assert response.json()["suggestion"].startswith("# Assistant role")
    assert captured["prompt"] == "Write system instructions for my photography studio application."
    assert captured["context"] == {}


def test_system_instruction_suggestion_requires_ai_key(monkeypatch):
    monkeypatch.setattr(main, "_read_admin_ai_setting", lambda name: "")
    client = TestClient(main.app)
    response = client.post(
        "/api/applications/demo-partner-app/system-instruction-suggestions",
        json={"prompt": "Create system instructions for a support application.", "applicationContext": {}},
    )
    assert response.status_code == 503
    assert "GROQ_API_KEY" in response.json()["detail"]


def test_system_instruction_suggestion_does_not_write_draft_or_publish(monkeypatch):
    monkeypatch.setattr(main, "_read_admin_ai_setting", lambda name: "test-key" if name in ("ORCHESTRATE_AI_API_KEY", "GROQ_API_KEY") else "")
    monkeypatch.setattr(main, "_call_groq_instruction_suggestion", lambda api_key, prompt, context: "Safe draft")

    def forbidden_database_access():
        raise AssertionError("Suggestion generation must not access configuration storage")

    monkeypatch.setattr(main, "get_connection", forbidden_database_access)
    client = TestClient(main.app)
    response = client.post(
        "/api/applications/demo-partner-app/system-instruction-suggestions",
        json={"prompt": "Suggest instructions for a product catalogue assistant.", "applicationContext": {}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["suggestion"] == "Safe draft"
