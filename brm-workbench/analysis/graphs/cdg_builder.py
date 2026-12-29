"""Control Dependence Graph (CDG) via post-dominators on Clang CFG."""

from __future__ import annotations

from analysis.clang.models import ParsedFunctionCFG
from .models import ControlDependenceEdge


def build_cdg_for_function(cfg: ParsedFunctionCFG) -> list[ControlDependenceEdge]:
    """
    Compute control dependence edges from compiler-generated CFG blocks using
    reverse-CFG post-dominators and dominance frontier propagation.
    """
    if not cfg.blocks:
        return []

    block_map = {b.block_label: b for b in cfg.blocks}
    exit_lbl = next((b.block_label for b in cfg.blocks if b.node_type == "exit"), cfg.blocks[-1].block_label)
    reachable_labels = [b.block_label for b in cfg.blocks if b.is_reachable]
    if exit_lbl not in reachable_labels:
        reachable_labels.append(exit_lbl)

    all_set = set(reachable_labels)
    postdom: dict[str, set[str]] = {lbl: set(all_set) for lbl in reachable_labels}
    postdom[exit_lbl] = {exit_lbl}

    changed = True
    iters = 0
    while changed and iters < 60:
        changed = False
        iters += 1
        for lbl in reachable_labels:
            if lbl == exit_lbl:
                continue
            succs = [s for s in block_map[lbl].succs if s != "NULL" and s in postdom]
            if not succs:
                new_set = {lbl}
            else:
                inter = set.intersection(*(postdom[s] for s in succs))
                new_set = {lbl} | inter
            if new_set != postdom[lbl]:
                postdom[lbl] = new_set
                changed = True

    # Immediate post-dominator ipdom[n]
    ipdom: dict[str, str | None] = {exit_lbl: None}
    for lbl in reachable_labels:
        if lbl == exit_lbl:
            continue
        strict = postdom[lbl] - {lbl}
        imm = None
        for cand in strict:
            if all(cand in postdom[other] for other in strict if other != cand):
                imm = cand
                break
        ipdom[lbl] = imm

    cdg_edges: list[ControlDependenceEdge] = []
    seen: set[tuple[str, str, str]] = set()

    for edge in cfg.edges:
        src = edge.source_label
        dst = edge.target_label
        if src not in postdom or dst not in postdom:
            continue
        if src in postdom[dst]:
            continue
        # Walk up post-dominator tree from dst until reaching ipdom[src]
        stop = ipdom.get(src)
        curr: str | None = dst
        visited: set[str] = set()
        while curr and curr != stop and curr not in visited:
            visited.add(curr)
            if curr != exit_lbl:
                key = (src, curr, edge.edge_kind)
                if key not in seen:
                    seen.add(key)
                    cdg_edges.append(
                        ControlDependenceEdge(
                            function_uid=cfg.function_uid,
                            controller_block=src,
                            dependent_block=curr,
                            controller_line=block_map[src].terminator_line or block_map[src].end_line or block_map[src].start_line,
                            dependent_line=block_map[curr].terminator_line or block_map[curr].start_line,
                            branch_label=edge.edge_kind,
                        )
                    )
            curr = ipdom.get(curr)

    return cdg_edges
