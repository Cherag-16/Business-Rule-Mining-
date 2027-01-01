"""Experiment Lab REST API routes with async execution and SSE progress streaming."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import Settings, get_settings
from ...db.models import (
    BenchmarkVersion,
    EvaluationMetric,
    ExperimentRecord,
    ModelCall,
    Prediction,
    PromptVersion,
    ValidationResult,
)
from ...db.repositories import AuditRepository
from ...db.session import get_db, get_session_factory
from ...schemas.experiment import (
    ExperimentCreateRequest,
    ExperimentOut,
    ExperimentResultsOut,
    ExperimentStatusOut,
    ModelCallOut,
)
from ...schemas.rules import PredictionOut, ValidationResultOut
from ...services.experiment_runner import ExperimentRunnerService

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


def _to_exp_out(db: Session, exp: ExperimentRecord) -> ExperimentOut:
    bv = db.get(BenchmarkVersion, exp.benchmark_version_id) if exp.benchmark_version_id else None
    pv = db.get(PromptVersion, exp.prompt_version_id) if exp.prompt_version_id else None
    out = ExperimentOut.model_validate(exp)
    out.benchmark_version = bv.version if bv else None
    out.prompt_version = pv.version if pv else None
    return out


async def _run_experiment_bg(experiment_id: str, settings: Settings) -> None:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        svc = ExperimentRunnerService(db, settings)
        await svc.execute_experiment(experiment_id)
    finally:
        db.close()


@router.get("", response_model=list[ExperimentOut])
def list_experiments(
    state: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[ExperimentOut]:
    stmt = select(ExperimentRecord)
    if state:
        stmt = stmt.where(ExperimentRecord.state == state)
    stmt = stmt.order_by(ExperimentRecord.created_at.desc()).offset(offset).limit(limit)
    rows = list(db.scalars(stmt).all())
    return [_to_exp_out(db, r) for r in rows]


@router.post("", response_model=ExperimentOut, status_code=status.HTTP_201_CREATED)
def create_experiment(
    payload: ExperimentCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExperimentOut:
    svc = ExperimentRunnerService(db, settings)
    try:
        exp = svc.create_experiment(
            name=payload.name,
            benchmark_version=payload.benchmark_version,
            mode=payload.mode,
            ablation_code=payload.ablation_code,
            execution_mode=payload.execution_mode,
            provider=payload.provider,
            model_id=payload.model_id,
            temperature=payload.temperature,
            case_codes=payload.case_codes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_exp_out(db, exp)


@router.get("/{experiment_id}", response_model=ExperimentOut)
def get_experiment(experiment_id: str, db: Session = Depends(get_db)) -> ExperimentOut:
    exp = db.get(ExperimentRecord, experiment_id)
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Experiment not found.")
    return _to_exp_out(db, exp)


@router.post("/{experiment_id}/run", response_model=ExperimentOut)
async def run_experiment(
    experiment_id: str,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False, description="Run synchronously when true; async background job by default."),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExperimentOut:
    exp = db.get(ExperimentRecord, experiment_id)
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Experiment not found.")
    if exp.state != "CREATED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Experiment is in state '{exp.state}'; only 'CREATED' experiments can be launched.",
        )

    if sync or settings.is_serverless:
        svc = ExperimentRunnerService(db, settings)
        exp = await svc.execute_experiment(experiment_id)
        return _to_exp_out(db, exp)

    background_tasks.add_task(_run_experiment_bg, experiment_id, settings)
    return _to_exp_out(db, exp)


@router.post("/{experiment_id}/supersede", response_model=ExperimentOut)
def supersede_experiment(
    experiment_id: str,
    superseded_by_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExperimentOut:
    svc = ExperimentRunnerService(db, settings)
    try:
        exp = svc.supersede_experiment(experiment_id, new_id=superseded_by_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_exp_out(db, exp)


@router.get("/{experiment_id}/status", response_model=ExperimentStatusOut)
def get_experiment_status(experiment_id: str, db: Session = Depends(get_db)) -> ExperimentStatusOut:
    exp = db.get(ExperimentRecord, experiment_id)
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Experiment not found.")
    completed = exp.successful_live_calls + exp.failed_calls + exp.simulated_calls
    ratio = 1.0 if exp.state in ("VALID", "INVALID", "SUPERSEDED") else (
        (completed / exp.expected_calls) if exp.expected_calls > 0 else 0.0
    )
    events = AuditRepository(db).list_for_entity("experiment", experiment_id)
    return ExperimentStatusOut(
        experiment=_to_exp_out(db, exp),
        completed_calls=completed,
        progress_ratio=min(1.0, round(ratio, 3)),
        audit_trail=[
            {
                "event_type": e.event_type,
                "from_state": e.from_state,
                "to_state": e.to_state,
                "details": e.details_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    )


@router.get("/{experiment_id}/events")
async def stream_experiment_events(experiment_id: str) -> StreamingResponse:
    """Server-Sent Events stream reporting live experiment status and terminal state."""

    async def _gen():
        session_factory = get_session_factory()
        for _ in range(180):
            db = session_factory()
            try:
                exp = db.get(ExperimentRecord, experiment_id)
                if exp is None:
                    yield f"event: error\ndata: {json.dumps({'detail': 'Experiment not found'})}\n\n"
                    return
                completed = exp.successful_live_calls + exp.failed_calls + exp.simulated_calls
                payload = {
                    "id": exp.id,
                    "state": exp.state,
                    "expected_calls": exp.expected_calls,
                    "successful_live_calls": exp.successful_live_calls,
                    "failed_calls": exp.failed_calls,
                    "simulated_calls": exp.simulated_calls,
                    "completed_calls": completed,
                    "invalid_reason": exp.invalid_reason,
                }
                yield f"data: {json.dumps(payload)}\n\n"
                if exp.state in ("VALID", "INVALID", "SUPERSEDED"):
                    return
            finally:
                db.close()
            await asyncio.sleep(0.5)

    return StreamingResponse(_gen(), media_type="text/event-stream")


@router.get("/{experiment_id}/results", response_model=ExperimentResultsOut)
def get_experiment_results(experiment_id: str, db: Session = Depends(get_db)) -> ExperimentResultsOut:
    exp = db.get(ExperimentRecord, experiment_id)
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Experiment not found.")

    metrics = list(
        db.scalars(select(EvaluationMetric).where(EvaluationMetric.experiment_id == experiment_id)).all()
    )
    preds = list(
        db.scalars(
            select(Prediction).where(Prediction.experiment_id == experiment_id).order_by(Prediction.created_at.asc())
        ).all()
    )
    vrs = list(
        db.scalars(
            select(ValidationResult)
            .where(ValidationResult.experiment_id == experiment_id)
            .order_by(ValidationResult.created_at.asc())
        ).all()
    )
    calls = list(
        db.scalars(
            select(ModelCall).where(ModelCall.experiment_id == experiment_id).order_by(ModelCall.call_index.asc())
        ).all()
    )
    vr_by_pred = {v.prediction_id: v for v in vrs if v.prediction_id}

    pred_outs: list[PredictionOut] = []
    for p in preds:
        po = PredictionOut.model_validate(p)
        if p.id in vr_by_pred:
            po.validation = ValidationResultOut.model_validate(vr_by_pred[p.id])
        pred_outs.append(po)

    return ExperimentResultsOut(
        experiment=_to_exp_out(db, exp),
        metrics=[
            {
                "scope_type": m.scope_type,
                "scope_value": m.scope_value,
                "tp": m.tp,
                "fp": m.fp,
                "fn": m.fn,
                "total_predictions": m.total_predictions,
                "total_ground_truth": m.total_ground_truth,
                "precision": m.precision,
                "recall": m.recall,
                "f1": m.f1,
                "traceability": m.traceability,
                "unsupported_rate": m.unsupported_rate,
                "line_context_reduction": m.line_context_reduction,
                "token_context_reduction": m.token_context_reduction,
                "token_efficiency": m.token_efficiency,
                "classification_accuracy": m.classification_accuracy,
                "avg_latency_ms": m.avg_latency_ms,
                "total_tokens": m.total_tokens,
                "total_cost_usd": m.total_cost_usd,
            }
            for m in metrics
        ],
        predictions=pred_outs,
        model_calls=[ModelCallOut.model_validate(c) for c in calls],
        validation_records=[ValidationResultOut.model_validate(v).model_dump(mode="json") for v in vrs],
    )
