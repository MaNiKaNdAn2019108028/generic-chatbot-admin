from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main


def test_flags_invented_prices_phones_urls_and_package_quantities():
    prompt = "Create system instructions for my photography studio."
    output = """# Photography Studio Assistant
## Example Interactions
The wedding package includes a 4-hour session and 200 edited digital images.
The newborn session costs $250. Call (555) 123-4567 or visit www.photostudio.com/book.
"""

    flagged = main._find_unsupported_instruction_facts(output, prompt)

    assert "unsolicited example-interaction section" in flagged
    assert "currency amount" in flagged
    assert "phone number" in flagged
    assert "URL" in flagged
    assert "specific duration/count" in flagged


def test_allows_general_instructions_without_unprovided_business_literals():
    prompt = "Create system instructions for my photography studio."
    output = """# Photography Studio Assistant
## Purpose
Answer questions about studio services using only approved, configured sources.
Do not guess prices, package inclusions, session lengths, contact details or availability.
When information is missing, say it cannot be verified and direct the visitor to an approved contact channel.
Never claim to create bookings or process payments.
"""

    assert main._find_unsupported_instruction_facts(output, prompt) == []


def test_allows_literals_explicitly_supplied_by_partner():
    prompt = "Create instructions for the studio. The listed package is $250 for a 2-hour session. Contact is hello@lenscraft.example and https://lenscraft.example/book."
    output = """# Studio Assistant
The package costs $250 and includes a 2-hour session. For contact, use hello@lenscraft.example or https://lenscraft.example/book.
"""

    assert main._find_unsupported_instruction_facts(output, prompt) == []



def test_provider_prompt_enforces_professional_system_instruction_quality(monkeypatch):
    import json

    response_text = (
        "# Photography Studio Assistant\n\n"
        "## Role and Objective\nHelp visitors with questions using only approved information.\n\n"
        "## Scope and Operating Rules\nDo not invent details or claim to book sessions or process payments.\n\n"
        "## Approved Sources and Evidence\nUse only sources actually configured and approved for this application.\n\n"
        "## Privacy and Authorization\nThe host backend must enforce server-side authorization for protected data.\n\n"
        "## Handling Missing Information\nClearly state when a detail cannot be verified.\n\n"
        "## Response Standards\nBe accurate, clear, concise, and professional."
    )
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": response_text}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr(main, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b" if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL") else "",
    )

    suggestion = main._call_groq_instruction_suggestion(
        api_key="unit-test-key",
        prompt="Create system instructions for my photography studio.",
        context={},
    )
    system_prompt = captured["payload"]["messages"][0]["content"]

    assert "production-oriented system instruction" in system_prompt
    assert "Role and Objective" in system_prompt
    assert "Approved Sources and Evidence" in system_prompt
    assert "Privacy and Authorization" in system_prompt
    assert "server-side authorization" in system_prompt
    assert "avoid repetition, contradictions" in system_prompt
    assert "Never assume a database, knowledge base, website" in system_prompt
    assert "Combine overlapping sections" in system_prompt
    assert suggestion.startswith("# Photography Studio Assistant")


def test_provider_rejects_generated_fictional_business_facts(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            import json
            return json.dumps({"choices": [{"message": {"content": "The package is $250. Call (555) 123-4567 or visit www.photostudio.com/book."}}]}).encode("utf-8")

    monkeypatch.setattr(main, "urlopen", lambda request, timeout: FakeResponse())
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b" if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL") else "",
    )

    try:
        main._call_groq_instruction_suggestion(
            api_key="unit-test-key",
            prompt="Create system instructions for my photography studio.",
            context={},
        )
    except HTTPException as exc:
        assert exc.status_code == 502
        assert "unsupported business details" in exc.detail
        assert "no draft was saved or published" in exc.detail
    else:
        raise AssertionError("The provider returned unsupported concrete business details without being blocked")



def test_retries_unsupported_instruction_draft_once(monkeypatch):
    import json

    prompt = "Create system instructions for my photography studio."
    responses = [
        "The Wedding Package includes a 4-hour session and costs $250.",
        (
            "# Photography Studio Assistant\n\n"
            "## Purpose\nHelp visitors understand studio services using only verified information.\n\n"
            "## Approved sources\nUse only sources actually configured and approved for this application.\n\n"
            "## Accuracy and limitations\nDo not invent package names, service details, prices, durations, or contact information. "
            "If information is unavailable in configured sources, clearly say it cannot be verified. "
            "Never claim to book a session or process a payment. Keep all operations read-only."
        ),
    ]
    captured = []

    class FakeResponse:
        def __init__(self, content):
            self.content = content

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": self.content}}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse(responses.pop(0))

    monkeypatch.setattr(main, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "openai/gpt-oss-20b" if name in ("ORCHESTRATE_INSTRUCTION_MODEL", "GROQ_MODEL") else "",
    )

    suggestion = main._call_groq_instruction_suggestion(
        api_key="unit-test-key",
        prompt=prompt,
        context={},
    )

    assert len(captured) == 2
    assert "Wedding Package" not in suggestion
    assert "only sources actually configured" in suggestion
    assert "STRICT CORRECTION" in captured[1]["messages"][0]["content"]



def test_suggestion_route_remains_draft_only(monkeypatch):
    monkeypatch.setattr(
        main,
        "_read_admin_ai_setting",
        lambda name: "unit-test-key" if name in ("ORCHESTRATE_AI_API_KEY", "GROQ_API_KEY") else "",
    )
    monkeypatch.setattr(
        main,
        "_call_groq_instruction_suggestion",
        lambda api_key, prompt, context: "# Studio Instructions\nUse configured sources only.",
    )

    response = TestClient(main.app).post(
        "/api/applications/demo-partner-app/system-instruction-suggestions",
        json={"prompt": "Create system instructions for a photography studio."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["suggestion"].startswith("# Studio Instructions")



def test_flags_unprovided_business_examples_and_assumed_sources():
    prompt = "Create system instructions for my photography studio."
    output = """# Photography Studio Assistant
### Allowed Content
- Package Descriptions: summaries of packages (e.g., “Wedding Portrait Package”, “Family Session Package”).
- Service offerings include services such as photo editing, prints, albums, and digital downloads.
- Contact & Support: how to reach the studio (e.g., phone, email, website).
### Approved Sources
- Studio's internal knowledge base.
- Official studio website (publicly accessible pages).
- Verified marketing collateral (brochures and flyers).
"""

    flagged = main._find_unsupported_instruction_facts(output, prompt)

    assert "unprovided example of business offerings" in flagged
    assert "unprovided example of contact channels" in flagged
    assert "unprovided named business item" in flagged
    assert "unprovided source type" in flagged


def test_allows_generic_configured_source_policy_without_assumptions():
    prompt = "Create system instructions for my photography studio."
    output = """# Photography Studio Assistant
## Approved Sources
- Use only the sources actually configured and explicitly approved for this application.
- Do not assume any source or integration exists. If no approved source provides the answer, state that the information cannot be verified.
## Response Rules
- Do not invent package names, service details, prices, durations, or contact information.
- Use an approved contact channel only if one has been configured; otherwise say verified contact details are unavailable.
"""

    assert main._find_unsupported_instruction_facts(output, prompt) == []


def test_allows_source_types_explicitly_supplied_by_partner():
    prompt = "Create instructions using the official studio website and verified marketing materials, including brochures."
    output = """# Studio Assistant
## Approved Sources
- Official studio website.
- Verified marketing materials (brochures).
"""

    assert main._find_unsupported_instruction_facts(output, prompt) == []
