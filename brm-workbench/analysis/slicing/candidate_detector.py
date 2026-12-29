"""Decision Point Detector Di = (Ci, Ai, Li) operating on Clang AST + CFG."""

from __future__ import annotations

import uuid

from analysis.clang.models import ParsedASTNode, ParsedFunction, ParsedFunctionCFG
from .models import RuleCandidateData

_COMPARISON_AND_LOGIC_OPS = {"==", "!=", ">=", "<=", ">", "<", "&&", "||", "!"}


def _build_children_map(nodes: list[ParsedASTNode]) -> dict[str, list[ParsedASTNode]]:
    children: dict[str, list[ParsedASTNode]] = {}
    for n in nodes:
        if n.parent_uid:
            children.setdefault(n.parent_uid, []).append(n)
    for k in children:
        children[k].sort(key=lambda x: (x.start_line, x.start_col))
    return children


def _collect_subtree(root: ParsedASTNode, children_map: dict[str, list[ParsedASTNode]]) -> list[ParsedASTNode]:
    out = [root]
    for ch in children_map.get(root.uid, []):
        out.extend(_collect_subtree(ch, children_map))
    return out


def _extract_tokens_from_subtree(
    nodes: list[ParsedASTNode],
) -> tuple[list[str], list[str], list[str]]:
    ops: list[str] = []
    consts: list[str] = []
    vars_found: list[str] = []
    for n in nodes:
        if n.operator_code and n.operator_code in _COMPARISON_AND_LOGIC_OPS and n.operator_code not in ops:
            ops.append(n.operator_code)
        if n.kind in ("IntegerLiteral", "FloatingLiteral", "CXXBoolLiteralExpr", "StringLiteral", "CharacterLiteral"):
            val = n.value_literal or n.source_snippet
            if val and val not in consts:
                consts.append(val)
        if n.kind == "DeclRefExpr" and n.name:
            if n.qual_type and "(" in n.qual_type and ")" in n.qual_type:
                continue
            if n.name not in vars_found:
                vars_found.append(n.name)
    return ops, consts, vars_found


def _get_exact_span_text(lines: list[str], start_line: int, start_col: int, end_line: int, end_col: int) -> str:
    if not lines or start_line <= 0 or start_line > len(lines):
        return ""
    end_line = max(start_line, min(end_line, len(lines)))
    if start_line == end_line:
        line_txt = lines[start_line - 1]
        s_idx = max(0, start_col - 1)
        # Clang end_col points to the start of the last token on simple literals/identifiers; extend across token
        tail = line_txt[s_idx:]
        if end_col > start_col:
            raw_slice = line_txt[s_idx:end_col]
            # Extend if end_col lands inside an identifier/number
            i = end_col
            while i < len(line_txt) and (line_txt[i].isalnum() or line_txt[i] in "_."):
                i += 1
            if i > end_col and (end_col <= len(line_txt)) and (line_txt[end_col - 1].isalnum() or line_txt[end_col - 1] in "_"):
                return line_txt[s_idx:i].strip()
            return raw_slice.strip() or tail.strip()
        return tail.strip()
    parts = [lines[start_line - 1][max(0, start_col - 1) :]]
    for ln in range(start_line + 1, end_line):
        parts.append(lines[ln - 1])
    parts.append(lines[end_line - 1][:end_col])
    return " ".join(p.strip() for p in parts if p.strip())


def _extract_action_summary(
    branch_node: ParsedASTNode,
    children_map: dict[str, list[ParsedASTNode]],
    lines: list[str],
) -> tuple[str, int, int]:
    """Extract primary consequence/outcome statement (return, assignment, call) from a branch subtree."""
    subtree = _collect_subtree(branch_node, children_map)
    for n in subtree:
        if n.kind == "ReturnStmt":
            txt = lines[n.start_line - 1].strip() if 0 < n.start_line <= len(lines) else n.source_snippet
            return txt.rstrip(";") + ";", n.start_line, n.end_line
    for n in subtree:
        if n.kind in ("BinaryOperator", "CompoundAssignOperator") and n.operator_code in (
            "=",
            "+=",
            "-=",
            "*=",
            "/=",
        ):
            txt = lines[n.start_line - 1].strip() if 0 < n.start_line <= len(lines) else n.source_snippet
            return txt.rstrip(";") + ";", n.start_line, n.end_line
    for n in subtree:
        if n.kind in ("CallExpr", "CXXMemberCallExpr"):
            txt = lines[n.start_line - 1].strip() if 0 < n.start_line <= len(lines) else n.source_snippet
            return txt.rstrip(";") + ";", n.start_line, n.end_line

    fallback = branch_node.source_snippet.strip() or (
        lines[branch_node.start_line - 1].strip() if 0 < branch_node.start_line <= len(lines) else ""
    )
    return fallback, branch_node.start_line, branch_node.end_line


