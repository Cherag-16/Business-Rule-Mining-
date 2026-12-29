"""Parser for Clang Static Analyzer compiler-generated CFG output (`debug.DumpCFG`)."""

from __future__ import annotations

import re

from .models import ParsedCFGBlock, ParsedCFGEdge, ParsedFunctionCFG

_BLOCK_RE = re.compile(r"^\s+\[(B\d+)(?:\s+\((ENTRY|EXIT)\))?\]\s*$")
_STMT_RE = re.compile(r"^\s+(\d+):\s*(.*)$")
_TERM_RE = re.compile(r"^\s+T:\s*(.+)$")
_PREDS_RE = re.compile(r"^\s+Preds\s*\(\d+\):\s*(.*)$")
_SUCCS_RE = re.compile(r"^\s+Succs\s*\(\d+\):\s*(.*)$")
_CASE_RE = re.compile(r"^\s+(case\s+.+:|default:)\s*$")
_REF_RE = re.compile(r"\[(B\d+)\.(\d+)\]")


def _resolve_cfg_expr(
    text: str,
    stmt_lookup: dict[tuple[str, str], str],
    depth: int = 0,
) -> str:
    """Expand Clang CFG sub-expression references like [B5.2] >= [B5.3] into readable code."""
    if depth > 12:
        return text

    def _replace(match: re.Match[str]) -> str:
        blk, idx = match.group(1), match.group(2)
        raw = stmt_lookup.get((blk, idx))
        if raw is None:
            return match.group(0)
        if "(ImplicitCastExpr" in raw:
            inner = raw.split(" (ImplicitCastExpr", 1)[0].strip()
            return _resolve_cfg_expr(inner, stmt_lookup, depth + 1)
        cleaned = re.sub(r"\s+\((OperatorCall|CXXConstructExpr.*)\)\s*$", "", raw).strip()
        return _resolve_cfg_expr(cleaned, stmt_lookup, depth + 1)

    resolved = _REF_RE.sub(_replace, text).strip()
    return resolved


