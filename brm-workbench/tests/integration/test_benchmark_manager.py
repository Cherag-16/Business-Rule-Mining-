"""Integration tests for Benchmark Explorer, 5-point validation, and frozen immutability."""

from __future__ import annotations


def test_dev_fixtures_import_validation_and_immutability(isolated_client) -> None:  # type: ignore[no-untyped-def]
    list_resp = isolated_client.get("/api/benchmarks?ensure_dev_fixtures=true")
    assert list_resp.status_code == 200
    versions = list_resp.json()
    dev = next(v for v in versions if v["version"] == "DEV-FIXTURES-v0.1")
    assert dev["is_official_benchmark"] is False
    assert dev["dataset_kind"] == "development_fixture"
    assert dev["is_frozen"] is True
    assert dev["validation_status"] == "PASSED"
    assert dev["total_cases"] == 8
    assert dev["total_rules"] == 11

    # Frozen benchmark cannot be mutated or re-imported under same version
    reimport = isolated_client.post(
        "/api/benchmarks/import",
        json={
            "version": "DEV-FIXTURES-v0.1",
            "name": "Tampered",
            "cases": [
                {
                    "case_code": "C1",
                    "title": "T",
                    "tier": "Simple",
                    "domain": "Banking",
                    "file_name": "t.cpp",
                    "source_code": "bool f(int x){ return x > 1; }",
                    "ground_truth_rules": [
                        {
                            "rule_code": "R1",
                            "rule_statement": "x > 1",
                            "rule_type": "Constraint",
                            "normalized_condition": "x > 1",
                            "normalized_action": "return true;",
                            "source_file": "t.cpp",
                            "start_line": 1,
                            "end_line": 1,
                        }
                    ],
                }
            ],
        },
    )
    assert reimport.status_code == 409

    # Tier / domain / rule_type filtering works
    nested_cases = isolated_client.get("/api/benchmarks/DEV-FIXTURES-v0.1/cases?tier=Nested")
    assert nested_cases.status_code == 200
    assert len(nested_cases.json()) == 2


def test_benchmark_validator_catches_comment_leak_and_bad_span(isolated_client) -> None:  # type: ignore[no-untyped-def]
    bad = isolated_client.post(
        "/api/benchmarks/import",
        json={
            "version": "CUSTOM-BAD-v1",
            "name": "Bad Custom Corpus",
            "dataset_kind": "custom",
            "freeze": False,
            "cases": [
                {
                    "case_code": "BAD-01",
                    "title": "Leaky comment",
                    "tier": "Simple",
                    "domain": "Banking",
                    "file_name": "bad.cpp",
                    "source_code": "// RULE: Behavioral creditScore >= 700\nbool f(int creditScore){ if(creditScore>=700) return true; return false; }\n",
                    "ground_truth_rules": [
                        {
                            "rule_code": "BAD-R1",
                            "rule_statement": "Approve when creditScore >= 700",
                            "rule_type": "Behavioral",
                            "normalized_condition": "creditScore >= 700",
                            "normalized_action": "return true;",
                            "constants": ["700", "9999"],
                            "source_file": "bad.cpp",
                            "start_line": 2,
                            "end_line": 99,
                        }
                    ],
                }
            ],
        },
    )
    assert bad.status_code == 201
    bv = bad.json()
    assert bv["validation_status"] == "FAILED"
    rep = bv["validation_report_json"]
    assert len(rep["comment_leaks"]) >= 1
    assert len(rep["span_failures"]) >= 1
