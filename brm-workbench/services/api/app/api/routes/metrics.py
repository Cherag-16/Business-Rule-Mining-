"""API routes for Research Dashboard, Metrics Aggregation, Error Analysis, Paired Stats, and Human IAA."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.models import Annotation
from ...db.session import get_db
from ...services.evaluation_service import EvaluationService

router = APIRouter(prefix="/api/metrics", tags=["metrics-and-evaluation"])


class AnnotationCreateRequest(BaseModel):
    experiment_id: str | None = None
    prediction_id: str | None = None
    ground_truth_rule_id: str | None = None
    annotator_id: str = Field(..., min_length=1, max_length=120)
    annotation_version: str = Field(default="iaa-v1", max_length=48)
    semantic_correctness: int = Field(..., ge=1, le=3)
    source_support: int = Field(..., ge=1, le=3)
    rule_type_accuracy: int = Field(..., ge=1, le=3)
    source_location_accuracy: int = Field(..., ge=1, le=3)
    readability: int = Field(..., ge=1, le=3)
    assigned_rule_type: str | None = Field(default=None, pattern="^(Behavioral|Constraint|Structural)$")
    notes: str = ""


@router.get("/dashboard")
def get_dashboard_metrics(
    benchmark_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return EvaluationService(db).get_dashboard_summary(benchmark_version=benchmark_version)


@router.get("")
def get_aggregated_metrics(
    benchmark_version: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return EvaluationService(db).get_valid_aggregated_metrics(benchmark_version=benchmark_version, mode=mode)


@router.get("/cases/{experiment_id}")
def get_case_metrics(experiment_id: str, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    try:
        return EvaluationService(db).get_case_level_details(experiment_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/errors")
def get_error_analysis(
    experiment_id: str | None = Query(default=None),
    method: str | None = Query(default=None),
    tier: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    rule_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return EvaluationService(db).get_error_analysis(
        experiment_id=experiment_id,
        method=method,
        tier=tier,
        domain=domain,
        rule_type=rule_type,
    )


@router.get("/statistics/paired")
def get_paired_statistics(
    hybrid_experiment_id: str = Query(...),
    baseline_experiment_id: str = Query(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return EvaluationService(db).compare_paired_experiments(hybrid_experiment_id, baseline_experiment_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/annotations")
def list_annotations(
    experiment_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Annotation).order_by(Annotation.annotated_at.desc())
    if experiment_id:
        stmt = stmt.where(Annotation.experiment_id == experiment_id)
    rows = list(db.scalars(stmt).all())
    return [
        {
            "id": r.id,
            "experiment_id": r.experiment_id,
            "prediction_id": r.prediction_id,
            "ground_truth_rule_id": r.ground_truth_rule_id,
            "annotator_id": r.annotator_id,
            "annotation_version": r.annotation_version,
            "semantic_correctness": r.semantic_correctness,
            "source_support": r.source_support,
            "rule_type_accuracy": r.rule_type_accuracy,
            "source_location_accuracy": r.source_location_accuracy,
            "readability": r.readability,
            "assigned_rule_type": r.assigned_rule_type,
            "notes": r.notes,
            "annotated_at": r.annotated_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/annotations", status_code=status.HTTP_201_CREATED)
def create_annotation(
    payload: AnnotationCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ann = EvaluationService(db).add_annotation(
        experiment_id=payload.experiment_id,
        prediction_id=payload.prediction_id,
        ground_truth_rule_id=payload.ground_truth_rule_id,
        annotator_id=payload.annotator_id,
        annotation_version=payload.annotation_version,
        semantic_correctness=payload.semantic_correctness,
        source_support=payload.source_support,
        rule_type_accuracy=payload.rule_type_accuracy,
        source_location_accuracy=payload.source_location_accuracy,
        readability=payload.readability,
        assigned_rule_type=payload.assigned_rule_type,
        notes=payload.notes,
    )
    return {"id": ann.id, "annotator_id": ann.annotator_id, "annotated_at": ann.annotated_at.isoformat()}


@router.get("/iaa")
def get_iaa(
    experiment_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return EvaluationService(db).compute_iaa(experiment_id=experiment_id)
