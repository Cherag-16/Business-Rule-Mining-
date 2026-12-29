"""Data models for DDG, CDG, and Call Graph representations."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DependencyNodeData:
    uid: str
    function_uid: str
    file_path: str
    var_name: str
    var_type: str
    kind: str  # param | def | use | call_arg | return
    line: int
    col: int
    ast_node_uid: str | None = None
    expression_text: str = ""


@dataclass
class DependencyEdgeData:
    function_uid: str
    from_node_uid: str
    to_node_uid: str
    dep_kind: str  # data_def_use | control_dep | param_flow
    variable_name: str
    from_line: int
    to_line: int


@dataclass
class CallGraphNodeData:
    uid: str
    function_uid: str | None
    symbol_name: str
    qualified_name: str
    file_path: str
    start_line: int
    is_external: bool
    resolution_status: str  # resolved | stdlib | unresolved


@dataclass
class CallGraphEdgeData:
    caller_node_uid: str
    callee_node_uid: str
    call_line: int
    call_col: int
    call_expr_text: str


@dataclass
class ControlDependenceEdge:
    function_uid: str
    controller_block: str
    dependent_block: str
    controller_line: int
    dependent_line: int
    branch_label: str  # true | false | case | default


@dataclass
class GraphBundle:
    dep_nodes: list[DependencyNodeData] = field(default_factory=list)
    dep_edges: list[DependencyEdgeData] = field(default_factory=list)
    cg_nodes: list[CallGraphNodeData] = field(default_factory=list)
    cg_edges: list[CallGraphEdgeData] = field(default_factory=list)
    cdg_edges: list[ControlDependenceEdge] = field(default_factory=list)
