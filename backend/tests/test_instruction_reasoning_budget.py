import json

from app import main


def test_instruction_generation_uses_low_reasoning_and_visible_output_budget(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": "# Studio instructions\nUse configured sources only."
                            },
                            "finish_reason": "stop",
                        }
                    ]
                }
            ).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(main, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b"
        if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL")
        else "",
    )

    suggestion = main._call_groq_instruction_suggestion(
        api_key="unit-test-key",
        prompt="Create system instructions for a photography studio.",
        context={},
    )

    assert suggestion == "# Studio instructions\nUse configured sources only."
    payload = captured["payload"]
    assert payload["reasoning_effort"] == "low"
    assert payload["max_completion_tokens"] == 8192
    assert "max_tokens" not in payload
