"""Data Dependency Graph (DDG) builder using reaching-definitions dataflow over Clang CFG."""

from __future__ import annotations

import uuid

from analysis.clang.models import ParsedASTNode, ParsedFunction, ParsedFunctionCFG
from .models import DependencyEdgeData, DependencyNodeData

_ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


def _node_line_in_block(line: int, start_l: int, end_l: int) -> bool:
    return start_l > 0 and start_l <= line <= max(start_l, end_l)


def build_ddg_for_function(
    fn: ParsedFunction,
    cfg: ParsedFunctionCFG | None,
    fn_ast_nodes: list[ParsedASTNode],
) -> tuple[list[DependencyNodeData], list[DependencyEdgeData]]:
    """
    Build def-use nodes and edges for a function by running iterative reaching-definitions
    dataflow across the compiler-generated CFG basic blocks (with AST fallback when CFG unavailable).
    """
    ast_by_uid = {n.uid: n for n in fn_ast_nodes}
    children_by_parent: dict[str, list[ParsedASTNode]] = {}
    for n in fn_ast_nodes:
        if n.parent_uid:
            children_by_parent.setdefault(n.parent_uid, []).append(n)

    dep_nodes: list[DependencyNodeData] = []
    # Map (line, var_name, kind) -> DependencyNodeData
    node_index: dict[tuple[int, str, str], DependencyNodeData] = {}
    var_types: dict[str, str] = {}

    def _get_or_create_node(var_name: str, var_type: str, kind: str, line: int, col: int, ast_uid: str | None, expr: str) -> DependencyNodeData:
        key = (line, var_name, kind)
        existing = node_index.get(key)
        if existing is not None:
            return existing
        d = DependencyNodeData(
            uid=str(uuid.uuid4()),
            function_uid=fn.uid,
            file_path=fn.file_path,
            var_name=var_name,
            var_type=var_type or var_types.get(var_name, ""),
            kind=kind,
            line=line,
            col=col,
            ast_node_uid=ast_uid,
            expression_text=expr,
        )
        node_index[key] = d
        dep_nodes.append(d)
        return d

    # 1. Parameters are initial definitions at function entry line
    for param in fn.parameters:
        if param.name:
            var_types[param.name] = param.qual_type
            _get_or_create_node(
                var_name=param.name,
                var_type=param.qual_type,
                kind="param",
                line=fn.start_line,
                col=param.col or 1,
                ast_uid=None,
                expr=f"param {param.qual_type} {param.name}",
            )

    # Track AST nodes that represent LHS write targets so we don't also mark them pure reads on `=`
    lhs_write_decl_uids: set[str] = set()
    for node in fn_ast_nodes:
        if node.kind == "VarDecl" and node.name:
            var_types[node.name] = node.qual_type or ""
            # Has initializer if VarDecl has a child expression
            has_init = len(children_by_parent.get(node.uid, [])) > 0
            if has_init:
                _get_or_create_node(
                    var_name=node.name,
                    var_type=node.qual_type or "",
                    kind="def",
                    line=node.start_line,
                    col=node.start_col,
                    ast_uid=node.uid,
                    expr=node.source_snippet,
                )
        elif node.kind in ("BinaryOperator", "CompoundAssignOperator") and node.operator_code in _ASSIGN_OPS:
            children = children_by_parent.get(node.uid, [])
            if children:
                lhs = children[0]
                lhs_ref = _find_first_decl_ref(lhs, children_by_parent)
                if lhs_ref and lhs_ref.name:
                    if node.operator_code == "=":
                        lhs_write_decl_uids.add(lhs_ref.uid)
                    else:
                        # Compound assignment (+=, -=, etc.) both reads and defines the variable
                        _get_or_create_node(
                            var_name=lhs_ref.name,
                            var_type=lhs_ref.qual_type or "",
                            kind="use",
                            line=lhs_ref.start_line,
                            col=lhs_ref.start_col,
                            ast_uid=lhs_ref.uid,
                            expr=node.source_snippet,
                        )
                    _get_or_create_node(
                        var_name=lhs_ref.name,
                        var_type=lhs_ref.qual_type or "",
                        kind="def",
                        line=node.start_line,
                        col=node.start_col,
                        ast_uid=node.uid,
                        expr=node.source_snippet,
                    )
        elif node.kind == "UnaryOperator" and node.operator_code in ("++", "--"):
            children = children_by_parent.get(node.uid, [])
            if children:
                ref = _find_first_decl_ref(children[0], children_by_parent)
                if ref and ref.name:
                    _get_or_create_node(
                        var_name=ref.name,
                        var_type=ref.qual_type or "",
                        kind="use",
                        line=ref.start_line,
                        col=ref.start_col,
                        ast_uid=ref.uid,
                        expr=node.source_snippet,
                    )
                    _get_or_create_node(
                        var_name=ref.name,
                        var_type=ref.qual_type or "",
                        kind="def",
                        line=node.start_line,
                        col=node.start_col,
                        ast_uid=node.uid,
                        expr=node.source_snippet,
                    )

    # 2. All non-pure-LHS variable references (and non-callee function names) are uses
    for node in fn_ast_nodes:
        if node.kind != "DeclRefExpr" or not node.name or node.uid in lhs_write_decl_uids:
            continue
        if node.qual_type and "(" in node.qual_type and ")" in node.qual_type:
            # Skip function designator DeclRefExprs (e.g., calling foo(...))
            continue
        parent = ast_by_uid.get(node.parent_uid or "")
        kind = "use"
        anc = parent
        hops = 0
        while anc is not None and hops < 8:
            if anc.kind == "ReturnStmt":
                kind = "return"
                break
            if anc.kind in ("CallExpr", "CXXMemberCallExpr"):
                kind = "call_arg"
                break
            if anc.kind in ("CompoundStmt", "IfStmt", "DeclStmt", "FunctionDecl"):
                break
            anc = ast_by_uid.get(anc.parent_uid or "")
            hops += 1

        _get_or_create_node(
            var_name=node.name,
            var_type=node.qual_type or "",
            kind=kind,
            line=node.start_line,
            col=node.start_col,
            ast_uid=node.uid,
            expr=parent.source_snippet if parent and parent.source_snippet else node.source_snippet,
        )

    # 3. Compute reaching definitions over CFG blocks
    edges: list[DependencyEdgeData] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_edge(def_node: DependencyNodeData, use_node: DependencyNodeData) -> None:
        if def_node.uid == use_node.uid:
            return
        key = (def_node.uid, use_node.uid, def_node.var_name)
        if key not in seen_edges:
            seen_edges.add(key)
            dep_kind = "param_flow" if def_node.kind == "param" else "data_def_use"
            edges.append(
                DependencyEdgeData(
                    function_uid=fn.uid,
                    from_node_uid=def_node.uid,
                    to_node_uid=use_node.uid,
                    dep_kind=dep_kind,
                    variable_name=def_node.var_name,
                    from_line=def_node.line,
                    to_line=use_node.line,
                )
            )

    defs = [n for n in dep_nodes if n.kind in ("param", "def")]
    uses = [n for n in dep_nodes if n.kind in ("use", "call_arg", "return")]

    if cfg and cfg.blocks:
        # Map definitions and uses to CFG blocks using block source line spans
        block_defs: dict[str, dict[str, DependencyNodeData]] = {b.block_label: {} for b in cfg.blocks}
        block_nodes_ordered: dict[str, list[DependencyNodeData]] = {b.block_label: [] for b in cfg.blocks}
        entry_label = next((b.block_label for b in cfg.blocks if b.node_type == "entry"), cfg.blocks[0].block_label)

        for d in sorted(defs, key=lambda x: (x.line, x.col)):
            if d.kind == "param":
                block_defs[entry_label][d.var_name] = d
                block_nodes_ordered[entry_label].append(d)
                continue
            placed = False
            for b in cfg.blocks:
                if b.node_type in ("entry", "exit"):
                    continue
                if _node_line_in_block(d.line, b.start_line, b.end_line):
                    block_defs[b.block_label][d.var_name] = d
                    block_nodes_ordered[b.block_label].append(d)
                    placed = True
                    break
            if not placed:
                block_defs[entry_label][d.var_name] = d

        for u in sorted(uses, key=lambda x: (x.line, x.col)):
            for b in cfg.blocks:
                if b.node_type in ("entry", "exit"):
                    continue
                if _node_line_in_block(u.line, b.start_line, b.end_line):
                    block_nodes_ordered[b.block_label].append(u)
                    break

        # Iterative reaching definitions: IN[B], OUT[B] map var_name -> set[DependencyNodeData uid]
        in_map: dict[str, dict[str, set[str]]] = {b.block_label: {} for b in cfg.blocks}
        out_map: dict[str, dict[str, set[str]]] = {b.block_label: {} for b in cfg.blocks}
        node_by_uid = {n.uid: n for n in dep_nodes}

        changed = True
        iterations = 0
        while changed and iterations < 60:
            changed = False
            iterations += 1
            for b in cfg.blocks:
                merged_in: dict[str, set[str]] = {}
                for pred in b.preds:
                    for var_nm, uid_set in out_map.get(pred, {}).items():
                        merged_in.setdefault(var_nm, set()).update(uid_set)

                new_out = {k: set(v) for k, v in merged_in.items()}
                # KILL previous definitions for variables overwritten in block B, GEN latest def in B
                for var_nm, def_node in block_defs.get(b.block_label, {}).items():
                    new_out[var_nm] = {def_node.uid}

                if merged_in != in_map[b.block_label] or new_out != out_map[b.block_label]:
                    in_map[b.block_label] = merged_in
                    out_map[b.block_label] = new_out
                    changed = True

        # Link reaching definitions to uses within each block (respecting intra-block order)
        for b in cfg.blocks:
            active: dict[str, set[str]] = {k: set(v) for k, v in in_map[b.block_label].items()}
            ordered = sorted(
                block_nodes_ordered.get(b.block_label, []),
                key=lambda x: (x.line, 0 if x.kind != "def" else 1, x.col),
            )
            for item in ordered:
                if item.kind in ("use", "call_arg", "return"):
                    for def_uid in active.get(item.var_name, set()):
                        _add_edge(node_by_uid[def_uid], item)
                elif item.kind in ("def", "param"):
                    active[item.var_name] = {item.uid}

    # Lexical fallback if CFG omitted a use or CFG unavailable: connect nearest preceding def
    connected_uses = {e.to_node_uid for e in edges}
    for u in uses:
        if u.uid in connected_uses:
            continue
        prior_defs = [d for d in defs if d.var_name == u.var_name and d.line <= u.line]
        if prior_defs:
            nearest = max(prior_defs, key=lambda d: (d.line, d.col))
            _add_edge(nearest, u)

    return dep_nodes, edges


def _find_first_decl_ref(node: ParsedASTNode, children_map: dict[str, list[ParsedASTNode]]) -> ParsedASTNode | None:
    if node.kind == "DeclRefExpr":
        return node
    for ch in children_map.get(node.uid, []):
        found = _find_first_decl_ref(ch, children_map)
        if found is not None:
            return found
    return None
