"""Interprocedural Call Graph (CG) builder distinguishing resolved and external calls."""

from __future__ import annotations

import uuid
from typing import Any

from analysis.clang.models import ParsedFunction
from .models import CallGraphEdgeData, CallGraphNodeData


def build_call_graph(
    functions: list[ParsedFunction],
    call_sites: list[dict[str, Any]],
) -> tuple[list[CallGraphNodeData], list[CallGraphEdgeData]]:
    """Build project call graph separating resolved internal functions from external/unresolved symbols."""
    cg_nodes: list[CallGraphNodeData] = []
    cg_edges: list[CallGraphEdgeData] = []

    fn_by_uid: dict[str, ParsedFunction] = {f.uid: f for f in functions}
    node_by_fn_uid: dict[str, CallGraphNodeData] = {}
    fn_by_decl_id: dict[str, ParsedFunction] = {}
    fn_by_qual: dict[str, ParsedFunction] = {}
    fn_by_name: dict[str, ParsedFunction] = {}

    for fn in functions:
        node = CallGraphNodeData(
            uid=str(uuid.uuid4()),
            function_uid=fn.uid,
            symbol_name=fn.name,
            qualified_name=fn.qualified_name,
            file_path=fn.file_path,
            start_line=fn.start_line,
            is_external=False if fn.has_body else True,
            resolution_status="resolved" if fn.has_body else "unresolved",
        )
        cg_nodes.append(node)
        node_by_fn_uid[fn.uid] = node
        if fn.clang_node_id:
            fn_by_decl_id[fn.clang_node_id] = fn
        if fn.has_body or fn.qualified_name not in fn_by_qual:
            fn_by_qual[fn.qualified_name] = fn
        if fn.has_body or fn.name not in fn_by_name:
            fn_by_name[fn.name] = fn

    external_nodes: dict[str, CallGraphNodeData] = {}
    seen_edges: set[tuple[str, str, int]] = set()

    for site in call_sites:
        caller_uid = site["caller_function_uid"]
        caller_node = node_by_fn_uid.get(caller_uid)
        if caller_node is None:
            continue

        callee_fn: ParsedFunction | None = None
        decl_id = site.get("callee_decl_id")
        if decl_id and decl_id in fn_by_decl_id:
            callee_fn = fn_by_decl_id[decl_id]
        elif site["callee_qualified"] in fn_by_qual:
            callee_fn = fn_by_qual[site["callee_qualified"]]
        elif site["callee_name"] in fn_by_name:
            callee_fn = fn_by_name[site["callee_name"]]

        if callee_fn is not None and callee_fn.has_body:
            callee_node = node_by_fn_uid[callee_fn.uid]
        elif callee_fn is not None and not callee_fn.has_body:
            callee_node = node_by_fn_uid[callee_fn.uid]
        else:
            qname = site["callee_qualified"]
            if qname not in external_nodes:
                is_std = qname.startswith("std::") or "::basic_string" in qname or "operator" in qname
                status = "stdlib" if is_std else "unresolved"
                ext_node = CallGraphNodeData(
                    uid=str(uuid.uuid4()),
                    function_uid=None,
                    symbol_name=site["callee_name"],
                    qualified_name=qname,
                    file_path="",
                    start_line=0,
                    is_external=True,
                    resolution_status=status,
                )
                external_nodes[qname] = ext_node
                cg_nodes.append(ext_node)
            callee_node = external_nodes[qname]

        edge_key = (caller_node.uid, callee_node.uid, int(site["line"]))
        if edge_key not in seen_edges:
            seen_edges.add(edge_key)
            cg_edges.append(
                CallGraphEdgeData(
                    caller_node_uid=caller_node.uid,
                    callee_node_uid=callee_node.uid,
                    call_line=int(site["line"]),
                    call_col=int(site["col"]),
                    call_expr_text=site.get("expr_text", ""),
                )
            )

    return cg_nodes, cg_edges
