import pytest


@pytest.fixture(autouse=True)
def isolate_generation_settings(monkeypatch):
    # Tests must never use the developer's live provider credentials.
    for key in ("LLM_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "GROQ_API_KEY", "GROQ_MODEL",
                "XAI_API_KEY", "GROK_MODEL"):
        monkeypatch.delenv(key, raising=False)
