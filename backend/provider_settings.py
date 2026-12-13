"""Resolve one provider for every generation call in the API and worker."""
import os
import re
from dataclasses import dataclass, field
from typing import Literal

Provider = Literal["openrouter", "groq", "xai"]
DEFAULT_OPENROUTER_MODEL = "meta/muse-ember-1.1:free"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
PROVIDERS = {
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
    "groq": ("Groq", "GROQ_API_KEY", "GROQ_MODEL", DEFAULT_GROQ_MODEL),
    "xai": ("xAI", "XAI_API_KEY", "GROK_MODEL", ""),
}


@dataclass(frozen=True)
class FormatterSettings:
    provider: Provider
    model: str
    secret: str = field(repr=False)
    invalid_provider: bool = False

    @property
    def name(self):
        return PROVIDERS[self.provider][0]


def formatter_settings():
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    legacy = os.getenv("XAI_API_KEY", "").strip()
    if not provider:
        # Preserve existing installations until an explicit provider is selected.
        if os.getenv("OPENROUTER_API_KEY", "").strip() or os.getenv("OPENROUTER_MODEL", "").strip():
            provider = "openrouter"
        elif os.getenv("GROQ_API_KEY", "").strip() or legacy.startswith("gsk_"):
            provider = "groq"
        else:
            provider = "xai" if legacy else "openrouter"
    if provider not in PROVIDERS:
        return FormatterSettings("openrouter", "", "", invalid_provider=True)
    _, key_var, model_var, default = PROVIDERS[provider]
    secret = os.getenv(key_var, "").strip()
    if provider == "groq" and not secret and legacy.startswith("gsk_"):
        secret = legacy
    return FormatterSettings(provider, os.getenv(model_var, "").strip() or default, secret)


def configuration_issue(config):
    if config.invalid_provider:
        return "invalid_provider"
    if not config.secret:
        return "missing_key"
    prefixes = {"groq": "gsk_", "xai": "xai-", "openrouter": "sk-or-"}
    if any(config.secret.startswith(prefix) and provider != config.provider
           for provider, prefix in prefixes.items()):
        return "wrong_provider"
    if not config.model:
        return "missing_model"
    if config.provider == "openrouter" and not re.fullmatch(
            r"[\w.-]+/[\w.-]+:free", config.model, flags=re.ASCII):
        return "free_model"
    return None


def provider_message(config, issue):
    name, key_var, model_var, _ = PROVIDERS[config.provider]
    messages = {
        "invalid_provider": "Set LLM_PROVIDER to openrouter, groq or xai.",
        "missing_key": f"Set {key_var} on the server to connect to {name}.",
        "wrong_provider": f"Use a {name} credential in {key_var}.",
        "missing_model": f"Set {model_var} to an available model.",
        "free_model": "Set OPENROUTER_MODEL to a free model ID ending in :free.",
        "schema_model": f"Choose a {name} model with JSON Schema support in {model_var}.",
        "credentials": f"{name} rejected the credential. Check {key_var} and account permissions.",
        "model": f"The model is unavailable. Check {model_var}, access and provider routing.",
        "billing": f"{name} blocked the request because of an account limit.",
        "rate_limit": f"{name} reached a rate or daily limit. Try again later.",
        "network": f"The server could not reach {name}. Try again shortly.",
        "provider": f"{name} is temporarily unavailable. Try again shortly.",
        "request": f"{name} rejected the request. Check the model and its JSON Schema support.",
        "response": f"{name} returned an incomplete or invalid response. Try again.",
        "truncated": f"{name} reached its output limit before finishing. Try a shorter selection.",
        "refused": f"{name} declined this request. Try a different selection.",
    }
    return messages.get(issue)
