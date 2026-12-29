"""End-to-end verification of the canonical approveLoan demonstration scenario (Section 8)."""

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
from app.services.analysis_service import AnalysisService  # noqa: E402
from app.services.rule_service import RuleExtractionService  # noqa: E402
from app.services.slicing_service import SlicingService  # noqa: E402
from app.services.validator import DeterministicRuleValidator  # noqa: E402
from app.services.workspace_service import WorkspaceService  # noqa: E402


@pytest.mark.asyncio
async def test_canonical_approve_loan_18_step_pipeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "demo_e2e.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    engine = reset_engine_for_tests(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    db = get_session_factory()()

    try:
        settings = get_settings()
        cpp = (
            "bool approveLoan(int creditScore, double annualIncome) {\n"
            "    if (creditScore >= 700 && annualIncome > 50000) {\n"
            "        return true;\n"
            "    }\n"
            "    return false;\n"
            "}\n"
        )
        # Steps 1-10: Upload, Parse C++17, AST, CFG, DDG, Candidate, Slice, Evidence S1..S2
        proj, files = WorkspaceService(db, settings).ingest_source_files(
            project_id=None,
            project_name="Canonical Loan Demo",
            description="",
            files=[("loan.cpp", cpp)],
        )
        ar = AnalysisService(db, settings).run_analysis(project_id=proj.id)
        assert ar.status == "COMPLETED"
        cands, evs = SlicingService(db).detect_and_build_evidence(ar.id)
        assert len(cands) == 1
        assert len(evs) == 1
        ev = evs[0]
        assert ev.condition_text == "creditScore >= 700 && annualIncome > 50000"
        assert ev.action_text == "return true;"
        assert set(["creditScore", "annualIncome"]).issubset(set(ev.dependencies_json))
        assert [i["id"] for i in ev.payload_json["relevant_slice"]] == ["S1", "S2"]

        # Steps 11-16: Execute Hybrid model call + parse + validate operators & constants
        def _hybrid_handler(req: httpx.Request) -> httpx.Response:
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
                                                        "rule_id": "BRM-DEMO-R1",
                                                        "natural_language_rule": (
                                                            "A loan is approved when the applicant's credit score "
                                                            "is at least 700 and annual income exceeds 50000."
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
                    "usageMetadata": {"promptTokenCount": 95, "candidatesTokenCount": 42},
                },
            )

        provider = GeminiProvider(
            model_id="gemini-2.5-flash",
            api_key="test-key",
            transport=httpx.MockTransport(_hybrid_handler),
        )
        # Exercise RuleExtractionService with live-format transport via monkeypatching build_llm_provider
        import app.services.rule_service as rs_mod

        monkeypatch.setattr(rs_mod, "build_llm_provider", lambda *a, **kw: provider)
        exp, preds, status_str = await RuleExtractionService(db, settings).extract_for_analysis_run(
            analysis_run_id=ar.id,
            mode="hybrid",
            execution_mode="research",
            provider_name="gemini",
            model_id="gemini-2.5-flash",
        )
        assert status_str == "success"
        assert exp.state == "EVALUATED"
        assert len(preds) == 1
        pred = preds[0]
        vr = RuleExtractionService(db, settings).validate_rule_by_id(pred.id)
        assert vr.cc_pass is True
        assert vr.ac_pass is True
        assert vr.kc_pass is True
        assert vr.evidence_pass is True
        assert vr.span_pass is True
        assert vr.us_pass is True
        assert vr.is_traceable is True
        assert vr.classification == "UNANNOTATED_VERIFIED"

        # Verify validator rejects >= mutated to > on the same evidence
        pred.normalized_condition = "creditScore > 700 && annualIncome > 50000"
        mutated_outcome = DeterministicRuleValidator().validate_project_prediction(
            pred, ev, ev.items, {"loan.cpp": 6}
        )
        assert mutated_outcome.kc_pass is False
        assert mutated_outcome.classification == "UNANNOTATED_FAILED"
    finally:
        db.close()
        get_settings.cache_clear()
