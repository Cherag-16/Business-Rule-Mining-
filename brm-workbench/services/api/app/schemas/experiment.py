"""Pydantic schemas for Experiments, Execution Integrity, and Model Call Telemetry."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from .rules import PredictionOut


class ExperimentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    benchmark_version: str = Field(..., min_length=1, max_length=80)
    mode: str = Field(..., pattern="^(static_only|llm_only|hybrid)$")
    ablation_code: str | None = Field(default=None, pattern="^(A1|A2|A3|A4)$")
    execution_mode: str = Field(default="research", pattern="^(research|development)$")
    provider: str | None = None
    model_id: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    case_codes: list[str] | None = None


class ExperimentOut(BaseModel):
    id: str
    name: str
    benchmark_version_id: str | None
    benchmark_version: str | None = None
    project_id: str | None
    mode: str
    ablation_code: str | None
    execution_mode: str
    state: str
    provider: str
    model_id: str
    prompt_version: str | None = None
    temperature: float
    analyzer_version: str
    evaluator_version: str
    source_hash: str
    ground_truth_hash: str
    expected_calls: int
    successful_live_calls: int
    failed_calls: int
    simulated_calls: int
    invalid_reason: str | None
    superseded_by_id: str | None
    config_json: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ModelCallOut(BaseModel):
    id: str
    experiment_id: str
    benchmark_case_id: str | None
    candidate_id: str | None
    evidence_package_id: str | None
    call_index: int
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
    request_hash: str
    response_hash: str
    call_status: str
    error_detail: str | None
    is_simulated: bool
    raw_request_text: str
    raw_response_text: str
    parsed_prediction_json: dict[str, Any] | None

    model_config = {"from_attributes": True}


class ExperimentStatusOut(BaseModel):
    experiment: ExperimentOut
    completed_calls: int
    progress_ratio: float
    audit_trail: list[dict[str, Any]]


class ExperimentResultsOut(BaseModel):
    experiment: ExperimentOut
    metrics: list[dict[str, Any]]
    predictions: list[PredictionOut]
    model_calls: list[ModelCallOut]
    validation_records: list[dict[str, Any]]
