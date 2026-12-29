"""Pydantic schemas for extracted structured rules and deterministic validation results."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class ExtractRulesRequest(BaseModel):
    analysis_run_id: str
    candidate_id: str | None = None
    mode: str = Field(default="hybrid", pattern="^(static_only|llm_only|hybrid)$")
    ablation_code: str | None = Field(default=None, pattern="^(A1|A2|A3|A4)$")
    execution_mode: str = Field(default="research", pattern="^(research|development)$")
    provider: str | None = None
    model_id: str | None = None


class ValidationResultOut(BaseModel):
    id: str
    experiment_id: str
    prediction_id: str | None
    ground_truth_rule_id: str | None
    cc_pass: bool
    ac_pass: bool
    kc_pass: bool
    tc_pass: bool
    sm_pass: bool
    ga_pass: bool
    evidence_pass: bool
    span_pass: bool
    us_pass: bool
    duplicate_pass: bool
    is_tp: bool
    is_traceable: bool
    is_unsupported: bool
    classification: str
    error_category: str | None
    failure_explanation: str
    details_json: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class PredictionOut(BaseModel):
    id: str
    experiment_id: str
    benchmark_case_id: str | None
    model_call_id: str | None
    candidate_id: str | None
    evidence_package_id: str | None
    rule_code: str
    natural_language_rule: str
    rule_type: str
    normalized_condition: str
    normalized_action: str
    constants_json: list[str]
    source_file: str
    start_line: int
    end_line: int
    evidence_ids_json: list[str]
    unsupported_assumptions_json: list[str]
    support_score: float
    raw_output_json: dict[str, Any]
    normalized_repr_json: dict[str, Any]
    prediction_hash: str
    created_at: datetime
    validation: ValidationResultOut | None = None

    model_config = {"from_attributes": True}


class RuleExtractionResponse(BaseModel):
    experiment_id: str
    state: str
    execution_mode: str
    mode: str
    invalid_reason: str | None = None
    rules: list[PredictionOut]
    model_call_status: str | None = None
