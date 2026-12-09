import os
from dataclasses import dataclass, field
from typing import Literal

Provider = Literal["groq", "xai"]
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


@dataclass(frozen=True)
class FormatterSettings:
    provider: Provider
    model: str
    secret: str = field(repr=False)

    @property
    def name(self):
        return "Groq" if self.provider == "groq" else "xAI"


def formatter_settings():
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    xai_key = os.getenv("XAI_API_KEY", "").strip()
    if not groq_key and xai_key.startswith("gsk_"):
        groq_key = xai_key
    if groq_key or not xai_key:
        return FormatterSettings("groq", os.getenv("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL, groq_key)
    return FormatterSettings("xai", os.getenv("GROK_MODEL", "").strip(), xai_key)
