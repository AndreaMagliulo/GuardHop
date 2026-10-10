"""Small schemas for the current routing simulator.

The component contracts in PR #6 extend these for real guard execution.
"""

from typing import Literal

from pydantic import BaseModel, Field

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
