"""Pydantic schemas for benchmark versions, cases, ground-truth rules, and validation reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class GroundTruthRuleIn(BaseModel):
    rule_code: str = Field(..., min_length=1, max_length=80)
    rule_statement: str = Field(..., min_length=1)
    rule_type: str = Field(..., pattern="^(Behavioral|Constraint|Structural)$")
    normalized_condition: str = Field(..., min_length=1)
    normalized_action: str = Field(..., min_length=1)
    condition_variants: list[str] = Field(default_factory=list)
    constants: list[str] = Field(default_factory=list)
    source_file: str = Field(..., min_length=1)
    start_line: int = Field(..., ge=1)
    end_line: int = Field(..., ge=1)


class BenchmarkCaseIn(BaseModel):
    case_code: str = Field(..., min_length=1, max_length=80)
    title: str = Field(..., min_length=1, max_length=255)
    tier: str = Field(..., pattern="^(Simple|Compound|Nested|Data-Dependent|Cross-Function)$")
    domain: str = Field(..., pattern="^(Banking|Payroll|Insurance|Billing|Inventory|Fintech)$")
    file_name: str = Field(..., min_length=1, max_length=255)
    source_code: str = Field(..., min_length=1)
    ground_truth_rules: list[GroundTruthRuleIn] = Field(..., min_length=1)


class BenchmarkImportRequest(BaseModel):
    version: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    dataset_kind: str = Field(default="custom", pattern="^(official_benchmark|development_fixture|custom)$")
    is_official_benchmark: bool = False
    freeze: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    cases: list[BenchmarkCaseIn] = Field(..., min_length=1)


class GroundTruthRuleOut(BaseModel):
    id: str
    rule_code: str
    rule_statement: str
    rule_type: str
    normalized_condition: str
    normalized_action: str
    condition_variants_json: list[str]
    constants_json: list[str]
    source_file: str
    start_line: int
    end_line: int
    span_hash: str

    model_config = {"from_attributes": True}


class BenchmarkCaseOut(BaseModel):
    id: str
    case_code: str
    title: str
    tier: str
    domain: str
    file_name: str
    line_count: int
    source_hash: str
    ground_truth_rules: list[GroundTruthRuleOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class BenchmarkCaseDetailOut(BenchmarkCaseOut):
    source_code: str
    metadata_json: dict[str, Any]


class BenchmarkVersionOut(BaseModel):
    id: str
    version: str
    name: str
    description: str
    dataset_kind: str
    is_official_benchmark: bool
    is_frozen: bool
    validation_status: str
    total_cases: int
    total_rules: int
    source_hash: str
    ground_truth_hash: str
    validation_report_json: dict[str, Any]
    metadata_json: dict[str, Any]
    created_at: datetime
    frozen_at: datetime | None

    model_config = {"from_attributes": True}


class BenchmarkValidateRequest(BaseModel):
    version: str
    run_clang_compile_check: bool = True
