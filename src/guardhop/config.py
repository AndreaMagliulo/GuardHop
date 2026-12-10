"""Legacy backend setting helper. The managed gateway uses GUARDHOP_PROVIDER.

Keep credentials out of source code.
"""

import os
from typing import Literal

LLMBackend = Literal["mock", "ollama", "gemini"]


def configured_llm_backend() -> LLMBackend:
    raw = os.getenv("GUARDHOP_LLM_BACKEND", "mock").strip().lower()
    if raw not in ("mock", "ollama", "gemini"):
        raise ValueError("GUARDHOP_LLM_BACKEND must be mock, ollama, or gemini")
    return raw  # type: ignore[return-value]
