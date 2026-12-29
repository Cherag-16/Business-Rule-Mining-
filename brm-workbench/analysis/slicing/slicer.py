"""Backward Program Slicer implementing Eq. (4) over CFG, CDG, DDG, and Call Graph."""

from __future__ import annotations

import re
import uuid
from typing import Any

from analysis.clang.models import ParsedASTNode, ParsedFunction, ParsedFunctionCFG
from analysis.graphs.models import CallGraphEdgeData, CallGraphNodeData, ControlDependenceEdge, DependencyEdgeData, DependencyNodeData
from .models import ProgramSliceData, RuleCandidateData
from .path_condition import compute_effective_path_condition

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|>=|<=|==|!=|&&|\|\||[+\-*/<>!=;(){}]")

APPROXIMATION_NOTE = (
    "Deterministic backward static slice approximation over AST, Clang CFG, CDG, reaching-definition DDG, "
    "and internal Call Graph edges. Does not guarantee a mathematically minimal slice for arbitrary C++ "
    "pointer aliasing, heap mutation, macro expansion, or concurrency (Cherag Saxena, Sections V.C & XV)."
)


def _count_tokens(text: str) -> int:
    return len(_TOKEN_RE.findall(text))


def compute_backward_slice(
    functions: list[ParsedFunction],
    ast_nodes: list[ParsedASTNode],
    cfgs: dict[str, ParsedFunctionCFG],
    ddg_nodes: list[DependencyNodeData],
    ddg_edges: list[DependencyEdgeData],
    cdg_edges: list[ControlDependenceEdge],
    cg_nodes: list[CallGraphNodeData],
    cg_edges: list[CallGraphEdgeData],
    source_lines_by_file: dict[str, list[str]],
    function_uid: str,
    criterion_line: int,
    criterion_variable: str | None = None,
    candidate: RuleCandidateData | None = None,
    direction: str = "backward",
) -> ProgramSliceData:
    """Compute backward intra- and inter-procedural slice around a decision or line criterion."""
    fn_by_uid = {f.uid: f for f in functions}
    target_fn = fn_by_uid[function_uid]
    lines = source_lines_by_file.get(target_fn.file_path, [])

    ast_by_fn: dict[str, list[ParsedASTNode]] = {}
    for n in ast_nodes:
        fuid = getattr(n, "function_uid", None)
        if fuid:
            ast_by_fn.setdefault(fuid, []).append(n)

    ddg_nodes_by_fn: dict[str, list[DependencyNodeData]] = {}
    for dn in ddg_nodes:
        ddg_nodes_by_fn.setdefault(dn.function_uid, []).append(dn)

    ddg_edges_by_fn: dict[str, list[DependencyEdgeData]] = {}
    for de in ddg_edges:
        ddg_edges_by_fn.setdefault(de.function_uid, []).append(de)

    cdg_by_fn: dict[str, list[ControlDependenceEdge]] = {}
    for ce in cdg_edges:
        cdg_by_fn.setdefault(ce.function_uid, []).append(ce)

    cg_node_by_uid = {n.uid: n for n in cg_nodes}
    cg_node_by_fn = {n.function_uid: n for n in cg_nodes if n.function_uid}

    # Track included (file_path, line) -> role
    included: dict[tuple[str, int], str] = {}
    recorded_dep_edges: list[dict[str, Any]] = []
    seen_dep_records: set[tuple[str, int, int, str]] = set()

    def _mark(file_path: str, ln: int, role: str) -> None:
        if ln <= 0:
            return
        key = (file_path, ln)
        if key not in included:
            included[key] = role

    def _record_edge(dep_type: str, file_path: str, frm: int, to: int, label: str) -> None:
        k = (dep_type, frm, to, label)
        if k not in seen_dep_records:
            seen_dep_records.add(k)
            recorded_dep_edges.append(
                {
                    "type": dep_type,
                    "file": file_path,
                    "from_line": frm,
                    "to_line": to,
                    "label": label,
                }
            )

    # Seed lines from candidate or criterion_line
    _mark(target_fn.file_path, target_fn.start_line, "function_signature")
    if candidate is not None:
        for ln in range(candidate.condition_start_line, candidate.condition_end_line + 1):
            _mark(target_fn.file_path, ln, "predicate")
        for ln in range(candidate.action_start_line, candidate.action_end_line + 1):
            _mark(target_fn.file_path, ln, "action")
        seed_lines = set(range(candidate.condition_start_line, candidate.action_end_line + 1))
    else:
        _mark(target_fn.file_path, criterion_line, "criterion")
        seed_lines = {criterion_line}

    # Compute effective path condition for the criterion line
    base_cond = candidate.condition_text if candidate else None
    eff_path_cond, guard_lines = compute_effective_path_condition(
        target_line=criterion_line,
        base_condition=base_cond,
        fn=target_fn,
        fn_ast_nodes=ast_by_fn.get(target_fn.uid, []),
        cfg=cfgs.get(target_fn.uid),
        lines=lines,
    )
    for gl in guard_lines:
        _mark(target_fn.file_path, gl, "enclosing_guard")
        _record_edge("control_guard", target_fn.file_path, gl, criterion_line, "path_guard")

    # Iterative backward slicing worklist: (fn_uid, line, optional_target_var)
    worklist: list[tuple[str, int, str | None]] = [(target_fn.uid, ln, criterion_variable) for ln in sorted(seed_lines)]
    for gl in guard_lines:
        worklist.append((target_fn.uid, gl, None))
    visited_states: set[tuple[str, int, str | None]] = set()
    visited_callees: set[str] = set()

    while worklist:
        cur_fn_uid, cur_line, cur_var = worklist.pop(0)
        state = (cur_fn_uid, cur_line, cur_var)
        if state in visited_states:
            continue
        visited_states.add(state)

        cur_fn = fn_by_uid.get(cur_fn_uid)
        if cur_fn is None:
            continue
        cur_ddg_nodes = ddg_nodes_by_fn.get(cur_fn_uid, [])
        cur_ddg_edges = ddg_edges_by_fn.get(cur_fn_uid, [])
        cur_cdg_edges = cdg_by_fn.get(cur_fn_uid, [])
        cur_cfg = cfgs.get(cur_fn_uid)

        # 1. Data dependencies reaching cur_line (filtered by cur_var if provided)
        for edge in cur_ddg_edges:
            if edge.to_line == cur_line and (cur_var is None or edge.variable_name == cur_var):
                _mark(cur_fn.file_path, edge.from_line, "dependency_def")
                _record_edge("data_dep", cur_fn.file_path, edge.from_line, edge.to_line, edge.variable_name)
                worklist.append((cur_fn_uid, edge.from_line, None))

        # Also if cur_var specified, check if a def node on cur_line uses other variables via RHS
        if cur_var is None:
            for dn in cur_ddg_nodes:
                if dn.line == cur_line and dn.kind in ("use", "call_arg", "return"):
                    for edge in cur_ddg_edges:
                        if edge.to_node_uid == dn.uid:
                            _mark(cur_fn.file_path, edge.from_line, "dependency_def")
                            _record_edge("data_dep", cur_fn.file_path, edge.from_line, edge.to_line, edge.variable_name)
                            worklist.append((cur_fn_uid, edge.from_line, None))

        # 2. Control dependencies from CDG / CFG
        for ce in cur_cdg_edges:
            if ce.dependent_line == cur_line and ce.controller_line > 0:
                _mark(cur_fn.file_path, ce.controller_line, "enclosing_guard")
                _record_edge("control_dep", cur_fn.file_path, ce.controller_line, cur_line, ce.branch_label)
                worklist.append((cur_fn_uid, ce.controller_line, None))

        # If CFG block has multi-line span containing cur_line, check controller blocks for that block
        if cur_cfg:
            for blk in cur_cfg.blocks:
                if blk.start_line <= cur_line <= blk.end_line:
                    for ce in cur_cdg_edges:
                        if ce.dependent_block == blk.block_label and ce.controller_line > 0:
                            _mark(cur_fn.file_path, ce.controller_line, "enclosing_guard")
                            _record_edge("control_dep", cur_fn.file_path, ce.controller_line, cur_line, ce.branch_label)
                            worklist.append((cur_fn_uid, ce.controller_line, None))

        # 3. Interprocedural call graph dependencies on cur_line
        caller_cg_node = cg_node_by_fn.get(cur_fn_uid)
        if caller_cg_node:
            for cg_edge in cg_edges:
                if cg_edge.caller_node_id if hasattr(cg_edge, "caller_node_id") else False:
                    pass
                if cg_edge.caller_node_uid == caller_cg_node.uid and cg_edge.call_line == cur_line:
                    callee_cg = cg_node_by_uid.get(cg_edge.callee_node_uid)
                    if callee_cg and not callee_cg.is_external and callee_cg.function_uid:
                        callee_fn = fn_by_uid.get(callee_cg.function_uid)
                        if callee_fn and callee_fn.uid not in visited_callees:
                            visited_callees.add(callee_fn.uid)
                            _mark(callee_fn.file_path, callee_fn.start_line, "callee_signature")
                            _record_edge(
                                "interprocedural_call",
                                cur_fn.file_path,
                                cur_line,
                                callee_fn.start_line,
                                callee_fn.qualified_name,
                            )
                            # Seed backward slice inside callee from all its return statements
                            callee_ast = ast_by_fn.get(callee_fn.uid, [])
                            ret_lines = [n.start_line for n in callee_ast if n.kind == "ReturnStmt" and n.start_line > 0]
                            if not ret_lines:
                                ret_lines = list(range(callee_fn.start_line, callee_fn.end_line + 1))
                            for rl in ret_lines:
                                _mark(callee_fn.file_path, rl, "callee_slice")
                                worklist.append((callee_fn.uid, rl, None))

    # Build included / excluded lines and context reduction metrics
    # Include closing brace lines if their opening line is included for readability
    included_list: list[dict[str, Any]] = []
    for (fpath, ln) in sorted(included.keys(), key=lambda x: (0 if x[0] == target_fn.file_path else 1, x[0], x[1])):
        flines = source_lines_by_file.get(fpath, [])
        txt = flines[ln - 1].rstrip() if 0 < ln <= len(flines) else ""
        if txt.strip():
            included_list.append(
                {
                    "file": fpath,
                    "line": ln,
                    "content": txt,
                    "role": included[(fpath, ln)],
                }
            )

    # Original context: target function + any traversed callee functions (matching slice scope)
    original_lines_set: set[tuple[str, int]] = set()
    scope_fns = [target_fn] + [fn_by_uid[fid] for fid in visited_callees if fid in fn_by_uid]
    excluded_list: list[dict[str, Any]] = []
    for sfn in scope_fns:
        flines = source_lines_by_file.get(sfn.file_path, [])
        for ln in range(sfn.start_line, min(sfn.end_line, len(flines)) + 1):
            txt = flines[ln - 1].rstrip()
            if not txt.strip() or txt.strip() in ("{", "}"):
                continue
            original_lines_set.add((sfn.file_path, ln))
            if (sfn.file_path, ln) not in included:
                excluded_list.append({"file": sfn.file_path, "line": ln, "content": txt})

    slice_code = "\n".join(f"{item['file']}:{item['line']}: {item['content']}" for item in included_list)
    slice_raw_code = "\n".join(item["content"] for item in included_list)
    orig_code = "\n".join(
        source_lines_by_file.get(fp, [""])[ln - 1]
        for (fp, ln) in sorted(original_lines_set)
        if 0 < ln <= len(source_lines_by_file.get(fp, []))
    )

    orig_lines = max(1, len(original_lines_set))
    sliced_lines = max(1, len(included_list))
    orig_tokens = max(1, _count_tokens(orig_code))
    sliced_tokens = max(1, _count_tokens(slice_raw_code))

    line_cr = max(0.0, min(1.0, 1.0 - (sliced_lines / orig_lines))) if sliced_lines <= orig_lines else 0.0
    token_cr = max(0.0, min(1.0, 1.0 - (sliced_tokens / orig_tokens))) if sliced_tokens <= orig_tokens else 0.0

    return ProgramSliceData(
        uid=str(uuid.uuid4()),
        candidate_uid=candidate.uid if candidate else None,
        function_uid=target_fn.uid,
        criterion_line=criterion_line,
        criterion_variable=criterion_variable,
        direction=direction,
        included_lines=included_list,
        excluded_lines=excluded_list,
        slice_code=slice_code,
        effective_path_condition=eff_path_cond,
        dependency_edges=recorded_dep_edges,
        original_line_count=orig_lines,
        sliced_line_count=sliced_lines,
        original_token_count=orig_tokens,
        sliced_token_count=sliced_tokens,
        line_context_reduction=round(line_cr, 4),
        token_context_reduction=round(token_cr, 4),
        approximation_note=APPROXIMATION_NOTE,
    )
