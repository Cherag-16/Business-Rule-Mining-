"""
Bootstrap script that initializes SQLite, runs DEV-FIXTURES-v0.1 Static-only baseline,
verifies the canonical approveLoan end-to-end demonstration, and writes the real PDF
Research Implementation Evidence Report to artifacts/.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys

WORKBENCH_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = WORKBENCH_ROOT / "services" / "api"
for p in (str(WORKBENCH_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import get_settings  # noqa: E402
from app.db.session import Base, get_engine, get_session_factory  # noqa: E402
from app.services.analysis_service import AnalysisService  # noqa: E402
from app.services.benchmark_service import BenchmarkService  # noqa: E402
from app.services.evaluation_service import EvaluationService  # noqa: E402
from app.services.experiment_runner import ExperimentRunnerService  # noqa: E402
from app.services.report_service import ReportService  # noqa: E402
from app.services.slicing_service import SlicingService  # noqa: E402
from app.services.workspace_service import WorkspaceService  # noqa: E402


async def main() -> None:
    settings = get_settings()
    Base.metadata.create_all(bind=get_engine())
    db = get_session_factory()()
    try:
        # 1. Ensure DEV-FIXTURES-v0.1 is loaded & validated
        bench_svc = BenchmarkService(db, settings)
        bv = bench_svc.import_dev_fixtures_if_missing()
        print(f"Benchmark: {bv.version} | status={bv.validation_status} | cases={bv.total_cases} | rules={bv.total_rules}")

        # 2. Load canonical approveLoan demo project if absent
        ws = WorkspaceService(db, settings)
        existing = [p for p, _ in ws.list_projects() if p.name == "Canonical Loan Approval Demo"]
        if not existing:
            proj, _ = ws.ingest_source_files(
                project_id=None,
                project_name="Canonical Loan Approval Demo",
                description="Listing 1 from Cherag Saxena (Page 3)",
                files=[
                    (
                        "loan.cpp",
                        "bool approveLoan(int creditScore, double annualIncome) {\n"
                        "    if (creditScore >= 700 && annualIncome > 50000) {\n"
                        "        return true;\n"
                        "    }\n"
                        "    return false;\n"
                        "}\n",
                    )
                ],
            )
            ar = AnalysisService(db, settings).run_analysis(project_id=proj.id)
            cands, evs = SlicingService(db).detect_and_build_evidence(ar.id)
            print(f"Canonical Demo parsed: {ar.status}, candidates={len(cands)}, evidence_packages={len(evs)}")

        # 3. Ensure a VALID Static-only baseline experiment exists on DEV-FIXTURES-v0.1
        runner = ExperimentRunnerService(db, settings)
        eval_svc = EvaluationService(db)
        agg = eval_svc.get_valid_aggregated_metrics(benchmark_version=bv.version, mode="static_only")
        if not agg["valid_runs"]:
            exp = runner.create_experiment(
                name="DEV-FIXTURES Static-only Baseline",
                benchmark_version=bv.version,
                mode="static_only",
                ablation_code=None,
                execution_mode="research",
                provider=None,
                model_id=None,
            )
            finished = await runner.execute_experiment(exp.id)
            print(f"Static-only experiment completed: state={finished.state}")

        # 4. Generate real PDF Evidence Report in artifacts/
        pdf_path = WORKBENCH_ROOT / "artifacts" / "brm_research_evidence_report.pdf"
        ReportService(db).generate_evidence_pdf(benchmark_version=bv.version, output_path=pdf_path)
        print(f"Generated PDF report: {pdf_path} ({pdf_path.stat().st_size} bytes)")
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
