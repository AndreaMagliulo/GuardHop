"""Proposed shared interface for Ollama and Gemini adapters.

The initial simulation does not invoke either provider.
"""

from typing import Protocol


class ProviderRefusal(RuntimeError):
    """Structured provider-side rejection; never a GuardHop guard verdict."""


class ProviderInputTooLarge(RuntimeError):
    """Local input rejection before sending a request to a provider."""


class LLMClient(Protocol):
    async def generate(self, prompt: str, external_document: str | None = None) -> str: ...
