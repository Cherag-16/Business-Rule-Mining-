"""Unit and integration tests for Metrics Aggregation, Paired Statistics, Error Taxonomy, IAA, and PDF Reports."""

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
from app.services.evaluation_service import EvaluationService  # noqa: E402
from app.services.experiment_runner import ExperimentRunnerService, compute_metrics_summary  # noqa: E402
from app.services.report_service import ReportService  # noqa: E402


def test_zero_denominator_returns_unavailable_none() -> None:
    res = compute_metrics_summary(
        tp=0, fp=0, fn=0, total_predictions=0, total_ground_truth=0,
        supported_count=0, unsupported_count=0, correct_class_count=0,
        evaluated_class_count=0, line_crs=[], token_crs=[], latencies=[],
        total_tokens=0, total_cost=None,
    )
    assert res["precision"] is None
    assert res["recall"] is None
    assert res["f1"] is None
    assert res["traceability"] is None
    assert res["token_efficiency"] is None


@pytest.mark.asyncio
async def test_aggregation_excludes_invalid_and_superseded_plus_iaa_and_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "metrics_eval.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    engine = reset_engine_for_tests(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    db = get_session_factory()()

    try:
        settings = get_settings()
        bv = BenchmarkService(db, settings).import_dev_fixtures_if_missing()
        runner = ExperimentRunnerService(db, settings)

        # 1. Valid static_only run on DEV-FIXTURES-v0.1
        e_static = runner.create_experiment(
            name="Static Baseline",
            benchmark_version=bv.version,
            mode="static_only",
            ablation_code=None,
            execution_mode="research",
            provider=None,
            model_id=None,
        )
        e_static = await runner.execute_experiment(e_static.id)
        assert e_static.state == "VALID"

        # 2. Simulated dev run (becomes INVALID and must be excluded from scientific aggregation)
        e_sim = runner.create_experiment(
            name="Dev Sim Hybrid",
            benchmark_version=bv.version,
            mode="hybrid",
            ablation_code=None,
            execution_mode="development",
            provider="dev_simulator",
            model_id="dev-simulator-v1",
        )
        e_sim = await runner.execute_experiment(e_sim.id)
        assert e_sim.state == "INVALID"

        # 3. Valid live Hybrid run via MockTransport covering first 2 cases? No: full 8 cases so it becomes VALID!
        def _live_handler(req: httpx.Request) -> httpx.Response:
            if req.method == "GET":
                return httpx.Response(200, json={"name": "models/gemini-2.5-flash"})
            body = json.loads(req.content.decode("utf-8"))
            user_txt = body["contents"][0]["parts"][0]["text"]
            # Extract condition/action from supplied evidence JSON inside prompt
            marker = "EVIDENCE_PACKAGE_JSON:\n"
            ev_json = json.loads(user_txt.split(marker, 1)[1])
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
                                                        "rule_id": ev_json["rule_candidate"],
                                                        "natural_language_rule": f"Rule when {ev_json['condition']} then {ev_json['action']}",
                                                        "rule_type": "Behavioral",
                                                        "condition": ev_json.get("effective_path_condition") or ev_json["condition"],
                                                        "action": ev_json["action"],
                                                        "constants": [],
                                                        "source_file": ev_json["file"],
                                                        "start_line": ev_json["lines"][0],
                                                        "end_line": ev_json["lines"][1],
                                                        "evidence_ids": ev_json.get("evidence_ids", []),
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
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 40},
                },
            )

        live_p = GeminiProvider(model_id="gemini-2.5-flash", api_key="k", transport=httpx.MockTransport(_live_handler))
        e_hyb = runner.create_experiment(
            name="Valid Hybrid Run",
            benchmark_version=bv.version,
            mode="hybrid",
            ablation_code=None,
            execution_mode="research",
            provider="gemini",
            model_id="gemini-2.5-flash",
        )
        e_hyb = await runner.execute_experiment(e_hyb.id, override_provider=live_p)
        assert e_hyb.state == "VALID"

        eval_svc = EvaluationService(db)
        agg = eval_svc.get_valid_aggregated_metrics(benchmark_version=bv.version)
        valid_ids = {r["experiment_id"] for r in agg["valid_runs"]}
        assert e_static.id in valid_ids
        assert e_hyb.id in valid_ids
        assert e_sim.id not in valid_ids
        assert agg["excluded_runs_count"] == 1

        # Paired statistical comparison between two VALID runs
        stats_res = eval_svc.compare_paired_experiments(e_hyb.id, e_static.id)
        assert stats_res["available"] is True
        assert stats_res["n_paired_cases"] == 8
        assert "wilcoxon" in stats_res and "mcnemar" in stats_res

        # Error analysis works
        errs = eval_svc.get_error_analysis(experiment_id=e_static.id)
        assert len(errs["taxonomy"]) == 9
        assert len(errs["items"]) >= 1

        # IAA requires >= 2 independent annotators
        iaa_empty = eval_svc.compute_iaa(e_hyb.id)
        assert iaa_empty["available"] is False

        from sqlalchemy import select
        from app.db.models import Prediction
        first_pred = db.scalars(select(Prediction).where(Prediction.experiment_id == e_hyb.id)).first()
        assert first_pred is not None
        eval_svc.add_annotation(
            experiment_id=e_hyb.id, prediction_id=first_pred.id, ground_truth_rule_id=None,
            annotator_id="annotator_A", annotation_version="v1",
            semantic_correctness=3, source_support=3, rule_type_accuracy=3,
            source_location_accuracy=3, readability=3, assigned_rule_type="Behavioral", notes="ok",
        )
        eval_svc.add_annotation(
            experiment_id=e_hyb.id, prediction_id=first_pred.id, ground_truth_rule_id=None,
            annotator_id="annotator_B", annotation_version="v1",
            semantic_correctness=3, source_support=3, rule_type_accuracy=2,
            source_location_accuracy=3, readability=3, assigned_rule_type="Behavioral", notes="ok",
        )
        iaa_ready = eval_svc.compute_iaa(e_hyb.id)
        assert iaa_ready["available"] is True
        assert iaa_ready["overlapping_items"] == 1

        # Reproducibility exports (Manifest, CSV, LaTeX, PDF)
        rep_svc = ReportService(db)
        manifest = rep_svc.build_experiment_manifest(e_hyb.id)
        assert manifest["experiment"]["state"] == "VALID"
        csv_txt = rep_svc.export_case_results_csv(e_hyb.id)
        assert "DEV-CASE-001" in csv_txt
        tex = rep_svc.export_latex_comparison_table(bv.version)
        assert "\\begin{table}" in tex and "Hybrid" in tex
        pdf_bytes = rep_svc.generate_evidence_pdf(bv.version)
        assert pdf_bytes.startswith(b"%PDF") and len(pdf_bytes) > 1000
    finally:
        db.close()
        get_settings.cache_clear()
