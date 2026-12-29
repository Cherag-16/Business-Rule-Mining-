"""Static analysis API endpoints (parse, AST, CFG, DDG, Call Graph)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from analysis.clang import ClangUnavailableError
from ...core.config import Settings, get_settings
from ...db.repositories import AnalysisRepository
from ...db.session import get_db
from ...schemas.analysis import (
    ASTNodeOut,
    AnalysisRunOut,
    CFGGraphOut,
    CFGEdgeOut,
    CFGNodeOut,
    CallGraphEdgeOut,
    CallGraphNodeOut,
    CallGraphOut,
    DDGGraphOut,
    DependencyEdgeOut,
    DependencyNodeOut,
    ParseAnalysisRequest,
    SourceFunctionOut,
)
from ...services.analysis_service import AnalysisService

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


@router.post("/parse", response_model=AnalysisRunOut, status_code=status.HTTP_201_CREATED)
def run_static_analysis(
    payload: ParseAnalysisRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AnalysisRunOut:
    svc = AnalysisService(db, settings)
    try:
        run = svc.run_analysis(project_id=payload.project_id, benchmark_case_id=payload.benchmark_case_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ClangUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    repo = AnalysisRepository(db)
    funcs = repo.list_functions(run.id)
    out = AnalysisRunOut.model_validate(run)
    out.functions = [SourceFunctionOut.model_validate(f) for f in funcs]
    return out


@router.get("/runs/{analysis_run_id}", response_model=AnalysisRunOut)
def get_analysis_run(
    analysis_run_id: str,
    db: Session = Depends(get_db),
) -> AnalysisRunOut:
    repo = AnalysisRepository(db)
    run = repo.get(analysis_run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found.")
    funcs = repo.list_functions(run.id)
    out = AnalysisRunOut.model_validate(run)
    out.functions = [SourceFunctionOut.model_validate(f) for f in funcs]
    return out


@router.get("/projects/{project_id}/latest", response_model=AnalysisRunOut | None)
def get_latest_project_analysis(
    project_id: str,
    db: Session = Depends(get_db),
) -> AnalysisRunOut | None:
    repo = AnalysisRepository(db)
    run = repo.get_latest_for_project(project_id)
    if run is None:
        return None
    funcs = repo.list_functions(run.id)
    out = AnalysisRunOut.model_validate(run)
    out.functions = [SourceFunctionOut.model_validate(f) for f in funcs]
    return out


@router.get("/ast", response_model=list[ASTNodeOut])
def get_ast_nodes(
    analysis_run_id: str = Query(...),
    function_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ASTNodeOut]:
    repo = AnalysisRepository(db)
    if repo.get(analysis_run_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found.")
    nodes = repo.list_ast_nodes(analysis_run_id, function_id=function_id)
    return [ASTNodeOut.model_validate(n) for n in nodes]


@router.get("/cfg", response_model=CFGGraphOut)
def get_cfg_graph(
    analysis_run_id: str = Query(...),
    function_id: str = Query(...),
    db: Session = Depends(get_db),
) -> CFGGraphOut:
    repo = AnalysisRepository(db)
    if repo.get(analysis_run_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found.")
    nodes = repo.list_cfg_nodes(analysis_run_id, function_id)
    edges = repo.list_cfg_edges(analysis_run_id, function_id)
    return CFGGraphOut(
        analysis_run_id=analysis_run_id,
        function_id=function_id,
        nodes=[CFGNodeOut.model_validate(n) for n in nodes],
        edges=[CFGEdgeOut.model_validate(e) for e in edges],
    )


@router.get("/ddg", response_model=DDGGraphOut)
def get_ddg_graph(
    analysis_run_id: str = Query(...),
    function_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> DDGGraphOut:
    repo = AnalysisRepository(db)
    if repo.get(analysis_run_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found.")
    nodes = repo.list_ddg_nodes(analysis_run_id, function_id=function_id)
    edges = repo.list_ddg_edges(analysis_run_id, function_id=function_id)
    return DDGGraphOut(
        analysis_run_id=analysis_run_id,
        function_id=function_id,
        nodes=[DependencyNodeOut.model_validate(n) for n in nodes],
        edges=[DependencyEdgeOut.model_validate(e) for e in edges],
    )


@router.get("/call-graph", response_model=CallGraphOut)
def get_call_graph(
    analysis_run_id: str = Query(...),
    db: Session = Depends(get_db),
) -> CallGraphOut:
    repo = AnalysisRepository(db)
    if repo.get(analysis_run_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis run not found.")
    nodes = repo.list_cg_nodes(analysis_run_id)
    edges = repo.list_cg_edges(analysis_run_id)
    return CallGraphOut(
        analysis_run_id=analysis_run_id,
        nodes=[CallGraphNodeOut.model_validate(n) for n in nodes],
        edges=[CallGraphEdgeOut.model_validate(e) for e in edges],
    )
