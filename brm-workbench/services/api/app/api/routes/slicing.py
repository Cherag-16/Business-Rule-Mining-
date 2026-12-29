"""API endpoints for decision candidate detection, backward slicing, and evidence packages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ...db.models import EvidencePackage, ProgramSlice, RuleCandidate
from ...db.session import get_db
from ...schemas.slicing import (
    EvidenceItemOut,
    EvidencePackageOut,
    ProgramSliceOut,
    RuleCandidateOut,
    SliceComputeRequest,
)
from ...services.slicing_service import SlicingService

router = APIRouter(prefix="/api", tags=["slicing-and-evidence"])


@router.get("/candidates", response_model=list[RuleCandidateOut])
def list_or_detect_candidates(
    analysis_run_id: str = Query(...),
    auto_detect: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[RuleCandidateOut]:
    if auto_detect:
        svc = SlicingService(db)
        try:
            cands, _ = svc.detect_and_build_evidence(analysis_run_id)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return [RuleCandidateOut.model_validate(c) for c in cands]

    rows = list(
        db.scalars(
            select(RuleCandidate)
            .where(RuleCandidate.analysis_run_id == analysis_run_id)
            .order_by(RuleCandidate.start_line.asc())
        ).all()
    )
    return [RuleCandidateOut.model_validate(c) for c in rows]


@router.post("/slicing/compute", response_model=ProgramSliceOut, status_code=status.HTTP_201_CREATED)
def compute_slice(
    payload: SliceComputeRequest,
    db: Session = Depends(get_db),
) -> ProgramSliceOut:
    svc = SlicingService(db)
    try:
        sl = svc.compute_custom_slice(
            analysis_run_id=payload.analysis_run_id,
            function_id=payload.function_id,
            candidate_id=payload.candidate_id,
            criterion_line=payload.criterion_line,
            criterion_variable=payload.criterion_variable,
            direction=payload.direction,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ProgramSliceOut.model_validate(sl)


@router.get("/slicing", response_model=list[ProgramSliceOut])
def list_slices(
    analysis_run_id: str = Query(...),
    db: Session = Depends(get_db),
) -> list[ProgramSliceOut]:
    rows = list(
        db.scalars(
            select(ProgramSlice)
            .where(ProgramSlice.analysis_run_id == analysis_run_id)
            .order_by(ProgramSlice.criterion_line.asc())
        ).all()
    )
    return [ProgramSliceOut.model_validate(r) for r in rows]


@router.get("/evidence", response_model=list[EvidencePackageOut])
def list_evidence_packages(
    analysis_run_id: str = Query(...),
    db: Session = Depends(get_db),
) -> list[EvidencePackageOut]:
    stmt = (
        select(EvidencePackage)
        .options(joinedload(EvidencePackage.items))
        .where(EvidencePackage.analysis_run_id == analysis_run_id)
        .order_by(EvidencePackage.start_line.asc())
    )
    pkgs = list(db.scalars(stmt).unique().all())
    return [
        EvidencePackageOut(
            **{
                **EvidencePackageOut.model_validate(p).model_dump(exclude={"items"}),
                "items": [EvidenceItemOut.model_validate(i) for i in p.items],
            }
        )
        for p in pkgs
    ]


@router.get("/evidence/{evidence_id}", response_model=EvidencePackageOut)
def get_evidence_package(
    evidence_id: str,
    db: Session = Depends(get_db),
) -> EvidencePackageOut:
    stmt = (
        select(EvidencePackage)
        .options(joinedload(EvidencePackage.items))
        .where(EvidencePackage.id == evidence_id)
    )
    pkg = db.scalars(stmt).unique().first()
    if pkg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence package not found.")
    return EvidencePackageOut(
        **{
            **EvidencePackageOut.model_validate(pkg).model_dump(exclude={"items"}),
            "items": [EvidenceItemOut.model_validate(i) for i in pkg.items],
        }
    )
