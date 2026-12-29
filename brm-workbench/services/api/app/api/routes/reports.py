"""API routes for Reproducibility Manifests, CSV/JSON/LaTeX Exports, and PDF Reports."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from ...db.session import get_db
from ...services.report_service import ReportService

router = APIRouter(tags=["reports-and-exports"])


@router.get("/api/exports/manifest/{experiment_id}")
def export_manifest(experiment_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    svc = ReportService(db)
    try:
        return svc.build_experiment_manifest(experiment_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/api/exports/cases/{experiment_id}.csv")
def export_cases_csv(experiment_id: str, db: Session = Depends(get_db)) -> Response:
    svc = ReportService(db)
    try:
        csv_text = svc.export_case_results_csv(experiment_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="cases_{experiment_id}.csv"'},
    )


@router.get("/api/exports/latex")
def export_latex(
    benchmark_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    tex = ReportService(db).export_latex_comparison_table(benchmark_version=benchmark_version)
    return Response(
        content=tex,
        media_type="application/x-tex",
        headers={"Content-Disposition": 'attachment; filename="brm_comparison_table.tex"'},
    )


@router.get("/api/reports/evidence.pdf")
def export_evidence_pdf(
    benchmark_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    pdf_bytes = ReportService(db).generate_evidence_pdf(benchmark_version=benchmark_version)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="brm_research_evidence_report.pdf"'},
    )
