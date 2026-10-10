"""Future runtime settings.

The routing simulator needs no credentials. Keep tokens out of source code.
Environment variables will be wired to the actual provider adapters later.
"""

import os
from typing import Literal

LLMBackend = Literal["mock", "ollama", "gemini"]


def configured_llm_backend() -> LLMBackend:
    raw = os.getenv("GUARDHOP_LLM_BACKEND", "mock").strip().lower()
    if raw not in ("mock", "ollama", "gemini"):
        raise ValueError("GUARDHOP_LLM_BACKEND must be mock, ollama, or gemini")
    return raw  # type: ignore[return-value]
