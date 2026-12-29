"""Benchmark Explorer, Import, Export, Freeze, and 5-Point Validation API routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ...core.config import Settings, get_settings
from ...db.models import BenchmarkCase
from ...db.session import get_db
from ...schemas.benchmark import (
    BenchmarkCaseDetailOut,
    BenchmarkCaseOut,
    BenchmarkImportRequest,
    BenchmarkValidateRequest,
    BenchmarkVersionOut,
)
from ...services.benchmark_service import BenchmarkFrozenError, BenchmarkService

router = APIRouter(prefix="/api/benchmarks", tags=["benchmarks"])


@router.get("", response_model=list[BenchmarkVersionOut])
def list_benchmarks(
    ensure_dev_fixtures: bool = Query(default=True),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[BenchmarkVersionOut]:
    svc = BenchmarkService(db, settings)
    if ensure_dev_fixtures:
        svc.import_dev_fixtures_if_missing()
    return [BenchmarkVersionOut.model_validate(bv) for bv in svc.list_versions()]


@router.post("/import", response_model=BenchmarkVersionOut, status_code=status.HTTP_201_CREATED)
def import_benchmark_json(
    payload: BenchmarkImportRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BenchmarkVersionOut:
    svc = BenchmarkService(db, settings)
    try:
        bv = svc.import_benchmark(payload)
    except BenchmarkFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return BenchmarkVersionOut.model_validate(bv)


@router.post("/import-file", response_model=BenchmarkVersionOut, status_code=status.HTTP_201_CREATED)
async def import_benchmark_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BenchmarkVersionOut:
    raw_bytes = await file.read()
    if len(raw_bytes) > settings.max_archive_size_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Benchmark file exceeds size limit.")
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
        req = BenchmarkImportRequest.model_validate(data)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid benchmark JSON: {exc}") from exc

    svc = BenchmarkService(db, settings)
    try:
        bv = svc.import_benchmark(req)
    except BenchmarkFrozenError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return BenchmarkVersionOut.model_validate(bv)


@router.post("/validate")
def validate_benchmark(
    payload: BenchmarkValidateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    svc = BenchmarkService(db, settings)
    try:
        return svc.validate_version(payload.version, run_clang_compile_check=payload.run_clang_compile_check)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{version}", response_model=BenchmarkVersionOut)
def get_benchmark(
    version: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BenchmarkVersionOut:
    svc = BenchmarkService(db, settings)
    try:
        bv = svc.get_version_or_raise(version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return BenchmarkVersionOut.model_validate(bv)


@router.post("/{version}/freeze", response_model=BenchmarkVersionOut)
def freeze_benchmark(
    version: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BenchmarkVersionOut:
    svc = BenchmarkService(db, settings)
    try:
        bv = svc.freeze_version(version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return BenchmarkVersionOut.model_validate(bv)


@router.get("/{version}/cases", response_model=list[BenchmarkCaseOut])
def list_benchmark_cases(
    version: str,
    tier: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    rule_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[BenchmarkCaseOut]:
    svc = BenchmarkService(db, settings)
    try:
        cases = svc.list_cases(version, tier=tier, domain=domain, rule_type=rule_type)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [BenchmarkCaseOut.model_validate(c) for c in cases]


@router.get("/{version}/cases/{case_id}", response_model=BenchmarkCaseDetailOut)
def get_benchmark_case_detail(
    version: str,
    case_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BenchmarkCaseDetailOut:
    svc = BenchmarkService(db, settings)
    try:
        bv = svc.get_version_or_raise(version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    stmt = (
        select(BenchmarkCase)
        .options(joinedload(BenchmarkCase.ground_truth_rules))
        .where(BenchmarkCase.benchmark_version_id == bv.id, BenchmarkCase.id == case_id)
    )
    case = db.scalars(stmt).unique().first()
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Benchmark case not found.")
    return BenchmarkCaseDetailOut.model_validate(case)


@router.get("/{version}/export")
def export_benchmark(
    version: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    svc = BenchmarkService(db, settings)
    try:
        return svc.export_version(version)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
