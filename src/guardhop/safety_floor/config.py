"""Read and validate versioned Safety Floor policies.

Policies live in a packaged YAML file and are not controlled by request text.
Config errors raise rather than silently removing mandatory checks.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from guardhop.core.models import GuardName


class PolicyConfigurationError(RuntimeError):
    """A missing, malformed or unsupported Safety Floor configuration."""


class ExternalDocumentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    required_guards: list[GuardName] = Field(min_length=1)

    @field_validator("required_guards")
    @classmethod
    def no_duplicates(cls, guards: list[GuardName]) -> list[GuardName]:
        if len(guards) != len(set(guards)):
            raise ValueError("mandatory guard identifiers must be unique")
        return guards


class SafetyFloorPolicies(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    external_document: ExternalDocumentPolicy


def parse_policies(contents: str) -> SafetyFloorPolicies:
    """Parse a YAML document safely and reject invalid policy configurations."""
    if not contents.strip():
        raise PolicyConfigurationError("Safety Floor policy file is empty")

    try:
        data = yaml.safe_load(contents)
    except yaml.YAMLError as exc:
        raise PolicyConfigurationError("Invalid Safety Floor YAML syntax") from exc

    try:
        return SafetyFloorPolicies.model_validate(data)
    except ValidationError as exc:
        raise PolicyConfigurationError("Invalid or unsupported Safety Floor policy") from exc


def load_policies() -> SafetyFloorPolicies:
    """Load the one canonical, bundled policy file."""
    try:
        policy_path = files("guardhop.safety_floor").joinpath("security_policies.yaml")
        contents = policy_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyConfigurationError("Safety Floor policy file is unavailable") from exc
    return parse_policies(contents)
