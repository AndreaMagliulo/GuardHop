"""Proposed shared interface for Ollama and Gemini adapters.

The initial simulation does not invoke either provider.
"""

from typing import Protocol


class LLMClient(Protocol):
    async def generate(self, prompt: str, external_document: str | None = None) -> str: ...
