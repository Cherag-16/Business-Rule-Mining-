"""Data structures for Decision Candidates, Effective Path Conditions, Slicing, and Evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RuleCandidateData:
    uid: str
    function_uid: str
    function_name: str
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
    condition_start_line: int
    condition_end_line: int
    action_start_line: int
    action_end_line: int
    structural_confidence: float
    operators: list[str] = field(default_factory=list)
    constants: list[str] = field(default_factory=list)
    variables: list[str] = field(default_factory=list)
    ast_node_uid: str | None = None


@dataclass
class ProgramSliceData:
    uid: str
    candidate_uid: str | None
    function_uid: str
    criterion_line: int
    criterion_variable: str | None
    direction: str
    included_lines: list[dict[str, Any]]
    excluded_lines: list[dict[str, Any]]
    slice_code: str
    effective_path_condition: str
    dependency_edges: list[dict[str, Any]]
    original_line_count: int
    sliced_line_count: int
    original_token_count: int
    sliced_token_count: int
    line_context_reduction: float
    token_context_reduction: float
    approximation_note: str


@dataclass
class EvidenceItemData:
    evidence_id: str  # S1, S2, ...
    source_file: str
    start_line: int
    end_line: int
    start_col: int
    end_col: int
    content: str
    role: str  # predicate | action | dependency_def | enclosing_guard | callee_slice


@dataclass
class EvidencePackageData:
    uid: str
    candidate_uid: str
    slice_uid: str
    package_code: str
    function_name: str
    file_path: str
    start_line: int
    end_line: int
    condition_text: str
    action_text: str
    dependencies: list[str]
    call_relationships: list[dict[str, Any]]
    items: list[EvidenceItemData]
    payload: dict[str, Any]
    source_hash: str
