"""Integration tests verifying the strict Research Execution State Machine & VALID gates (Section 7)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = WORKBENCH_ROOT / "services" / "api"
for p in (str(WORKBENCH_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import get_settings  # noqa: E402
from app.db.session import Base, get_session_factory, reset_engine_for_tests  # noqa: E402
from app.llm import GeminiProvider  # noqa: E402
from app.services.benchmark_service import BenchmarkService  # noqa: E402
from app.services.experiment_runner import ExperimentRunnerService  # noqa: E402


def _setup_single_case_benchmark(db, version: str = "TEST-BENCH-v1") -> None:
    svc = BenchmarkService(db, get_settings())
    from app.schemas.benchmark import BenchmarkImportRequest

    req = BenchmarkImportRequest.model_validate(
        {
            "version": version,
            "name": "Test Single Case Benchmark",
            "dataset_kind": "custom",
            "freeze": True,
            "cases": [
                {
                    "case_code": "CASE-01",
                    "title": "Loan Approval",
                    "tier": "Compound",
                    "domain": "Banking",
                    "file_name": "loan.cpp",
                    "source_code": (
                        "bool approveLoan(int creditScore, double annualIncome) {\n"
                        "    if (creditScore >= 700 && annualIncome > 50000) {\n"
                        "        return true;\n"
                        "    }\n"
                        "    return false;\n"
                        "}\n"
                    ),
                    "ground_truth_rules": [
                        {
                            "rule_code": "CASE-01-R1",
                            "rule_statement": "A loan is approved when creditScore >= 700 and annualIncome > 50000.",
                            "rule_type": "Behavioral",
                            "normalized_condition": "creditScore >= 700 && annualIncome > 50000",
                            "normalized_action": "return true;",
                            "constants": ["700", "50000"],
                            "source_file": "loan.cpp",
                            "start_line": 2,
                            "end_line": 3,
                        }
                    ],
                }
            ],
        }
    )
    svc.import_benchmark(req)


@pytest.mark.asyncio
async def test_complete_live_hybrid_run_becomes_valid_and_superseded_excluded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "exp_integrity.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    engine = reset_engine_for_tests(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    db = get_session_factory()()

    try:
        settings = get_settings()
        _setup_single_case_benchmark(db)

        def _handler(req: httpx.Request) -> httpx.Response:
            if req.method == "GET":
                return httpx.Response(200, json={"name": "models/gemini-2.5-flash"})
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "rules": [
                                                    {
                                                        "rule_id": "R1",
                                                        "natural_language_rule": (
                                                            "Approve loan when creditScore >= 700 "
                                                            "and annualIncome > 50000."
                                                        ),
                                                        "rule_type": "Behavioral",
                                                        "condition": "creditScore >= 700 && annualIncome > 50000",
                                                        "action": "return true;",
                                                        "constants": ["700", "50000"],
                                                        "source_file": "loan.cpp",
                                                        "start_line": 2,
                                                        "end_line": 3,
                                                        "evidence_ids": ["S1", "S2"],
                                                        "unsupported_assumptions": [],
                                                        "insufficient_evidence": False,
                                                    }
                                                ]
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 55},
                },
            )

        live_provider = GeminiProvider(
            model_id="gemini-2.5-flash",
            api_key="live-test-key",
            transport=httpx.MockTransport(_handler),
        )

        runner = ExperimentRunnerService(db, settings)
        exp = runner.create_experiment(
            name="Valid Live Hybrid",
            benchmark_version="TEST-BENCH-v1",
            mode="hybrid",
            ablation_code=None,
            execution_mode="research",
            provider="gemini",
            model_id="gemini-2.5-flash",
        )
        finished = await runner.execute_experiment(exp.id, override_provider=live_provider)
        assert finished.state == "VALID"
        assert finished.expected_calls == 1
        assert finished.successful_live_calls == 1
        assert finished.failed_calls == 0
        assert finished.simulated_calls == 0

        # Failed live call marks run INVALID (and does NOT manufacture predictions)
        def _fail_handler(req: httpx.Request) -> httpx.Response:
            if req.method == "GET":
                return httpx.Response(200, json={"name": "models/gemini-2.5-flash"})
            raise httpx.ReadTimeout("timeout")

        fail_provider = GeminiProvider(
            model_id="gemini-2.5-flash",
            api_key="live-test-key",
            transport=httpx.MockTransport(_fail_handler),
        )
        exp_fail = runner.create_experiment(
            name="Failed Live Hybrid",
            benchmark_version="TEST-BENCH-v1",
            mode="hybrid",
            ablation_code=None,
            execution_mode="research",
            provider="gemini",
            model_id="gemini-2.5-flash",
        )
        failed_run = await runner.execute_experiment(exp_fail.id, override_provider=fail_provider)
        assert failed_run.state == "INVALID"
        assert failed_run.failed_calls == 1
        assert failed_run.successful_live_calls == 0

        # Development simulator cannot become VALID
        exp_sim = runner.create_experiment(
            name="Dev Simulator Run",
            benchmark_version="TEST-BENCH-v1",
            mode="hybrid",
            ablation_code=None,
            execution_mode="development",
            provider="dev_simulator",
            model_id="dev-simulator-v1",
        )
        sim_run = await runner.execute_experiment(exp_sim.id)
        assert sim_run.state == "INVALID"
        assert sim_run.simulated_calls == 1

        # Supersede works cleanly
        sup = runner.supersede_experiment(finished.id)
        assert sup.state == "SUPERSEDED"
    finally:
        db.close()
        get_settings.cache_clear()
