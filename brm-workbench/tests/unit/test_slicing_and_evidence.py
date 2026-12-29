"""Unit & API tests for Phase 3 decision detection, backward slicing, path conditions, and evidence."""

from __future__ import annotations

import sys
from pathlib import Path

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang import ClangCpp17Analyzer  # noqa: E402
from analysis.graphs import build_call_graph, build_cdg_for_function, build_ddg_for_function  # noqa: E402
from analysis.slicing import build_evidence_package, compute_backward_slice, detect_candidates  # noqa: E402


def test_canonical_approve_loan_candidates_slice_and_evidence(tmp_path: Path) -> None:
    code = """bool approveLoan(int creditScore, double annualIncome) {
    if (creditScore >= 700 && annualIncome > 50000) {
        return true;
    }
    return false;
}
"""
    res = ClangCpp17Analyzer().analyze_project(tmp_path, {"loan.cpp": code})
    fn = res.functions[0]
    fn_ast = [n for n in res.ast_nodes if getattr(n, "function_uid", None) == fn.uid]
    dn, de = build_ddg_for_function(fn, res.cfgs[fn.uid], fn_ast)
    cdg = build_cdg_for_function(res.cfgs[fn.uid])
    cgn, cge = build_call_graph(res.functions, res.call_sites)

    cands = detect_candidates(res.functions, res.ast_nodes, res.cfgs, res.source_lines_by_file)
    assert len(cands) == 1
    c = cands[0]
    assert c.condition_text == "creditScore >= 700 && annualIncome > 50000"
    assert c.action_text == "return true;"
    assert ">=" in c.operators and "&&" in c.operators and ">" in c.operators
    assert "700" in c.constants and "50000" in c.constants

    sl = compute_backward_slice(
        res.functions, res.ast_nodes, res.cfgs, dn, de, cdg, cgn, cge, res.source_lines_by_file,
        function_uid=fn.uid, criterion_line=c.action_start_line, candidate=c,
    )
    assert sl.effective_path_condition == "creditScore >= 700 && annualIncome > 50000"
    assert 0.0 <= sl.line_context_reduction <= 1.0
    assert 0.0 <= sl.token_context_reduction <= 1.0
    assert "approximation" in sl.approximation_note.lower()

    ev = build_evidence_package(c, sl, cgn, cge, res.source_lines_by_file)
    assert [it.evidence_id for it in ev.items] == ["S1", "S2"]
    assert ev.items[0].start_line == 2
    assert "creditScore >= 700" in ev.items[0].content
    assert ev.items[1].start_line == 3
    assert "return true;" in ev.items[1].content
    assert len(ev.source_hash) == 64


def test_nested_and_cross_function_slicing_and_context_reduction(tmp_path: Path) -> None:
    code = """int computeAdjustedScore(int rawScore, bool penaltyFlag) {
    int score = rawScore;
    if (penaltyFlag) {
        score -= 80;
    }
    return score;
}

bool approveMortgage(int rawScore, bool penaltyFlag, double dti, bool verified, int unusedAuditTag) {
    int logBanner = unusedAuditTag + 1;
    int helperNote = logBanner * 3;
    int finalScore = computeAdjustedScore(rawScore, penaltyFlag);
    if (!verified) {
        return false;
    }
    if (finalScore >= 720) {
        if (dti <= 0.36) {
            return true;
        }
    }
    return false;
}
"""
    res = ClangCpp17Analyzer().analyze_project(tmp_path, {"mortgage.cpp": code})
    all_dn, all_de, all_cdg = [], [], []
    for fn in res.functions:
        if not fn.has_body:
            continue
        fn_ast = [n for n in res.ast_nodes if getattr(n, "function_uid", None) == fn.uid]
        dn, de = build_ddg_for_function(fn, res.cfgs.get(fn.uid), fn_ast)
        all_dn.extend(dn)
        all_de.extend(de)
        if fn.uid in res.cfgs:
            all_cdg.extend(build_cdg_for_function(res.cfgs[fn.uid]))
    cgn, cge = build_call_graph(res.functions, res.call_sites)

    cands = detect_candidates(res.functions, res.ast_nodes, res.cfgs, res.source_lines_by_file)
    dti_cand = next(c for c in cands if "dti <= 0.36" in c.condition_text)
    sl = compute_backward_slice(
        res.functions, res.ast_nodes, res.cfgs, all_dn, all_de, all_cdg, cgn, cge, res.source_lines_by_file,
        function_uid=dti_cand.function_uid, criterion_line=dti_cand.action_start_line, candidate=dti_cand,
    )
    # Effective path condition must include early-return negation, outer guard, and inner guard
    assert "!(!verified)" in sl.effective_path_condition or "verified" in sl.effective_path_condition
    assert "finalScore >= 720" in sl.effective_path_condition
    assert "dti <= 0.36" in sl.effective_path_condition
    # Backward slice pulls in finalScore def + interprocedural computeAdjustedScore, excludes unused logBanner/helperNote
    assert "computeAdjustedScore" in sl.slice_code
    assert "logBanner" not in sl.slice_code
    assert "helperNote" not in sl.slice_code
    assert sl.line_context_reduction > 0.0
    assert sl.token_context_reduction > 0.0


def test_slicing_api_end_to_end(isolated_client) -> None:  # type: ignore[no-untyped-def]
    cpp = """bool approveLoan(int creditScore, double annualIncome) {
    if (creditScore >= 700 && annualIncome > 50000) {
        return true;
    }
    return false;
}
"""
    up = isolated_client.post(
        "/api/source/upload",
        json={"project_name": "Loan", "files": [{"relative_path": "loan.cpp", "content": cpp}]},
    )
    pid = up.json()["project"]["id"]
    parse = isolated_client.post("/api/analysis/parse", json={"project_id": pid})
    run_id = parse.json()["id"]

    cands_resp = isolated_client.get(f"/api/candidates?analysis_run_id={run_id}")
    assert cands_resp.status_code == 200
    cands = cands_resp.json()
    assert len(cands) == 1
    assert cands[0]["condition_text"] == "creditScore >= 700 && annualIncome > 50000"

    evs_resp = isolated_client.get(f"/api/evidence?analysis_run_id={run_id}")
    assert evs_resp.status_code == 200
    evs = evs_resp.json()
    assert len(evs) == 1
    assert [i["evidence_id"] for i in evs[0]["items"]] == ["S1", "S2"]

    ev_one = isolated_client.get(f"/api/evidence/{evs[0]['id']}")
    assert ev_one.status_code == 200

    custom_slice = isolated_client.post(
        "/api/slicing/compute",
        json={"analysis_run_id": run_id, "criterion_line": 3, "criterion_variable": "creditScore"},
    )
    assert custom_slice.status_code == 201
    assert "creditScore >= 700" in custom_slice.json()["effective_path_condition"]