def parse_clang_cfg_output(raw_stderr: str) -> list[ParsedFunctionCFG]:
    """Parse Clang `-analyzer-checker=debug.DumpCFG` output into per-function CFG structures."""
    functions: list[ParsedFunctionCFG] = []
    current_sig: str | None = None
    current_blocks: list[ParsedCFGBlock] = []
    current_block: ParsedCFGBlock | None = None
    pending_case_label: str | None = None

    def _flush_function() -> None:
        nonlocal current_sig, current_blocks, current_block
        if current_block is not None:
            current_blocks.append(current_block)
            current_block = None
        if current_sig is None or not current_blocks:
            current_sig = None
            current_blocks = []
            return

        stmt_lookup: dict[tuple[str, str], str] = {}
        for blk in current_blocks:
            for st in blk.statements:
                stmt_lookup[(blk.block_label, str(st["index"]))] = st["raw"]

        block_map = {b.block_label: b for b in current_blocks}
        edges: list[ParsedCFGEdge] = []

        # Compute reachability from ENTRY
        entry = next((b for b in current_blocks if b.node_type == "entry"), current_blocks[0])
        reachable: set[str] = set()
        stack = [entry.block_label]
        while stack:
            lbl = stack.pop()
            if lbl in reachable or lbl not in block_map:
                continue
            reachable.add(lbl)
            for s in block_map[lbl].succs:
                if s != "NULL" and s not in reachable:
                    stack.append(s)

        for blk in current_blocks:
            blk.is_reachable = blk.block_label in reachable
            if blk.terminator_text:
                blk.terminator_text = _resolve_cfg_expr(blk.terminator_text, stmt_lookup)
            for st in blk.statements:
                st["resolved"] = _resolve_cfg_expr(st["raw"], stmt_lookup)

            term = (blk.terminator_text or "").strip()
            valid_succs = [s for s in blk.succs if s != "NULL"]
            if term.startswith("if ") or "&&" in term or "||" in term or "?" in term:
                blk.node_type = "branch" if blk.node_type == "block" else blk.node_type
                cond = term[3:].strip() if term.startswith("if ") else term
                if len(blk.succs) >= 1 and blk.succs[0] != "NULL":
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=blk.succs[0],
                            edge_kind="true",
                            condition_text=cond,
                        )
                    )
                if len(blk.succs) >= 2 and blk.succs[1] != "NULL":
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=blk.succs[1],
                            edge_kind="false",
                            condition_text=f"!({cond})",
                        )
                    )
                for extra in blk.succs[2:]:
                    if extra != "NULL":
                        edges.append(
                            ParsedCFGEdge(
                                source_label=blk.block_label,
                                target_label=extra,
                                edge_kind="unconditional",
                            )
                        )
            elif term.startswith("switch "):
                blk.node_type = "switch"
                for target in valid_succs:
                    target_blk = block_map.get(target)
                    case_lbl = "switch_branch"
                    edge_kind = "case"
                    if target_blk and target_blk.statements:
                        first_case = target_blk.statements[0].get("case_label")
                        if first_case:
                            case_lbl = first_case
                            if first_case == "default:":
                                edge_kind = "default"
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=target,
                            edge_kind=edge_kind,
                            condition_text=case_lbl,
                        )
                    )
            elif term.startswith(("while ", "for ", "do ")):
                blk.node_type = "branch"
                if len(blk.succs) >= 1 and blk.succs[0] != "NULL":
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=blk.succs[0],
                            edge_kind="true",
                            condition_text=term,
                        )
                    )
                if len(blk.succs) >= 2 and blk.succs[1] != "NULL":
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=blk.succs[1],
                            edge_kind="false",
                            condition_text=f"!({term})",
                        )
                    )
            else:
                if any("return " in st["resolved"] or st["raw"].startswith("return ") for st in blk.statements):
                    if blk.node_type == "block":
                        blk.node_type = "return"
                for target in valid_succs:
                    edges.append(
                        ParsedCFGEdge(
                            source_label=blk.block_label,
                            target_label=target,
                            edge_kind="unconditional",
                        )
                    )

        # Extract short function name from signature
        sig_head = current_sig.split("(", 1)[0].strip()
        short_name = sig_head.split()[-1].lstrip("*&") if sig_head else "unknown"
        functions.append(
            ParsedFunctionCFG(
                function_uid="",
                function_name=short_name.split("::")[-1],
                qualified_name=short_name,
                blocks=current_blocks,
                edges=edges,
            )
        )
        current_sig = None
        current_blocks = []

    for line in raw_stderr.splitlines():
        if not line.strip():
            continue

        # Compiler diagnostics start with path/line or <stdin>:; CFG signatures don't have `:error:` / `:warning:`
        if line and not line[0].isspace():
            if ": error:" in line or ": warning:" in line or ": note:" in line or ": fatal error:" in line:
                continue
            if line.startswith(("In file included", " ", "^", "~", "|")) or line.endswith("generated."):
                continue
            # Function signature line preceding [B_n (ENTRY)]
            if "(" in line:
                _flush_function()
                current_sig = line.strip()
            continue

        m_blk = _BLOCK_RE.match(line)
        if m_blk:
            if current_block is not None:
                current_blocks.append(current_block)
            lbl = m_blk.group(1)
            tag = m_blk.group(2)
            ntype = "entry" if tag == "ENTRY" else ("exit" if tag == "EXIT" else "block")
            current_block = ParsedCFGBlock(block_label=lbl, node_type=ntype)
            pending_case_label = None
            continue

        if current_block is None:
            continue

        m_case = _CASE_RE.match(line)
        if m_case:
            pending_case_label = m_case.group(1)
            continue

        m_stmt = _STMT_RE.match(line)
        if m_stmt:
            idx_str, raw_stmt = m_stmt.group(1), m_stmt.group(2).strip()
            entry_dict = {"index": int(idx_str), "raw": raw_stmt, "resolved": raw_stmt}
            if pending_case_label:
                entry_dict["case_label"] = pending_case_label
                pending_case_label = None
            current_block.statements.append(entry_dict)
            continue

        m_term = _TERM_RE.match(line)
        if m_term:
            current_block.terminator_text = m_term.group(1).strip()
            continue

        m_preds = _PREDS_RE.match(line)
        if m_preds:
            current_block.preds = [tok for tok in m_preds.group(1).split() if tok]
            continue

        m_succs = _SUCCS_RE.match(line)
        if m_succs:
            current_block.succs = [tok for tok in m_succs.group(1).split() if tok]
            continue

    _flush_function()
    return functions
