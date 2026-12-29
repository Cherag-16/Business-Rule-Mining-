"""Normalized relational ORM schema for BRM Workbench (SQLite & PostgreSQL portable)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="default-research-workspace")
    owner_label: Mapped[str] = mapped_column(String(160), nullable=False, default="local-researcher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    projects: Mapped[list[Project]] = relationship(back_populates="workspace", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    root_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="projects")
    source_files: Mapped[list[SourceFile]] = relationship(back_populates="project", cascade="all, delete-orphan")
    analysis_runs: Mapped[list[AnalysisRun]] = relationship(back_populates="project", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_projects_workspace_id", "workspace_id"),)


class SourceFile(Base):
    __tablename__ = "source_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    relative_path: Mapped[str] = mapped_column(String(512), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    project: Mapped[Project] = relationship(back_populates="source_files")

    __table_args__ = (
        UniqueConstraint("project_id", "relative_path", name="uq_source_files_project_path"),
        Index("ix_source_files_project_id", "project_id"),
    )


class BenchmarkVersion(Base):
    __tablename__ = "benchmark_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dataset_kind: Mapped[str] = mapped_column(String(40), nullable=False, default="custom")
    is_official_benchmark: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNVALIDATED")
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_rules: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    ground_truth_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    validation_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cases: Mapped[list[BenchmarkCase]] = relationship(back_populates="benchmark_version", cascade="all, delete-orphan")


class BenchmarkCase(Base):
    __tablename__ = "benchmark_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    benchmark_version_id: Mapped[str] = mapped_column(
        ForeignKey("benchmark_versions.id", ondelete="CASCADE"), nullable=False
    )
    case_code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    tier: Mapped[str] = mapped_column(String(40), nullable=False)
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    benchmark_version: Mapped[BenchmarkVersion] = relationship(back_populates="cases")
    ground_truth_rules: Mapped[list[GroundTruthRule]] = relationship(
        back_populates="benchmark_case", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("benchmark_version_id", "case_code", name="uq_benchmark_case_code"),
        Index("ix_benchmark_cases_version_tier_domain", "benchmark_version_id", "tier", "domain"),
    )


class GroundTruthRule(Base):
    __tablename__ = "ground_truth_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    benchmark_case_id: Mapped[str] = mapped_column(
        ForeignKey("benchmark_cases.id", ondelete="CASCADE"), nullable=False
    )
    rule_code: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_statement: Mapped[str] = mapped_column(Text, nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    normalized_condition: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_action: Mapped[str] = mapped_column(Text, nullable=False)
    condition_variants_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    constants_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    span_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")

    benchmark_case: Mapped[BenchmarkCase] = relationship(back_populates="ground_truth_rules")

    __table_args__ = (
        UniqueConstraint("benchmark_case_id", "rule_code", name="uq_gt_rule_code_case"),
        Index("ix_ground_truth_rules_case_id", "benchmark_case_id"),
    )


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    benchmark_case_id: Mapped[str | None] = mapped_column(
        ForeignKey("benchmark_cases.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    analyzer_version: Mapped[str] = mapped_column(String(80), nullable=False)
    clang_version: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    diagnostics_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    compiler_args_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project | None] = relationship(back_populates="analysis_runs")

    __table_args__ = (
        Index("ix_analysis_runs_project_id", "project_id"),
        Index("ix_analysis_runs_benchmark_case_id", "benchmark_case_id"),
    )


class SourceFunction(Base):
    __tablename__ = "source_functions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    source_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_files.id", ondelete="SET NULL"), nullable=True
    )
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    qualified_name: Mapped[str] = mapped_column(String(320), nullable=False)
    return_type: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    signature: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parameters_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    start_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_method: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    class_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    __table_args__ = (Index("ix_source_functions_run_id", "analysis_run_id"),)


class ASTNode(Base):
    __tablename__ = "ast_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    source_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_files.id", ondelete="SET NULL"), nullable=True
    )
    function_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=True
    )
    clang_node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(96), nullable=False)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    qual_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    operator_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    value_literal: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_col: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    end_col: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_snippet: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (
        Index("ix_ast_nodes_run_func", "analysis_run_id", "function_id"),
        Index("ix_ast_nodes_parent_id", "parent_id"),
    )


class CFGNode(Base):
    __tablename__ = "cfg_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    block_label: Mapped[str] = mapped_column(String(32), nullable=False)
    node_type: Mapped[str] = mapped_column(String(32), nullable=False)
    statements_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    terminator_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_reachable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (Index("ix_cfg_nodes_run_func", "analysis_run_id", "function_id"),)


class CFGEdge(Base):
    __tablename__ = "cfg_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    source_node_id: Mapped[str] = mapped_column(ForeignKey("cfg_nodes.id", ondelete="CASCADE"), nullable=False)
    target_node_id: Mapped[str] = mapped_column(ForeignKey("cfg_nodes.id", ondelete="CASCADE"), nullable=False)
    edge_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="unconditional")
    condition_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_cfg_edges_run_func", "analysis_run_id", "function_id"),)


class DependencyNode(Base):
    __tablename__ = "dependency_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    source_file_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_files.id", ondelete="SET NULL"), nullable=True
    )
    var_name: Mapped[str] = mapped_column(String(160), nullable=False)
    var_type: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ast_node_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expression_text: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (Index("ix_dependency_nodes_run_func", "analysis_run_id", "function_id"),)


class DependencyEdge(Base):
    __tablename__ = "dependency_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    from_node_id: Mapped[str] = mapped_column(
        ForeignKey("dependency_nodes.id", ondelete="CASCADE"), nullable=False
    )
    to_node_id: Mapped[str] = mapped_column(
        ForeignKey("dependency_nodes.id", ondelete="CASCADE"), nullable=False
    )
    dep_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="data_def_use")
    variable_name: Mapped[str] = mapped_column(String(160), nullable=False)
    from_line: Mapped[int] = mapped_column(Integer, nullable=False)
    to_line: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (Index("ix_dependency_edges_run_func", "analysis_run_id", "function_id"),)


class CallGraphNode(Base):
    __tablename__ = "call_graph_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str | None] = mapped_column(
        ForeignKey("source_functions.id", ondelete="SET NULL"), nullable=True
    )
    symbol_name: Mapped[str] = mapped_column(String(200), nullable=False)
    qualified_name: Mapped[str] = mapped_column(String(320), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_external: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resolution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="resolved")

    __table_args__ = (Index("ix_call_graph_nodes_run_id", "analysis_run_id"),)


class CallGraphEdge(Base):
    __tablename__ = "call_graph_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    caller_node_id: Mapped[str] = mapped_column(
        ForeignKey("call_graph_nodes.id", ondelete="CASCADE"), nullable=False
    )
    callee_node_id: Mapped[str] = mapped_column(
        ForeignKey("call_graph_nodes.id", ondelete="CASCADE"), nullable=False
    )
    call_line: Mapped[int] = mapped_column(Integer, nullable=False)
    call_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    call_expr_text: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (Index("ix_call_graph_edges_run_id", "analysis_run_id"),)


class RuleCandidate(Base):
    __tablename__ = "rule_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    candidate_code: Mapped[str] = mapped_column(String(32), nullable=False)
    detection_kind: Mapped[str] = mapped_column(String(48), nullable=False)
    detection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    condition_text: Mapped[str] = mapped_column(Text, nullable=False)
    action_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_file: Mapped[str] = mapped_column(String(512), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    start_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    structural_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    operators_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    constants_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    variables_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    __table_args__ = (Index("ix_rule_candidates_run_id", "analysis_run_id"),)


class ProgramSlice(Base):
    __tablename__ = "program_slices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    candidate_id: Mapped[str | None] = mapped_column(
        ForeignKey("rule_candidates.id", ondelete="SET NULL"), nullable=True
    )
    function_id: Mapped[str] = mapped_column(ForeignKey("source_functions.id", ondelete="CASCADE"), nullable=False)
    criterion_line: Mapped[int] = mapped_column(Integer, nullable=False)
    criterion_variable: Mapped[str | None] = mapped_column(String(160), nullable=True)
    direction: Mapped[str] = mapped_column(String(24), nullable=False, default="backward")
    included_lines_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    excluded_lines_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    slice_code: Mapped[str] = mapped_column(Text, nullable=False)
    effective_path_condition: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dependency_edges_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    original_line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sliced_line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    original_token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sliced_token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    line_context_reduction: Mapped[float] = mapped_column(Float, nullable=False)
    token_context_reduction: Mapped[float] = mapped_column(Float, nullable=False)
    approximation_note: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (Index("ix_program_slices_run_cand", "analysis_run_id", "candidate_id"),)


class EvidencePackage(Base):
    __tablename__ = "evidence_packages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("rule_candidates.id", ondelete="CASCADE"), nullable=False)
    slice_id: Mapped[str] = mapped_column(ForeignKey("program_slices.id", ondelete="CASCADE"), nullable=False)
    package_code: Mapped[str] = mapped_column(String(32), nullable=False)
    function_name: Mapped[str] = mapped_column(String(320), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    condition_text: Mapped[str] = mapped_column(Text, nullable=False)
    action_text: Mapped[str] = mapped_column(Text, nullable=False)
    dependencies_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    call_relationships_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    items: Mapped[list[EvidenceItem]] = relationship(back_populates="package", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_evidence_packages_run_cand", "analysis_run_id", "candidate_id"),)


class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evidence_package_id: Mapped[str] = mapped_column(
        ForeignKey("evidence_packages.id", ondelete="CASCADE"), nullable=False
    )
    evidence_id: Mapped[str] = mapped_column(String(16), nullable=False)
    source_file: Mapped[str] = mapped_column(String(512), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    start_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    end_col: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(48), nullable=False, default="slice_line")

    package: Mapped[EvidencePackage] = relationship(back_populates="items")

    __table_args__ = (Index("ix_evidence_items_package_id", "evidence_package_id"),)


class PromptVersion(Base):
    __tablename__ = "prompt_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    ablation_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_template: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExperimentRecord(Base):
    __tablename__ = "experiment_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    benchmark_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("benchmark_versions.id", ondelete="SET NULL"), nullable=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    ablation_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    execution_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="research")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="CREATED")
    provider: Mapped[str] = mapped_column(String(48), nullable=False, default="none")
    model_id: Mapped[str] = mapped_column(String(120), nullable=False, default="static-deterministic")
    prompt_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True
    )
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    analyzer_version: Mapped[str] = mapped_column(String(80), nullable=False)
    evaluator_version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    ground_truth_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    expected_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    successful_live_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    simulated_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    invalid_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    superseded_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_experiment_records_state_mode", "state", "mode"),
        Index("ix_experiment_records_benchmark", "benchmark_version_id"),
    )


class ModelCall(Base):
    __tablename__ = "model_calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiment_records.id", ondelete="CASCADE"), nullable=False
    )
    benchmark_case_id: Mapped[str | None] = mapped_column(
        ForeignKey("benchmark_cases.id", ondelete="SET NULL"), nullable=True
    )
    candidate_id: Mapped[str | None] = mapped_column(
        ForeignKey("rule_candidates.id", ondelete="SET NULL"), nullable=True
    )
    evidence_package_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_packages.id", ondelete="SET NULL"), nullable=True
    )
    call_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provider: Mapped[str] = mapped_column(String(48), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    temperature: Mapped[float] = mapped_column(Float, nullable=False)
    request_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    response_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_request_text: Mapped[str] = mapped_column(Text, nullable=False)
    raw_response_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    parsed_prediction_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    call_status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (Index("ix_model_calls_experiment_id", "experiment_id"),)


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiment_records.id", ondelete="CASCADE"), nullable=False
    )
    benchmark_case_id: Mapped[str | None] = mapped_column(
        ForeignKey("benchmark_cases.id", ondelete="SET NULL"), nullable=True
    )
    model_call_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_calls.id", ondelete="SET NULL"), nullable=True
    )
    candidate_id: Mapped[str | None] = mapped_column(
        ForeignKey("rule_candidates.id", ondelete="SET NULL"), nullable=True
    )
    evidence_package_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_packages.id", ondelete="SET NULL"), nullable=True
    )
    rule_code: Mapped[str] = mapped_column(String(80), nullable=False)
    natural_language_rule: Mapped[str] = mapped_column(Text, nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    normalized_condition: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_action: Mapped[str] = mapped_column(Text, nullable=False)
    constants_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_file: Mapped[str] = mapped_column(String(512), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    unsupported_assumptions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    support_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    raw_output_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    normalized_repr_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    prediction_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("ix_predictions_experiment_id", "experiment_id"),
        Index("ix_predictions_case_id", "benchmark_case_id"),
    )


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiment_records.id", ondelete="CASCADE"), nullable=False
    )
    prediction_id: Mapped[str | None] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), nullable=True
    )
    ground_truth_rule_id: Mapped[str | None] = mapped_column(
        ForeignKey("ground_truth_rules.id", ondelete="SET NULL"), nullable=True
    )
    cc_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ac_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    kc_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tc_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sm_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ga_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    span_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    us_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duplicate_pass: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_tp: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_traceable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_unsupported: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    classification: Mapped[str] = mapped_column(String(16), nullable=False)
    error_category: Mapped[str | None] = mapped_column(String(48), nullable=True)
    failure_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_validation_results_experiment_id", "experiment_id"),)


class EvaluationMetric(Base):
    __tablename__ = "evaluation_metrics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiment_records.id", ondelete="CASCADE"), nullable=False
    )
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scope_value: Mapped[str] = mapped_column(String(80), nullable=False)
    tp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fn: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_predictions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_ground_truth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    precision: Mapped[float | None] = mapped_column(Float, nullable=True)
    recall: Mapped[float | None] = mapped_column(Float, nullable=True)
    f1: Mapped[float | None] = mapped_column(Float, nullable=True)
    traceability: Mapped[float | None] = mapped_column(Float, nullable=True)
    unsupported_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    line_context_reduction: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_context_reduction: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_efficiency: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_evaluation_metrics_exp_scope", "experiment_id", "scope_type"),)


class Annotation(Base):
    __tablename__ = "annotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    experiment_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiment_records.id", ondelete="CASCADE"), nullable=True
    )
    prediction_id: Mapped[str | None] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), nullable=True
    )
    ground_truth_rule_id: Mapped[str | None] = mapped_column(
        ForeignKey("ground_truth_rules.id", ondelete="SET NULL"), nullable=True
    )
    annotator_id: Mapped[str] = mapped_column(String(120), nullable=False)
    annotation_version: Mapped[str] = mapped_column(String(48), nullable=False, default="iaa-v1")
    semantic_correctness: Mapped[int] = mapped_column(Integer, nullable=False)
    source_support: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_type_accuracy: Mapped[int] = mapped_column(Integer, nullable=False)
    source_location_accuracy: Mapped[int] = mapped_column(Integer, nullable=False)
    readability: Mapped[int] = mapped_column(Integer, nullable=False)
    assigned_rule_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    annotated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_annotations_pred_annotator", "prediction_id", "annotator_id"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    actor: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_audit_events_entity", "entity_type", "entity_id"),)
