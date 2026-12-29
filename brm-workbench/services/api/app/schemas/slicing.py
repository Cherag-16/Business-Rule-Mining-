"""Pydantic schemas for Rule Candidates, Program Slices, and Evidence Packages."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class RuleCandidateOut(BaseModel):
    id: str
    analysis_run_id: str
    function_id: str
    candidate_code: str
    detection_kind: str
    detection_reason: str
    condition_text: str
    action_text: str
    source_file: str
    start_line: int
    start_col: int
    end_line: int
    end_col: int
    structural_confidence: float
    operators_json: list[str]
    constants_json: list[str]
    variables_json: list[str]

    model_config = {"from_attributes": True}


class SliceComputeRequest(BaseModel):
    analysis_run_id: str
    function_id: str | None = None
    candidate_id: str | None = None
    criterion_line: int | None = None
    criterion_variable: str | None = None
    direction: str = Field(default="backward", pattern="^(backward|forward)$")


class ProgramSliceOut(BaseModel):
    id: str
    analysis_run_id: str
    candidate_id: str | None
    function_id: str
    criterion_line: int
    criterion_variable: str | None
    direction: str
    included_lines_json: list[dict[str, Any]]
    excluded_lines_json: list[dict[str, Any]]
    slice_code: str
    effective_path_condition: str
    dependency_edges_json: list[dict[str, Any]]
    original_line_count: int
    sliced_line_count: int
    original_token_count: int
    sliced_token_count: int
    line_context_reduction: float
    token_context_reduction: float
    approximation_note: str

    model_config = {"from_attributes": True}


class EvidenceItemOut(BaseModel):
    id: str
    evidence_id: str
    source_file: str
    start_line: int
    end_line: int
    start_col: int
    end_col: int
    content: str
    role: str

    model_config = {"from_attributes": True}


class EvidencePackageOut(BaseModel):
    id: str
    analysis_run_id: str
    candidate_id: str
    slice_id: str
    package_code: str
    function_name: str
    file_path: str
    start_line: int
    end_line: int
    condition_text: str
    action_text: str
    dependencies_json: list[str]
    call_relationships_json: list[dict[str, Any]]
    payload_json: dict[str, Any]
    source_hash: str
    created_at: datetime
    items: list[EvidenceItemOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}
