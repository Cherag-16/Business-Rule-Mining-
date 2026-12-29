"""Pydantic schemas for Phase 2 static analysis (AST, CFG, DDG, Call Graph)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class ParseAnalysisRequest(BaseModel):
    project_id: str | None = None
    benchmark_case_id: str | None = None


class CompilerDiagnosticOut(BaseModel):
    severity: str
    file_path: str
    line: int
    column: int
    message: str


class SourceFunctionOut(BaseModel):
    id: str
    analysis_run_id: str
    file_path: str
    name: str
    qualified_name: str
    return_type: str
    signature: str
    parameters_json: list[dict[str, Any]]
    start_line: int
    start_col: int
    end_line: int
    end_col: int
    is_method: bool
    class_name: str | None

    model_config = {"from_attributes": True}


class AnalysisRunOut(BaseModel):
    id: str
    project_id: str | None
    benchmark_case_id: str | None
    status: str
    analyzer_version: str
    clang_version: str
    diagnostics_json: list[dict[str, Any]]
    summary_json: dict[str, Any]
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
    functions: list[SourceFunctionOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class ASTNodeOut(BaseModel):
    id: str
    clang_node_id: str
    parent_id: str | None
    function_id: str | None
    kind: str
    name: str | None
    qual_type: str | None
    operator_code: str | None
    value_literal: str | None
    file_path: str
    start_line: int
    start_col: int
    end_line: int
    end_col: int
    source_snippet: str

    model_config = {"from_attributes": True}


class CFGNodeOut(BaseModel):
    id: str
    function_id: str
    block_label: str
    node_type: str
    statements_json: list[dict[str, Any]]
    terminator_text: str | None
    start_line: int
    end_line: int
    is_reachable: bool

    model_config = {"from_attributes": True}


class CFGEdgeOut(BaseModel):
    id: str
    function_id: str
    source_node_id: str
    target_node_id: str
    edge_kind: str
    condition_text: str | None

    model_config = {"from_attributes": True}


class CFGGraphOut(BaseModel):
    analysis_run_id: str
    function_id: str
    nodes: list[CFGNodeOut]
    edges: list[CFGEdgeOut]


class DependencyNodeOut(BaseModel):
    id: str
    function_id: str
    var_name: str
    var_type: str
    kind: str
    line: int
    col: int
    expression_text: str

    model_config = {"from_attributes": True}


class DependencyEdgeOut(BaseModel):
    id: str
    function_id: str
    from_node_id: str
    to_node_id: str
    dep_kind: str
    variable_name: str
    from_line: int
    to_line: int

    model_config = {"from_attributes": True}


class DDGGraphOut(BaseModel):
    analysis_run_id: str
    function_id: str | None
    nodes: list[DependencyNodeOut]
    edges: list[DependencyEdgeOut]


class CallGraphNodeOut(BaseModel):
    id: str
    function_id: str | None
    symbol_name: str
    qualified_name: str
    file_path: str
    start_line: int
    is_external: bool
    resolution_status: str

    model_config = {"from_attributes": True}


class CallGraphEdgeOut(BaseModel):
    id: str
    caller_node_id: str
    callee_node_id: str
    call_line: int
    call_col: int
    call_expr_text: str

    model_config = {"from_attributes": True}


class CallGraphOut(BaseModel):
    analysis_run_id: str
    nodes: list[CallGraphNodeOut]
    edges: list[CallGraphEdgeOut]
