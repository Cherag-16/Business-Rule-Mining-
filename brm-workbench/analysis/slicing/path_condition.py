"""Effective Path Condition composer implementing Eq. (5): C_path = AND_{j=1..k} P_j."""

from __future__ import annotations

from analysis.clang.models import ParsedASTNode, ParsedFunction, ParsedFunctionCFG
from .candidate_detector import _extract_if_condition_text


def compute_effective_path_condition(
    target_line: int,
    base_condition: str | None,
    fn: ParsedFunction,
    fn_ast_nodes: list[ParsedASTNode],
    cfg: ParsedFunctionCFG | None,
    lines: list[str],
) -> tuple[str, list[int]]:
    """
    Compute the conjunction of all guarding predicates (including negated false-branches
    and early-return CFG guards) required to reach `target_line`.
    Returns (effective_path_condition_str, guard_line_numbers).
    """
    children_map: dict[str, list[ParsedASTNode]] = {}
    node_by_uid: dict[str, ParsedASTNode] = {}
    for n in fn_ast_nodes:
        node_by_uid[n.uid] = n
        if n.parent_uid:
            children_map.setdefault(n.parent_uid, []).append(n)
    for k in children_map:
        children_map[k].sort(key=lambda x: (x.start_line, x.start_col))

    # Locate the innermost AST node at or containing target_line
    anchor: ParsedASTNode | None = None
    for n in fn_ast_nodes:
        if n.start_line <= target_line <= n.end_line and n.kind not in ("FunctionDecl", "CXXMethodDecl"):
            if anchor is None or (n.end_line - n.start_line) <= (anchor.end_line - anchor.start_line):
                anchor = n

    predicates: list[str] = []
    guard_lines: list[int] = []

    # 1. Walk lexical AST parents upward from anchor to function root
    ancestors: list[ParsedASTNode] = []
    curr = anchor
    while curr is not None:
        ancestors.append(curr)
        curr = node_by_uid.get(curr.parent_uid or "")
    ancestors.reverse()

    for idx, anc in enumerate(ancestors):
        if anc.kind == "IfStmt":
            ch = children_map.get(anc.uid, [])
            if len(ch) < 2:
                continue
            cond_n, then_n = ch[0], ch[1]
            else_n = ch[2] if len(ch) >= 3 else None
            cond_txt = _extract_if_condition_text(anc, cond_n, lines)
            if not cond_txt:
                continue
            # Skip if target_line is literally the condition itself
            if anc.start_line == target_line and base_condition and cond_txt == base_condition:
                continue
            child_on_path = ancestors[idx + 1] if idx + 1 < len(ancestors) else None
            if child_on_path is not None and else_n is not None and child_on_path.uid == else_n.uid:
                predicates.append(f"!({cond_txt})")
                guard_lines.append(anc.start_line)
            elif child_on_path is not None and child_on_path.uid == then_n.uid:
                predicates.append(cond_txt)
                guard_lines.append(anc.start_line)
        elif anc.kind == "CaseStmt" and 0 < anc.start_line <= len(lines):
            # Find enclosing SwitchStmt
            switch_parent = next(
                (a for a in reversed(ancestors[:idx]) if a.kind == "SwitchStmt"), None
            )
            if switch_parent and 0 < switch_parent.start_line <= len(lines):
                sline = lines[switch_parent.start_line - 1]
                p1, p2 = sline.find("("), sline.rfind(")")
                sw_expr = sline[p1 + 1 : p2].strip() if p1 != -1 and p2 > p1 else "expr"
                case_val = lines[anc.start_line - 1].split("case", 1)[-1].split(":", 1)[0].strip()
                predicates.append(f"{sw_expr} == {case_val}")
                guard_lines.extend([switch_parent.start_line, anc.start_line])

    # 2. Check CFG early-return dominator guards preceding target_line
    if cfg and cfg.blocks:
        target_blocks = [
            b
            for b in cfg.blocks
            if b.node_type not in ("entry", "exit") and b.start_line <= target_line <= b.end_line
        ]
        if target_blocks:
            target_lbl = target_blocks[0].block_label
            block_map = {b.block_label: b for b in cfg.blocks}
            entry_lbl = next((b.block_label for b in cfg.blocks if b.node_type == "entry"), cfg.blocks[0].block_label)
            # Compute reachability without each branch block to find mandatory guard branches
            for blk in cfg.blocks:
                guard_ln = blk.terminator_line or blk.end_line or blk.start_line
                if blk.node_type != "branch" or guard_ln >= target_line or blk.block_label == target_lbl:
                    continue
                branch_edges = [e for e in cfg.edges if e.source_label == blk.block_label]
                if len(branch_edges) < 2:
                    continue
                true_edge = next((e for e in branch_edges if e.edge_kind == "true"), None)
                false_edge = next((e for e in branch_edges if e.edge_kind == "false"), None)
                if not true_edge or not false_edge:
                    continue

                can_reach_via_true = _can_reach(block_map, true_edge.target_label, target_lbl)
                can_reach_via_false = _can_reach(block_map, false_edge.target_label, target_lbl)
                if can_reach_via_true and not can_reach_via_false and true_edge.condition_text:
                    cond_clean = _clean_cfg_cond(true_edge.condition_text, lines, guard_ln)
                    if cond_clean and cond_clean not in predicates:
                        predicates.append(cond_clean)
                        guard_lines.append(guard_ln)
                elif can_reach_via_false and not can_reach_via_true and false_edge.condition_text:
                    raw_true = true_edge.condition_text or ""
                    src_cond = _clean_cfg_cond(raw_true, lines, guard_ln)
                    neg = f"!({src_cond})" if src_cond else false_edge.condition_text
                    if neg and neg not in predicates:
                        predicates.append(neg)
                        guard_lines.append(guard_ln)

    # 3. Append the candidate's own condition last if provided
    if base_condition and base_condition not in predicates:
        predicates.append(base_condition)

    deduped: list[str] = []
    for p in predicates:
        p_clean = p.strip()
        if p_clean and p_clean not in deduped:
            deduped.append(p_clean)

    # Wrap compound disjunctions in parens when forming conjunction
    formatted: list[str] = []
    for p in deduped:
        if len(deduped) > 1 and " || " in p and not (p.startswith("(") and p.endswith(")")):
            formatted.append(f"({p})")
        else:
            formatted.append(p)

    return " && ".join(formatted), sorted(set(ln for ln in guard_lines if ln > 0))


def _can_reach(block_map: dict[str, object], start: str, target: str) -> bool:
    if start == target:
        return True
    visited: set[str] = set()
    stack = [start]
    while stack:
        curr = stack.pop()
        if curr == target:
            return True
        if curr in visited or curr not in block_map:
            continue
        visited.add(curr)
        blk = block_map[curr]
        for s in getattr(blk, "succs", []):
            if s != "NULL" and s not in visited:
                stack.append(s)
    return False


def _clean_cfg_cond(cfg_cond: str, lines: list[str], line_num: int) -> str:
    if 0 < line_num <= len(lines):
        raw = lines[line_num - 1].strip()
        if "if" in raw and "(" in raw:
            p1 = raw.find("(")
            depth = 0
            for i in range(p1, len(raw)):
                if raw[i] == "(":
                    depth += 1
                elif raw[i] == ")":
                    depth -= 1
                    if depth == 0:
                        return raw[p1 + 1 : i].strip()
    return cfg_cond.strip()
