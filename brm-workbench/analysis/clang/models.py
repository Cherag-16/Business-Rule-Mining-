"""Normalized structural IR dataclasses produced by compiler-backed Clang C++17 analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CompilerDiagnostic:
    severity: str  # error | warning | note | fatal
    file_path: str
    line: int
    column: int
    message: str


@dataclass
class ParsedASTNode:
    uid: str
    clang_node_id: str
    parent_uid: str | None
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
    referenced_decl_id: str | None = None
    is_implicit: bool = False


@dataclass
class ParsedParameter:
    name: str
    qual_type: str
    line: int
    col: int


@dataclass
class ParsedFunction:
    uid: str
    clang_node_id: str
    file_path: str
    name: str
    qualified_name: str
    return_type: str
    signature: str
    parameters: list[ParsedParameter]
    start_line: int
    start_col: int
    end_line: int
    end_col: int
    is_method: bool
    class_name: str | None
    has_body: bool
    body_ast_uid: str | None = None


@dataclass
class ParsedCFGBlock:
    block_label: str
    node_type: str  # entry | exit | branch | switch | return | block
    statements: list[dict[str, Any]] = field(default_factory=list)
    terminator_text: str | None = None
    terminator_line: int = 0
    preds: list[str] = field(default_factory=list)
    succs: list[str] = field(default_factory=list)
    start_line: int = 0
    end_line: int = 0
    is_reachable: bool = True


@dataclass
class ParsedCFGEdge:
    source_label: str
    target_label: str
    edge_kind: str  # true | false | unconditional | case | default | loop_back
    condition_text: str | None = None


@dataclass
class ParsedFunctionCFG:
    function_uid: str
    function_name: str
    qualified_name: str
    blocks: list[ParsedCFGBlock]
    edges: list[ParsedCFGEdge]


@dataclass
class StructuralAnalysisResult:
    """Eq. (2) conceptual structural set A = [AST, CFG, DDG, CG, V, C] (AST + CFG + Diagnostics layer)."""

    clang_version: str
    compiler_args: list[str]
    diagnostics: list[CompilerDiagnostic]
    has_errors: bool
    functions: list[ParsedFunction]
    ast_nodes: list[ParsedASTNode]
    cfgs: dict[str, ParsedFunctionCFG]  # keyed by function_uid
    call_sites: list[dict[str, Any]]
    source_lines_by_file: dict[str, list[str]]
