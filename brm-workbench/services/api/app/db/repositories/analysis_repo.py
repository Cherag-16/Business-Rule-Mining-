"""Repository for AnalysisRun, SourceFunction, AST, CFG, DDG, and CallGraph entities."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    ASTNode,
    AnalysisRun,
    CFGEdge,
    CFGNode,
    CallGraphEdge,
    CallGraphNode,
    DependencyEdge,
    DependencyNode,
    SourceFunction,
)
from .base import BaseRepository


class AnalysisRepository(BaseRepository[AnalysisRun]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, AnalysisRun)

    def get_latest_for_project(self, project_id: str) -> AnalysisRun | None:
        stmt = (
            select(AnalysisRun)
            .where(AnalysisRun.project_id == project_id)
            .order_by(AnalysisRun.created_at.desc())
            .limit(1)
        )
        return self.db.scalars(stmt).first()

    def list_functions(self, analysis_run_id: str) -> list[SourceFunction]:
        stmt = (
            select(SourceFunction)
            .where(SourceFunction.analysis_run_id == analysis_run_id)
            .order_by(SourceFunction.file_path.asc(), SourceFunction.start_line.asc())
        )
        return list(self.db.scalars(stmt).all())

    def list_ast_nodes(self, analysis_run_id: str, function_id: str | None = None) -> list[ASTNode]:
        stmt = select(ASTNode).where(ASTNode.analysis_run_id == analysis_run_id)
        if function_id:
            stmt = stmt.where(ASTNode.function_id == function_id)
        stmt = stmt.order_by(ASTNode.start_line.asc(), ASTNode.start_col.asc())
        return list(self.db.scalars(stmt).all())

    def list_cfg_nodes(self, analysis_run_id: str, function_id: str) -> list[CFGNode]:
        stmt = (
            select(CFGNode)
            .where(CFGNode.analysis_run_id == analysis_run_id, CFGNode.function_id == function_id)
            .order_by(CFGNode.start_line.asc())
        )
        return list(self.db.scalars(stmt).all())

    def list_cfg_edges(self, analysis_run_id: str, function_id: str) -> list[CFGEdge]:
        stmt = select(CFGEdge).where(CFGEdge.analysis_run_id == analysis_run_id, CFGEdge.function_id == function_id)
        return list(self.db.scalars(stmt).all())

    def list_ddg_nodes(self, analysis_run_id: str, function_id: str | None = None) -> list[DependencyNode]:
        stmt = select(DependencyNode).where(DependencyNode.analysis_run_id == analysis_run_id)
        if function_id:
            stmt = stmt.where(DependencyNode.function_id == function_id)
        stmt = stmt.order_by(DependencyNode.line.asc(), DependencyNode.col.asc())
        return list(self.db.scalars(stmt).all())

    def list_ddg_edges(self, analysis_run_id: str, function_id: str | None = None) -> list[DependencyEdge]:
        stmt = select(DependencyEdge).where(DependencyEdge.analysis_run_id == analysis_run_id)
        if function_id:
            stmt = stmt.where(DependencyEdge.function_id == function_id)
        stmt = stmt.order_by(DependencyEdge.from_line.asc(), DependencyEdge.to_line.asc())
        return list(self.db.scalars(stmt).all())

    def list_cg_nodes(self, analysis_run_id: str) -> list[CallGraphNode]:
        stmt = select(CallGraphNode).where(CallGraphNode.analysis_run_id == analysis_run_id)
        return list(self.db.scalars(stmt).all())

    def list_cg_edges(self, analysis_run_id: str) -> list[CallGraphEdge]:
        stmt = select(CallGraphEdge).where(CallGraphEdge.analysis_run_id == analysis_run_id)
        return list(self.db.scalars(stmt).all())