def _extract_if_condition_text(if_node: ParsedASTNode, cond_node: ParsedASTNode, lines: list[str]) -> str:
    """Extract exact parenthesized condition text from an IfStmt source line(s)."""
    if 0 < if_node.start_line <= len(lines):
        # Join lines spanning condition
        end_l = max(if_node.start_line, min(cond_node.end_line, len(lines)))
        joined = " ".join(lines[ln - 1].strip() for ln in range(if_node.start_line, end_l + 1))
        idx = joined.find("if")
        if idx != -1:
            paren_start = joined.find("(", idx)
            if paren_start != -1:
                depth = 0
                for pos in range(paren_start, len(joined)):
                    ch = joined[pos]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                        if depth == 0:
                            return joined[paren_start + 1 : pos].strip()
    return _get_exact_span_text(lines, cond_node.start_line, cond_node.start_col, cond_node.end_line, cond_node.end_col)


def detect_candidates(
    functions: list[ParsedFunction],
    ast_nodes: list[ParsedASTNode],
    cfgs: dict[str, ParsedFunctionCFG],
    source_lines_by_file: dict[str, list[str]],
) -> list[RuleCandidateData]:
    """Detect business decision candidates Di = (Ci, Ai, Li) across parsed C++17 functions."""
    candidates: list[RuleCandidateData] = []
    ast_by_fn: dict[str, list[ParsedASTNode]] = {}
    for n in ast_nodes:
        fuid = getattr(n, "function_uid", None)
        if fuid:
            ast_by_fn.setdefault(fuid, []).append(n)

    counter = 1
    seen_spans: set[tuple[str, str, int, int, str]] = set()

    for fn in functions:
        if not fn.has_body:
            continue
        fn_nodes = ast_by_fn.get(fn.uid, [])
        children_map = _build_children_map(fn_nodes)
        lines = source_lines_by_file.get(fn.file_path, [])

        # Determine nesting depth per IfStmt / SwitchStmt
        node_by_uid = {n.uid: n for n in fn_nodes}

        def _is_nested(node: ParsedASTNode) -> bool:
            curr = node_by_uid.get(node.parent_uid or "")
            while curr is not None:
                if curr.kind in ("IfStmt", "SwitchStmt", "WhileStmt", "ForStmt"):
                    return True
                curr = node_by_uid.get(curr.parent_uid or "")
            return False

        for node in sorted(fn_nodes, key=lambda x: (x.start_line, x.start_col)):
            if node.kind == "IfStmt":
                children = children_map.get(node.uid, [])
                if len(children) < 2:
                    continue
                cond_node = children[0]
                then_node = children[1]
                else_node = children[2] if len(children) >= 3 else None

                cond_text = _extract_if_condition_text(node, cond_node, lines)
                then_action, act_sl, act_el = _extract_action_summary(then_node, children_map, lines)
                cond_sub = _collect_subtree(cond_node, children_map)
                then_sub = _collect_subtree(then_node, children_map)
                ops, consts, vars_found = _extract_tokens_from_subtree(cond_sub + then_sub)

                nested = _is_nested(node)
                det_kind = "nested_conditional" if nested else ("if_else_branch" if else_node else "if_statement")
                det_reason = (
                    "Nested conditional decision branch guarded by outer predicate"
                    if nested
                    else "Conditional if-statement controlling return or state outcome"
                )
                conf = 0.85 if (consts or ops) else 0.70

                key = (fn.file_path, fn.uid, node.start_line, act_el, cond_text)
                if key not in seen_spans and cond_text:
                    seen_spans.add(key)
                    candidates.append(
                        RuleCandidateData(
                            uid=str(uuid.uuid4()),
                            function_uid=fn.uid,
                            function_name=fn.qualified_name,
                            candidate_code=f"D{counter}",
                            detection_kind=det_kind,
                            detection_reason=det_reason,
                            condition_text=cond_text,
                            action_text=then_action,
                            source_file=fn.file_path,
                            start_line=node.start_line,
                            start_col=node.start_col,
                            end_line=max(node.start_line, act_el),
                            end_col=node.end_col,
                            condition_start_line=cond_node.start_line,
                            condition_end_line=cond_node.end_line,
                            action_start_line=act_sl,
                            action_end_line=act_el,
                            structural_confidence=conf,
                            operators=ops,
                            constants=consts,
                            variables=vars_found,
                            ast_node_uid=node.uid,
                        )
                    )
                    counter += 1

                # Detect explicit non-IfStmt else branch with substantive action (assignments/calls/non-trivial returns)
                if else_node is not None and else_node.kind != "IfStmt":
                    else_action, e_sl, e_el = _extract_action_summary(else_node, children_map, lines)
                    norm_else = else_action.strip().lower()
                    if norm_else and norm_else not in ("return false;", "return 0;"):
                        e_sub = _collect_subtree(else_node, children_map)
                        e_ops, e_consts, e_vars = _extract_tokens_from_subtree(cond_sub + e_sub)
                        neg_cond = f"!({cond_text})"
                        e_key = (fn.file_path, fn.uid, else_node.start_line, e_el, neg_cond)
                        if e_key not in seen_spans:
                            seen_spans.add(e_key)
                            candidates.append(
                                RuleCandidateData(
                                    uid=str(uuid.uuid4()),
                                    function_uid=fn.uid,
                                    function_name=fn.qualified_name,
                                    candidate_code=f"D{counter}",
                                    detection_kind="else_branch",
                                    detection_reason="Explicit else-branch consequence when negated condition holds",
                                    condition_text=neg_cond,
                                    action_text=else_action,
                                    source_file=fn.file_path,
                                    start_line=else_node.start_line,
                                    start_col=else_node.start_col,
                                    end_line=max(else_node.start_line, e_el),
                                    end_col=else_node.end_col,
                                    condition_start_line=cond_node.start_line,
                                    condition_end_line=cond_node.end_line,
                                    action_start_line=e_sl,
                                    action_end_line=e_el,
                                    structural_confidence=0.75,
                                    operators=["!"] + e_ops,
                                    constants=e_consts,
                                    variables=e_vars,
                                    ast_node_uid=else_node.uid,
                                )
                            )
                            counter += 1

            elif node.kind == "SwitchStmt":
                children = children_map.get(node.uid, [])
                if not children:
                    continue
                switch_cond = children[0]
                switch_var = ""
                if 0 < node.start_line <= len(lines):
                    sline = lines[node.start_line - 1]
                    p1 = sline.find("(")
                    p2 = sline.rfind(")")
                    if p1 != -1 and p2 > p1:
                        switch_var = sline[p1 + 1 : p2].strip()
                if not switch_var:
                    switch_var = switch_cond.source_snippet or "switch_expr"

                switch_sub = _collect_subtree(node, children_map)
                case_nodes = [n for n in switch_sub if n.kind in ("CaseStmt", "DefaultStmt")]
                case_values: list[str] = []
                for cn in case_nodes:
                    c_children = children_map.get(cn.uid, [])
                    if cn.kind == "CaseStmt" and c_children:
                        case_val = (
                            lines[cn.start_line - 1].split("case", 1)[-1].split(":", 1)[0].strip()
                            if 0 < cn.start_line <= len(lines)
                            else (c_children[0].value_literal or c_children[0].source_snippet)
                        )
                        case_values.append(case_val)
                        cond_expr = f"{switch_var} == {case_val}"
                        body_target = c_children[-1]
                        # If case wraps an IfStmt directly, let the nested IfStmt + CaseStmt both be visible
                        act_text, act_sl, act_el = _extract_action_summary(cn, children_map, lines)
                        c_ops, c_consts, c_vars = _extract_tokens_from_subtree(_collect_subtree(cn, children_map))
                        if case_val not in c_consts:
                            c_consts.append(case_val)
                        if "==" not in c_ops:
                            c_ops.insert(0, "==")
                        if body_target.kind != "IfStmt":
                            candidates.append(
                                RuleCandidateData(
                                    uid=str(uuid.uuid4()),
                                    function_uid=fn.uid,
                                    function_name=fn.qualified_name,
                                    candidate_code=f"D{counter}",
                                    detection_kind="switch_case",
                                    detection_reason="Switch-case branch dispatch",
                                    condition_text=cond_expr,
                                    action_text=act_text,
                                    source_file=fn.file_path,
                                    start_line=cn.start_line,
                                    start_col=cn.start_col,
                                    end_line=max(cn.start_line, act_el),
                                    end_col=cn.end_col,
                                    condition_start_line=cn.start_line,
                                    condition_end_line=cn.start_line,
                                    action_start_line=act_sl,
                                    action_end_line=act_el,
                                    structural_confidence=0.80,
                                    operators=c_ops,
                                    constants=c_consts,
                                    variables=c_vars,
                                    ast_node_uid=cn.uid,
                                )
                            )
                            counter += 1
                    elif cn.kind == "DefaultStmt":
                        cond_expr = (
                            f"{switch_var} != " + " && ".join(f"{switch_var} != {v}" for v in case_values)
                            if case_values
                            else f"default({switch_var})"
                        )
                        if case_values:
                            cond_expr = " && ".join(f"{switch_var} != {v}" for v in case_values)
                        act_text, act_sl, act_el = _extract_action_summary(cn, children_map, lines)
                        c_ops, c_consts, c_vars = _extract_tokens_from_subtree(_collect_subtree(cn, children_map))
                        candidates.append(
                            RuleCandidateData(
                                uid=str(uuid.uuid4()),
                                function_uid=fn.uid,
                                function_name=fn.qualified_name,
                                candidate_code=f"D{counter}",
                                detection_kind="switch_default",
                                detection_reason="Switch default fallback dispatch",
                                condition_text=cond_expr,
                                action_text=act_text,
                                source_file=fn.file_path,
                                start_line=cn.start_line,
                                start_col=cn.start_col,
                                end_line=max(cn.start_line, act_el),
                                end_col=cn.end_col,
                                condition_start_line=cn.start_line,
                                condition_end_line=cn.start_line,
                                action_start_line=act_sl,
                                action_end_line=act_el,
                                structural_confidence=0.72,
                                operators=c_ops,
                                constants=c_consts,
                                variables=c_vars,
                                ast_node_uid=cn.uid,
                            )
                        )
                        counter += 1

            elif node.kind == "ConditionalOperator":
                children = children_map.get(node.uid, [])
                if len(children) >= 3:
                    cond_n = children[0]
                    cond_txt = (
                        lines[node.start_line - 1].split("?", 1)[0].split("=", 1)[-1].split("return", 1)[-1].strip()
                        if 0 < node.start_line <= len(lines) and "?" in lines[node.start_line - 1]
                        else cond_n.source_snippet
                    )
                    true_txt = lines[children[1].start_line - 1].strip() if 0 < children[1].start_line <= len(lines) else children[1].source_snippet
                    c_ops, c_consts, c_vars = _extract_tokens_from_subtree(_collect_subtree(node, children_map))
                    candidates.append(
                        RuleCandidateData(
                            uid=str(uuid.uuid4()),
                            function_uid=fn.uid,
                            function_name=fn.qualified_name,
                            candidate_code=f"D{counter}",
                            detection_kind="ternary_conditional",
                            detection_reason="Ternary conditional expression",
                            condition_text=cond_txt,
                            action_text=true_txt,
                            source_file=fn.file_path,
                            start_line=node.start_line,
                            start_col=node.start_col,
                            end_line=node.end_line,
                            end_col=node.end_col,
                            condition_start_line=cond_n.start_line,
                            condition_end_line=cond_n.end_line,
                            action_start_line=node.start_line,
                            action_end_line=node.end_line,
                            structural_confidence=0.75,
                            operators=c_ops,
                            constants=c_consts,
                            variables=c_vars,
                            ast_node_uid=node.uid,
                        )
                    )
                    counter += 1

            elif node.kind == "ReturnStmt":
                # Detect return-based decision predicate when ReturnStmt returns a comparison/logical expr outside IfStmt cond
                ret_sub = _collect_subtree(node, children_map)
                has_predicate = any(
                    s.kind == "BinaryOperator" and s.operator_code in _COMPARISON_AND_LOGIC_OPS for s in ret_sub
                )
                if has_predicate and 0 < node.start_line <= len(lines):
                    raw_line = lines[node.start_line - 1].strip()
                    cond_expr = raw_line.removeprefix("return").strip().rstrip(";").strip()
                    key = (fn.file_path, fn.uid, node.start_line, node.end_line, cond_expr)
                    if key not in seen_spans and cond_expr:
                        seen_spans.add(key)
                        c_ops, c_consts, c_vars = _extract_tokens_from_subtree(ret_sub)
                        candidates.append(
                            RuleCandidateData(
                                uid=str(uuid.uuid4()),
                                function_uid=fn.uid,
                                function_name=fn.qualified_name,
                                candidate_code=f"D{counter}",
                                detection_kind="return_predicate",
                                detection_reason="Return statement directly evaluates boolean business predicate",
                                condition_text=cond_expr,
                                action_text="return true;",
                                source_file=fn.file_path,
                                start_line=node.start_line,
                                start_col=node.start_col,
                                end_line=node.end_line,
                                end_col=node.end_col,
                                condition_start_line=node.start_line,
                                condition_end_line=node.end_line,
                                action_start_line=node.start_line,
                                action_end_line=node.end_line,
                                structural_confidence=0.80,
                                operators=c_ops,
                                constants=c_consts,
                                variables=c_vars,
                                ast_node_uid=node.uid,
                            )
                        )
                        counter += 1

    return candidates
