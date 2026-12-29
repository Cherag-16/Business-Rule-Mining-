"""Integration tests for Phase 2 static analysis REST endpoints."""

from __future__ import annotations


def test_parse_and_query_ast_cfg_ddg_call_graph(isolated_client) -> None:  # type: ignore[no-untyped-def]
    cpp = """#include <string>
extern int externalCheck(int id);
int helperDiscount(int age) {
    if (age >= 65) return 15;
    return 0;
}
int calculatePremium(int id, int age, const std::string& plan) {
    int disc = helperDiscount(age);
    int ext = externalCheck(id);
    if (plan == "GOLD" && ext > 0) {
        return 100 - disc;
    }
    return 150;
}
"""
    up = isolated_client.post(
        "/api/source/upload",
        json={"project_name": "Insurance", "files": [{"relative_path": "premium.cpp", "content": cpp}]},
    )
    assert up.status_code == 201
    project_id = up.json()["project"]["id"]

    parse_resp = isolated_client.post("/api/analysis/parse", json={"project_id": project_id})
    assert parse_resp.status_code == 201
    run_data = parse_resp.json()
    assert run_data["status"] == "COMPLETED"
    run_id = run_data["id"]
    funcs = {f["name"]: f for f in run_data["functions"]}
    assert "helperDiscount" in funcs
    assert "calculatePremium" in funcs

    ast_resp = isolated_client.get(f"/api/analysis/ast?analysis_run_id={run_id}")
    assert ast_resp.status_code == 200
    assert len(ast_resp.json()) > 10

    cfg_resp = isolated_client.get(
        f"/api/analysis/cfg?analysis_run_id={run_id}&function_id={funcs['calculatePremium']['id']}"
    )
    assert cfg_resp.status_code == 200
    assert len(cfg_resp.json()["nodes"]) >= 4
    assert len(cfg_resp.json()["edges"]) >= 3

    ddg_resp = isolated_client.get(
        f"/api/analysis/ddg?analysis_run_id={run_id}&function_id={funcs['calculatePremium']['id']}"
    )
    assert ddg_resp.status_code == 200
    assert len(ddg_resp.json()["edges"]) >= 2

    cg_resp = isolated_client.get(f"/api/analysis/call-graph?analysis_run_id={run_id}")
    assert cg_resp.status_code == 200
    cg_nodes = {n["symbol_name"]: n for n in cg_resp.json()["nodes"]}
    assert cg_nodes["helperDiscount"]["is_external"] is False
    assert cg_nodes["externalCheck"]["is_external"] is True
