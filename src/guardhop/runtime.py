"""Explicit, process-owned runtime for the local academic prototype.

No model is loaded on import. Only server configuration selects the provider.
A startup check is not a continuous attestation of the Ollama tag.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

import httpx

from guardhop.core.models import SecurityRouter
from guardhop.guards.executor import GuardExecutor
from guardhop.guards.isolated_wolf import IsolatedWolfScorer
from guardhop.guards.prototype import build_phase4b_executor
from guardhop.guards.wolf import DEFAULT_WOLF_SHA
from guardhop.llm.client import LLMClient
from guardhop.llm.gemini import GeminiClient
from guardhop.llm.ollama import OLLAMA_MODEL, OllamaClient
from guardhop.output_check.checker import OutputChecker, PatternOutputChecker
from guardhop.router.security_router import HeuristicSecurityRouter

OLLAMA_MODEL_DIGEST = "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
_MAX_TAGS_BYTES = 256 * 1024


@dataclass(frozen=True)
class SecurityRuntime:
    """Input-only assembly, retained for preflight dependency overrides."""
    router: SecurityRouter
    executor: GuardExecutor


@dataclass(frozen=True)
class ManagedSecurityRuntime(SecurityRuntime):
    """Complete application-owned assembly for the future protected chat."""
    provider: Literal["ollama", "gemini"]
    llm: LLMClient
    output_checker: OutputChecker
    scorer: IsolatedWolfScorer

    @property
    def is_ready(self) -> bool:
        return self.scorer.is_open


def verify_ollama_model(*, transport: httpx.BaseTransport | None = None) -> None:
    """Check the installed manifest digest without inference or model downloads."""
    try:
        with httpx.Client(
            timeout=5.0, transport=transport, trust_env=False,
            follow_redirects=False,
        ) as client:
            with client.stream("GET", OLLAMA_TAGS_URL) as response:
                if response.status_code != 200:
                    raise ValueError("unexpected tags status")
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > _MAX_TAGS_BYTES:
                        raise ValueError("tags response too large")
                    body.extend(chunk)
        data = json.loads(body)
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise ValueError("invalid tags metadata")
        models = data["models"]
        if not all(isinstance(model, dict) for model in models):
            raise ValueError("invalid model metadata")
        matches = [
            model for model in models
            if model.get("name") == OLLAMA_MODEL or model.get("model") == OLLAMA_MODEL
        ]
        if len(matches) != 1:
            raise ValueError("configured model missing or ambiguous")
        match = matches[0]
        if any(match.get(field, OLLAMA_MODEL) != OLLAMA_MODEL for field in ("name", "model")):
            raise ValueError("inconsistent model tag")
        digest = match.get("digest")
        if not isinstance(digest, str) or digest.removeprefix("sha256:") != OLLAMA_MODEL_DIGEST:
            raise ValueError("configured model digest differs")
    except (httpx.HTTPError, ValueError, RecursionError):
        raise RuntimeError("ollama_model_verification_failed") from None


@contextmanager
def open_managed_runtime(
    provider: str, *, gemini_api_key: str | None = None,
) -> Iterator[ManagedSecurityRuntime]:
    """Create exactly one provider and one pinned Wolf worker per lifespan."""
    llm: LLMClient
    if provider == "ollama":
        verify_ollama_model()
        llm = OllamaClient()
    elif provider == "gemini":
        if not gemini_api_key:
            raise RuntimeError("gemini_api_key_not_configured")
        try:
            llm = GeminiClient(api_key=gemini_api_key)
        except ValueError:
            raise RuntimeError("gemini_api_key_invalid") from None
    else:
        raise RuntimeError("invalid_guardhop_provider")

    scorer = None
    try:
        try:
            scorer = IsolatedWolfScorer(
                revision=DEFAULT_WOLF_SHA, variant="fp32", threads=2,
                startup_seconds=180.0, inference_seconds=20.0, busy_seconds=1.0,
            )
            runtime = ManagedSecurityRuntime(
                router=HeuristicSecurityRouter(),
                executor=build_phase4b_executor(scorer, timeout_seconds=30.0),
                provider=provider,
                llm=llm,
                output_checker=PatternOutputChecker(),
                scorer=scorer,
            )
            if not runtime.is_ready:
                raise RuntimeError("worker unavailable")
        except Exception:
            raise RuntimeError("security_runtime_startup_failed") from None
        yield runtime
    finally:
        if scorer is not None:
            scorer.close()
