"""API routes for structured rule extraction, inspection, export, and deterministic validation."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import Settings, get_settings
from ...db.models import Prediction, ValidationResult
from ...db.session import get_db
from ...llm import SimulationForbiddenError
from ...schemas.rules import ExtractRulesRequest, PredictionOut, RuleExtractionResponse, ValidationResultOut
from ...services.rule_service import RuleExtractionService

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _attach_validation(db: Session, preds: list[Prediction]) -> list[PredictionOut]:
    out: list[PredictionOut] = []
    for p in preds:
        vr = db.scalars(select(ValidationResult).where(ValidationResult.prediction_id == p.id)).first()
        po = PredictionOut.model_validate(p)
        if vr is not None:
            po.validation = ValidationResultOut.model_validate(vr)
        out.append(po)
    return out


@router.post("/extract", response_model=RuleExtractionResponse)
async def extract_rules(
    payload: ExtractRulesRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RuleExtractionResponse:
    svc = RuleExtractionService(db, settings)
    try:
        exp, preds, call_status = await svc.extract_for_analysis_run(
            analysis_run_id=payload.analysis_run_id,
            candidate_id=payload.candidate_id,
            mode=payload.mode,
            ablation_code=payload.ablation_code,
            execution_mode=payload.execution_mode,
            provider_name=payload.provider,
            model_id=payload.model_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SimulationForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return RuleExtractionResponse(
        experiment_id=exp.id,
        state=exp.state,
        execution_mode=exp.execution_mode,
        mode=exp.mode,
        invalid_reason=exp.invalid_reason,
        rules=_attach_validation(db, preds),
        model_call_status=call_status,
    )


@router.get("", response_model=list[PredictionOut])
def list_rules(
    experiment_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[PredictionOut]:
    stmt = select(Prediction)
    if experiment_id:
        stmt = stmt.where(Prediction.experiment_id == experiment_id)
    stmt = stmt.order_by(Prediction.created_at.desc()).offset(offset).limit(limit)
    preds = list(db.scalars(stmt).all())
    return _attach_validation(db, preds)


@router.get("/export")
def export_rules(
    experiment_id: str = Query(...),
    fmt: str = Query(default="json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
):
    preds = list(
        db.scalars(
            select(Prediction).where(Prediction.experiment_id == experiment_id).order_by(Prediction.start_line.asc())
        ).all()
    )
    enriched = _attach_validation(db, preds)
    if fmt == "json":
        return [p.model_dump(mode="json") for p in enriched]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "rule_code", "rule_type", "natural_language_rule", "normalized_condition",
        "normalized_action", "source_file", "start_line", "end_line", "evidence_ids",
        "support_score", "validation_classification", "error_category", "prediction_hash",
    ])
    for p in enriched:
        writer.writerow([
            p.rule_code, p.rule_type, p.natural_language_rule, p.normalized_condition,
            p.normalized_action, p.source_file, p.start_line, p.end_line,
            ";".join(p.evidence_ids_json), p.support_score,
            p.validation.classification if p.validation else "",
            p.validation.error_category if p.validation and p.validation.error_category else "",
            p.prediction_hash,
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="rules_{experiment_id}.csv"'},
    )


@router.get("/{rule_id}", response_model=PredictionOut)
def get_rule(
    rule_id: str,
    db: Session = Depends(get_db),
) -> PredictionOut:
    pred = db.get(Prediction, rule_id)
    if pred is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule prediction not found.")
    return _attach_validation(db, [pred])[0]


@router.post("/{rule_id}/validate", response_model=ValidationResultOut)
def validate_rule(
    rule_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ValidationResultOut:
    svc = RuleExtractionService(db, settings)
    try:
        vr = svc.validate_rule_by_id(rule_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ValidationResultOut.model_validate(vr)
