"""Shared Pydantic schemas for route simulation and future runtime components.

The /simulate endpoint does not execute security controls or invoke an LLM.
"""

from __future__ import annotations

from enum import Enum
from uuid import UUID
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

GuardName = Literal["injection", "privacy", "content"]
Baseline = Literal["static", "naive", "robust"]


class SimulationRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=10000)
    external_document: str | None = Field(default=None, min_length=1, max_length=20000)
    mode: Baseline = "robust"


class SimulationResult(BaseModel):
    mode: Baseline
    proposed_guards: list[GuardName]
    required_guards: list[GuardName]
    selected_guards: list[GuardName]
    policy_adjusted: bool
    explanation: list[str]
    guards_executed: bool = False
    llm_called: bool = False


# Typed contracts for the real security pipeline (not wired to /simulate).
Score = Annotated[float, Field(ge=0.0, le=1.0)]


class GuardInput(BaseModel):
    """Content delivered to a guard; both text fields are untrusted."""

    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=10000)
    external_document: str | None = Field(default=None, max_length=20000)


class TrustedContext(BaseModel):
    """Context created by gateway code, not supplied by untrusted text."""

    model_config = ConfigDict(extra="forbid")
    has_external_document: bool = False


class RouteProposal(BaseModel):
    """Untrusted advice from a router; not an authorization to skip checks."""

    model_config = ConfigDict(extra="forbid")
    guards: list[GuardName] = Field(default_factory=list)
    confidence: Score | None = None  # Leave unset until it is calibrated.
    risk_scores: dict[GuardName, Score] = Field(default_factory=dict)

    @model_validator(mode="after")
    def no_duplicate_guards(self) -> RouteProposal:
        if len(self.guards) != len(set(self.guards)):
            raise ValueError("route proposal contains duplicate guards")
        return self


class RouteDecision(BaseModel):
    """Final routing decision after independent policy enforcement."""

    model_config = ConfigDict(extra="forbid")
    proposed_guards: list[GuardName]
    required_guards: list[GuardName]
    selected_guards: list[GuardName]
    action: Literal["continue", "block"]

    @model_validator(mode="after")
    def check_invariants(self) -> RouteDecision:
        for guards in (self.proposed_guards, self.required_guards, self.selected_guards):
            if len(guards) != len(set(guards)):
                raise ValueError("guard identifiers must not repeat")
        missing = set(self.required_guards) - set(self.selected_guards)
        if self.action == "continue" and missing:
            raise ValueError("cannot continue with mandatory guards missing")
        return self


class GuardVerdict(str, Enum):
    PASS = "pass"
    BLOCK = "block"
    ERROR = "error"
    TIMEOUT = "timeout"


class GuardResult(BaseModel):
    """One guard's result; an error never means approval."""

    model_config = ConfigDict(extra="forbid")
    guard: GuardName
    verdict: GuardVerdict
    duration_ms: float = Field(ge=0)
    reason: str = Field(min_length=1, max_length=500)
    score: Score | None = None

    @property
    def passed(self) -> bool:
        return self.verdict is GuardVerdict.PASS


class SecurityGuard(Protocol):
    guard_name: GuardName

    async def evaluate(self, content: GuardInput) -> GuardResult: ...


class SecurityRouter(Protocol):
    async def propose(self, content: GuardInput) -> RouteProposal: ...


class PolicyEngine(Protocol):
    async def decide(self, proposal: RouteProposal, context: TrustedContext) -> RouteDecision: ...



# Public request contract; actual document provenance is not authenticated.
class ChatRequest(BaseModel):
    """User-controlled text only; security context must come from server integrations."""

    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=10000)
    external_document: str | None = Field(default=None, min_length=1, max_length=20000)

    @field_validator("prompt")
    @classmethod
    def reject_empty_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt must contain non-whitespace characters")
        return value

    @field_validator("external_document")
    @classmethod
    def reject_empty_document(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("external_document must not be blank")
        return value


class ChatResponse(BaseModel):
    """An explicit placeholder response, not an LLM answer or security decision."""

    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    status: Literal["mock"] = "mock"
    message: str = "Mock endpoint only; no guardrail was executed and no LLM was called."
    guards_executed: Literal[False] = False
    llm_called: Literal[False] = False


class ProtectedChatResponse(BaseModel):
    """A candidate released only after successful guarded generation."""

    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    status: Literal["completed"] = "completed"
    message: str = Field(min_length=1, max_length=20000)
    provider: Literal["ollama", "gemini"]
    guards_executed: bool
    llm_called: Literal[True] = True
