from app import main


def test_instruction_provider_sets_explicit_user_agent(monkeypatch):
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return b'{"choices":[{"message":{"content":"# Generated instructions\\nUse approved information only."}}]}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["user_agent"] = request.get_header("User-agent")
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(main, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b" if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL") else "",
    )

    result = main._call_groq_instruction_suggestion(
        api_key="unit-test-key",
        prompt="Write instructions for a read-only product assistant.",
        context={"applicationName": "Test Shop"},
    )

    assert result.startswith("# Generated instructions")
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["user_agent"] == "OrchestrateAdmin/1.0"
    assert captured["timeout"] == 60
