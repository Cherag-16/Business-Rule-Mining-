"""Provider-independent LLM contracts, structured output schemas, and error types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError


class SimulationForbiddenError(RuntimeError):
    """Raised if simulated responses are requested inside a research-mode run."""


class StructuredRuleItem(BaseModel):
    rule_id: str = Field(default="R1")
    natural_language_rule: str = Field(..., min_length=1)
    rule_type: Literal["Behavioral", "Constraint", "Structural"]
    condition: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    constants: list[str] = Field(default_factory=list)
    source_file: str = Field(default="")
    start_line: int = Field(default=0, ge=0)
    end_line: int = Field(default=0, ge=0)
    evidence_ids: list[str] = Field(default_factory=list)
    unsupported_assumptions: list[str] = Field(default_factory=list)
    insufficient_evidence: bool = Field(default=False)


class StructuredRuleEnvelope(BaseModel):
    rules: list[StructuredRuleItem] = Field(default_factory=list)


@dataclass
class LLMCallRequest:
    system_prompt: str
    user_prompt: str
    prompt_version: str
    temperature: float = 0.0
    timeout_seconds: int = 45
    max_retries: int = 2
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMCallResult:
    provider: str
    model_id: str
    prompt_version: str
    temperature: float
    request_timestamp: datetime
    response_timestamp: datetime
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None
    raw_request_text: str
    raw_response_text: str
    request_hash: str
    response_hash: str
    parsed_rules: list[StructuredRuleItem]
    parsed_json: dict[str, Any] | None
    call_status: str  # success | timeout | auth_error | rate_limit | malformed_output | api_error
    error_detail: str | None = None
    is_simulated: bool = False


def parse_structured_rule_response(raw_text: str) -> tuple[list[StructuredRuleItem], dict[str, Any]]:
    """
    Strictly parse and validate structured JSON output from an LLM.
    Never invents missing fields or turns invalid payloads into successful predictions.
    """
    import json

    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON output: {exc}") from exc

    try:
        if isinstance(data, dict) and "rules" in data:
            env = StructuredRuleEnvelope.model_validate(data)
            return env.rules, env.model_dump()
        if isinstance(data, list):
            env = StructuredRuleEnvelope(rules=[StructuredRuleItem.model_validate(x) for x in data])
            return env.rules, env.model_dump()
        if isinstance(data, dict):
            item = StructuredRuleItem.model_validate(data)
            env = StructuredRuleEnvelope(rules=[item])
            return env.rules, env.model_dump()
        raise ValueError("JSON root must be an object or array of rule objects.")
    except ValidationError as exc:
        raise ValueError(f"Schema validation error: {exc}") from exc


class LLMProvider(ABC):
    """Abstract interface implemented by live LLM adapters (and strictly isolated dev simulator)."""

    provider_name: str
    model_id: str

    @abstractmethod
    async def verify_connectivity(self) -> tuple[bool, str]:
        """Verify credentials and live endpoint availability before a research run."""

    @abstractmethod
    async def generate_structured_rules(self, req: LLMCallRequest) -> LLMCallResult:
        """Execute a single model inference call and return full telemetry and parsed output."""
