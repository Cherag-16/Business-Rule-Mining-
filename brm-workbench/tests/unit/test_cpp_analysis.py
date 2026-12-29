"""Unit tests for compiler-backed Clang C++17 AST, CFG, DDG, CDG, and Call Graph analysis."""

from __future__ import annotations

import sys
from pathlib import Path

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang import ClangCpp17Analyzer  # noqa: E402
from analysis.graphs import build_call_graph, build_cdg_for_function, build_ddg_for_function  # noqa: E402


def _analyze(tmp_path: Path, files: dict[str, str]):
    analyzer = ClangCpp17Analyzer()
    return analyzer.analyze_project(project_root=tmp_path, files=files)


def test_simple_if_else_and_compound_conditions(tmp_path: Path) -> None:
    code = """bool approveLoan(int creditScore, double annualIncome) {
    if (creditScore >= 700 && annualIncome > 50000) {
        return true;
    }
    return false;
}
"""
    res = _analyze(tmp_path, {"loan.cpp": code})
    assert res.has_errors is False
    assert len(res.functions) == 1
    fn = res.functions[0]
    assert fn.name == "approveLoan"
    assert [p.name for p in fn.parameters] == ["creditScore", "annualIncome"]

    cfg = res.cfgs[fn.uid]
    assert any(b.node_type == "entry" for b in cfg.blocks)
    assert any(b.node_type == "exit" for b in cfg.blocks)
    assert any(e.edge_kind == "true" for e in cfg.edges)
    assert any(e.edge_kind == "false" for e in cfg.edges)

    fn_ast = [n for n in res.ast_nodes if getattr(n, "function_uid", None) == fn.uid]
    assert any(n.kind == "IfStmt" for n in fn_ast)
    assert any(n.kind == "BinaryOperator" and n.operator_code == ">=" for n in fn_ast)
    assert any(n.kind == "BinaryOperator" and n.operator_code == "&&" for n in fn_ast)


def test_nested_conditions_and_switch_case_and_cdg(tmp_path: Path) -> None:
    code = """int computeFee(int tier, int balance, bool vip) {
    int fee = 25;
    switch (tier) {
        case 1:
            fee = 0;
            break;
        case 2:
            if (balance >= 10000 || vip) {
                fee = 5;
            } else {
                fee = 15;
            }
            break;
        default:
            fee = 30;
            break;
    }
    return fee;
}
"""
    res = _analyze(tmp_path, {"fees.cpp": code})
    assert res.has_errors is False
    fn = res.functions[0]
    cfg = res.cfgs[fn.uid]
    assert any(b.node_type == "switch" for b in cfg.blocks)
    assert any(e.edge_kind in ("case", "default") for e in cfg.edges)

    cdg = build_cdg_for_function(cfg)
    assert len(cdg) >= 2


def test_derived_variable_ddg_and_return_based_decisions(tmp_path: Path) -> None:
    code = """bool qualifyBonus(int baseSales, int returnsCount) {
    int netSales = baseSales - returnsCount;
    int bonusTier = netSales * 2;
    if (bonusTier >= 200) {
        return true;
    }
    return bonusTier >= 150;
}
"""
    res = _analyze(tmp_path, {"bonus.cpp": code})
    assert res.has_errors is False
    fn = res.functions[0]
    fn_ast = [n for n in res.ast_nodes if getattr(n, "function_uid", None) == fn.uid]
    d_nodes, d_edges = build_ddg_for_function(fn, res.cfgs[fn.uid], fn_ast)
    edge_vars = {e.variable_name for e in d_edges}
    assert {"baseSales", "returnsCount", "netSales", "bonusTier"}.issubset(edge_vars)
    assert any(n.kind == "return" for n in d_nodes)


def test_cross_function_multiple_files_and_unresolved_external_calls(tmp_path: Path) -> None:
    header = """#pragma once
int adjustRisk(int score, bool flagged);
"""
    impl = """#include "risk.hpp"
extern int externalAuditScore(int accountId);

int adjustRisk(int score, bool flagged) {
    if (flagged) {
        return score - 100;
    }
    return score;
}

bool authorizeTransfer(int accountId, int score, bool flagged, double amount) {
    int adjusted = adjustRisk(score, flagged);
    int audit = externalAuditScore(accountId);
    if (adjusted >= 650 && audit > 0 && amount <= 25000.0) {
        return true;
    }
    return false;
}
"""
    res = _analyze(tmp_path, {"risk.hpp": header, "transfer.cpp": impl})
    assert res.has_errors is False
    fn_names = {f.name for f in res.functions if f.has_body}
    assert {"adjustRisk", "authorizeTransfer"}.issubset(fn_names)

    cg_nodes, cg_edges = build_call_graph(res.functions, res.call_sites)
    by_name = {n.symbol_name: n for n in cg_nodes}
    assert by_name["adjustRisk"].is_external is False
    assert by_name["adjustRisk"].resolution_status == "resolved"
    assert by_name["externalAuditScore"].is_external is True
    assert by_name["externalAuditScore"].resolution_status == "unresolved"
    assert len(cg_edges) >= 2


def test_syntax_errors_report_compiler_diagnostics(tmp_path: Path) -> None:
    bad_code = """bool brokenRule(int x) {
    if (x >= 10 {
        return unknownSymbol > 5;
    }
    return false;
}
"""
    res = _analyze(tmp_path, {"broken.cpp": bad_code})
    assert res.has_errors is True
    assert any(d.severity in ("error", "fatal error") for d in res.diagnostics)
