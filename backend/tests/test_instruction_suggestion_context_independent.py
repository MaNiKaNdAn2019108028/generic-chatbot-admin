from __future__ import annotations

import json
from fastapi.testclient import TestClient

from app import main


def test_suggestion_ignores_active_application_context(monkeypatch):
    captured = {}

    def fake_provider(api_key, prompt, context):
        captured["prompt"] = prompt
        captured["context"] = context
        return "# Photography Studio Assistant\nUse only approved studio information."

    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "test-key" if name in ("ORCHESTRATE_AI_API_KEY", "GROQ_API_KEY") else "",
    )
    monkeypatch.setattr(main, "_call_groq_instruction_suggestion", fake_provider)

    response = TestClient(main.app).post(
        "/api/applications/demo-partner-app/system-instruction-suggestions",
        json={
            "prompt": "Create system instructions for my photography studio.",
            "applicationContext": {
                "applicationName": "FreshBasket Grocery Demo",
                "purpose": "Help shoppers discover groceries",
                "integrations": [{"capability": "grocery_catalog", "method": "GET", "accessType": "public"}],
                "knowledgeSources": ["freshbasket_grocery_knowledge.txt"],
                "currentInstructions": "Grocery-only instructions",
            },
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["suggestion"].startswith("# Photography Studio Assistant")
    assert captured["prompt"] == "Create system instructions for my photography studio."
    assert captured["context"] == {}
    assert "FreshBasket" not in captured["prompt"]


def test_provider_prompt_does_not_include_active_app_context(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "# Studio instructions\nUse configured sources only."}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["user_agent"] = request.get_header("User-agent")
        return FakeResponse()

    monkeypatch.setattr(main, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b" if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL") else "",
    )

    suggestion = main._call_groq_instruction_suggestion(
        "unit-test-key",
        "Create system instructions for a photography studio.",
        {"applicationName": "FreshBasket Grocery Demo", "purpose": "Grocery catalog", "knowledgeSources": ["freshbasket_grocery_knowledge.txt"]},
    )

    serialized_payload = json.dumps(captured["payload"])
    assert suggestion.startswith("# Studio instructions")
    assert "FreshBasket" not in serialized_payload
    assert "freshbasket_grocery_knowledge.txt" not in serialized_payload
    assert "photography studio" in serialized_payload.lower()
    assert captured["user_agent"] == "OrchestrateAdmin/1.0"
