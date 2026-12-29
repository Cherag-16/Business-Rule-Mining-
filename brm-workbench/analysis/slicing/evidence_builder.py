"""Deterministic Evidence Constructor producing stable S1..Sn evidence packages."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from analysis.graphs.models import CallGraphEdgeData, CallGraphNodeData
from .models import EvidenceItemData, EvidencePackageData, ProgramSliceData, RuleCandidateData


def build_evidence_package(
    candidate: RuleCandidateData,
    program_slice: ProgramSliceData,
    cg_nodes: list[CallGraphNodeData],
    cg_edges: list[CallGraphEdgeData],
    source_lines_by_file: dict[str, list[str]],
    package_index: int = 1,
) -> EvidencePackageData:
    """
    Construct a deterministic, source-grounded EvidencePackage with stable IDs S1..Sn
    resolving 1:1 to exact source spans (Paper Section V.D & VIII.J).
    """
    cg_node_by_uid = {n.uid: n for n in cg_nodes}
    cg_node_by_fn = {n.function_uid: n for n in cg_nodes if n.function_uid}

    # Build stable evidence items S1..Sn from slice lines
    items: list[EvidenceItemData] = []
    evidence_ids: list[str] = []

    # Exclude pure function header unless needed? Wait: keep predicates, actions, defs, guards, callee_slice!
    # Keep concise source-grounded lines (signature included only if it introduces parameters used in slice)
    relevant_items = [
        it
        for it in program_slice.included_lines
        if it.get("role") not in ("function_signature", "callee_signature")
    ]
    if not relevant_items:
        relevant_items = list(program_slice.included_lines)

    for idx, line_obj in enumerate(relevant_items, start=1):
        ev_id = f"S{idx}"
        fpath = str(line_obj["file"])
        ln = int(line_obj["line"])
        content = str(line_obj["content"])
        raw_lines = source_lines_by_file.get(fpath, [])
        exact_line = raw_lines[ln - 1] if 0 < ln <= len(raw_lines) else content
        end_col = max(1, len(exact_line.rstrip()))

        items.append(
            EvidenceItemData(
                evidence_id=ev_id,
                source_file=fpath,
                start_line=ln,
                end_line=ln,
                start_col=1,
                end_col=end_col,
                content=exact_line.strip(),
                role=str(line_obj.get("role", "slice_line")),
            )
        )
        evidence_ids.append(ev_id)

    # Call relationships inside this function
    call_rels: list[dict[str, Any]] = []
    caller_node = cg_node_by_fn.get(candidate.function_uid)
    if caller_node:
        for edge in cg_edges:
            if edge.caller_node_uid == caller_node.uid:
                callee = cg_node_by_uid.get(edge.callee_node_uid)
                if callee:
                    call_rels.append(
                        {
                            "caller": caller_node.qualified_name,
                            "callee": callee.qualified_name,
                            "call_line": edge.call_line,
                            "is_external": callee.is_external,
                            "resolution_status": callee.resolution_status,
                        }
                    )

    slice_text_for_hash = "\n".join(f"{it.source_file}:{it.start_line}:{it.content}" for it in items)
    source_hash = hashlib.sha256(slice_text_for_hash.encode("utf-8")).hexdigest()

    dependencies = list(candidate.variables)
    for dep in program_slice.dependency_edges:
        lbl = str(dep.get("label", ""))
        if dep.get("type") == "data_dep" and lbl and lbl not in dependencies:
            dependencies.append(lbl)

    payload = {
        "rule_candidate": candidate.candidate_code,
        "condition": candidate.condition_text,
        "effective_path_condition": program_slice.effective_path_condition or candidate.condition_text,
        "action": candidate.action_text,
        "function": candidate.function_name,
        "file": candidate.source_file,
        "lines": [candidate.start_line, candidate.end_line],
        "dependencies": dependencies,
        "call_relationships": call_rels,
        "relevant_slice": [
            {
                "id": it.evidence_id,
                "file": it.source_file,
                "line": it.start_line,
                "role": it.role,
                "code": it.content,
            }
            for it in items
        ],
        "evidence_ids": evidence_ids,
        "source_hash": source_hash,
    }

    return EvidencePackageData(
        uid=str(uuid.uuid4()),
        candidate_uid=candidate.uid,
        slice_uid=program_slice.uid,
        package_code=f"EV-{package_index:03d}",
        function_name=candidate.function_name,
        file_path=candidate.source_file,
        start_line=candidate.start_line,
        end_line=candidate.end_line,
        condition_text=candidate.condition_text,
        action_text=candidate.action_text,
        dependencies=dependencies,
        call_relationships=call_rels,
        items=items,
        payload=payload,
        source_hash=source_hash,
    )
