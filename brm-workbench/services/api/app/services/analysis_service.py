"""Static analysis orchestration service persisting AST, CFG, DDG, CDG, and Call Graph."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile

from sqlalchemy.orm import Session

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang import ClangCpp17Analyzer, ClangUnavailableError  # noqa: E402
from analysis.graphs import (  # noqa: E402
    build_call_graph,
    build_cdg_for_function,
    build_ddg_for_function,
)
from ..core.config import Settings  # noqa: E402
from ..db.models import (  # noqa: E402
    ASTNode,
    AnalysisRun,
    BenchmarkCase,
    CFGEdge,
    CFGNode,
    CallGraphEdge,
    CallGraphNode,
    DependencyEdge,
    DependencyNode,
    SourceFunction,
)
from ..db.repositories import AnalysisRepository, AuditRepository, ProjectRepository  # noqa: E402


class AnalysisService:
    """Executes compiler-backed C++17 static analysis and persists structural IR."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = AnalysisRepository(db)
        self.projects = ProjectRepository(db)
        self.audit = AuditRepository(db)

    def run_analysis(
        self,
        project_id: str | None = None,
        benchmark_case_id: str | None = None,
    ) -> AnalysisRun:
        if not project_id and not benchmark_case_id:
            raise ValueError("Either project_id or benchmark_case_id must be provided.")

        files_map: dict[str, str] = {}
        file_id_by_path: dict[str, str] = {}
        work_root: Path
        temp_ctx: tempfile.TemporaryDirectory[str] | None = None

        if project_id:
            project = self.projects.get(project_id)
            if project is None:
                raise LookupError(f"Project '{project_id}' not found.")
            source_files = self.projects.list_project_files(project_id)
            if not source_files:
                raise ValueError(f"Project '{project_id}' contains no C++17 source files.")
            for sf in source_files:
                files_map[sf.relative_path] = sf.content
                file_id_by_path[sf.relative_path] = sf.id
            if self.settings.is_serverless or not project.root_path:
                temp_ctx = tempfile.TemporaryDirectory(prefix="brm_proj_")
                work_root = Path(temp_ctx.name)
            else:
                work_root = Path(project.root_path or (self.settings.upload_path / project.id)).resolve()
        else:
            case = self.db.get(BenchmarkCase, benchmark_case_id)
            if case is None:
                raise LookupError(f"Benchmark case '{benchmark_case_id}' not found.")
            files_map[case.file_name] = case.source_code
            temp_ctx = tempfile.TemporaryDirectory(prefix="brm_case_")
            work_root = Path(temp_ctx.name)

        run = AnalysisRun(
            project_id=project_id,
            benchmark_case_id=benchmark_case_id,
            status="RUNNING",
            analyzer_version=self.settings.analyzer_version,
        )
        self.repo.add(run)
        self.db.flush()

        analyzer = ClangCpp17Analyzer(
            clang_binary_path=self.settings.clang_binary_path,
            clang_target_triple=self.settings.clang_target_triple,
            timeout_seconds=self.settings.clang_timeout_seconds,
        )

        try:
            result = analyzer.analyze_project(project_root=work_root, files=files_map)
        except ClangUnavailableError as exc:
            run.status = "FAILED"
            run.error_message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            raise
        except Exception as exc:
            run.status = "FAILED"
            run.error_message = f"Clang analysis failed: {exc}"
            run.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            raise
        finally:
            if temp_ctx is not None:
                temp_ctx.cleanup()

        run.clang_version = result.clang_version
        run.compiler_args_json = result.compiler_args
        run.diagnostics_json = [asdict(d) for d in result.diagnostics]

        # 1. Persist SourceFunctions (keep uid -> db id mapping)
        fn_uid_to_db_id: dict[str, str] = {}
        ast_by_fn_uid: dict[str, list] = {}
        for node in result.ast_nodes:
            fuid = getattr(node, "function_uid", None)
            if fuid:
                ast_by_fn_uid.setdefault(fuid, []).append(node)

        for fn in result.functions:
            sf_row = SourceFunction(
                analysis_run_id=run.id,
                source_file_id=file_id_by_path.get(fn.file_path),
                file_path=fn.file_path,
                name=fn.name,
                qualified_name=fn.qualified_name,
                return_type=fn.return_type,
                signature=fn.signature,
                parameters_json=[asdict(p) for p in fn.parameters],
                start_line=fn.start_line,
                start_col=fn.start_col,
                end_line=fn.end_line,
                end_col=fn.end_col,
                is_method=fn.is_method,
                class_name=fn.class_name,
            )
            self.db.add(sf_row)
            self.db.flush()
            fn_uid_to_db_id[fn.uid] = sf_row.id

        # 2. Persist ASTNodes
        ast_uid_to_db_id: dict[str, str] = {}
        for node in result.ast_nodes:
            parent_db_id = ast_uid_to_db_id.get(node.parent_uid or "")
            fuid = getattr(node, "function_uid", None)
            ast_row = ASTNode(
                analysis_run_id=run.id,
                source_file_id=file_id_by_path.get(node.file_path),
                function_id=fn_uid_to_db_id.get(fuid or ""),
                clang_node_id=node.clang_node_id,
                parent_id=parent_db_id,
                kind=node.kind,
                name=node.name,
                qual_type=node.qual_type,
                operator_code=node.operator_code,
                value_literal=node.value_literal,
                file_path=node.file_path,
                start_line=node.start_line,
                start_col=node.start_col,
                end_line=node.end_line,
                end_col=node.end_col,
                source_snippet=node.source_snippet,
            )
            self.db.add(ast_row)
            self.db.flush()
            ast_uid_to_db_id[node.uid] = ast_row.id

        # 3. Persist CFG, DDG, CDG per function
        total_cfg_nodes = 0
        total_ddg_edges = 0
        cdg_edge_count = 0

        for fn in result.functions:
            if not fn.has_body:
                continue
            fn_db_id = fn_uid_to_db_id[fn.uid]
            cfg = result.cfgs.get(fn.uid)

            if cfg:
                cfg_label_to_db_id: dict[str, str] = {}
                for blk in cfg.blocks:
                    cnode = CFGNode(
                        analysis_run_id=run.id,
                        function_id=fn_db_id,
                        block_label=blk.block_label,
                        node_type=blk.node_type,
                        statements_json=blk.statements,
                        terminator_text=blk.terminator_text,
                        start_line=blk.start_line,
                        end_line=blk.end_line,
                        is_reachable=blk.is_reachable,
                    )
                    self.db.add(cnode)
                    self.db.flush()
                    cfg_label_to_db_id[blk.block_label] = cnode.id
                    total_cfg_nodes += 1

                for edge in cfg.edges:
                    src_id = cfg_label_to_db_id.get(edge.source_label)
                    dst_id = cfg_label_to_db_id.get(edge.target_label)
                    if src_id and dst_id:
                        self.db.add(
                            CFGEdge(
                                analysis_run_id=run.id,
                                function_id=fn_db_id,
                                source_node_id=src_id,
                                target_node_id=dst_id,
                                edge_kind=edge.edge_kind,
                                condition_text=edge.condition_text,
                            )
                        )

                cdg_edges = build_cdg_for_function(cfg)
                cdg_edge_count += len(cdg_edges)

            # Build DDG (def-use)
            d_nodes, d_edges = build_ddg_for_function(fn, cfg, ast_by_fn_uid.get(fn.uid, []))
            d_uid_to_db_id: dict[str, str] = {}
            for dn in d_nodes:
                row = DependencyNode(
                    analysis_run_id=run.id,
                    function_id=fn_db_id,
                    source_file_id=file_id_by_path.get(dn.file_path),
                    var_name=dn.var_name,
                    var_type=dn.var_type,
                    kind=dn.kind,
                    line=dn.line,
                    col=dn.col,
                    ast_node_id=ast_uid_to_db_id.get(dn.ast_node_uid or ""),
                    expression_text=dn.expression_text,
                )
                self.db.add(row)
                self.db.flush()
                d_uid_to_db_id[dn.uid] = row.id

            for de in d_edges:
                src_d = d_uid_to_db_id.get(de.from_node_uid)
                dst_d = d_uid_to_db_id.get(de.to_node_uid)
                if src_d and dst_d:
                    self.db.add(
                        DependencyEdge(
                            analysis_run_id=run.id,
                            function_id=fn_db_id,
                            from_node_id=src_d,
                            to_node_id=dst_d,
                            dep_kind=de.dep_kind,
                            variable_name=de.variable_name,
                            from_line=de.from_line,
                            to_line=de.to_line,
                        )
                    )
                    total_ddg_edges += 1

        # 4. Persist project-wide Call Graph
        cg_nodes, cg_edges = build_call_graph(result.functions, result.call_sites)
        cg_uid_to_db_id: dict[str, str] = {}
        for cn in cg_nodes:
            row = CallGraphNode(
                analysis_run_id=run.id,
                function_id=fn_uid_to_db_id.get(cn.function_uid or ""),
                symbol_name=cn.symbol_name,
                qualified_name=cn.qualified_name,
                file_path=cn.file_path,
                start_line=cn.start_line,
                is_external=cn.is_external,
                resolution_status=cn.resolution_status,
            )
            self.db.add(row)
            self.db.flush()
            cg_uid_to_db_id[cn.uid] = row.id

        for ce in cg_edges:
            src_c = cg_uid_to_db_id.get(ce.caller_node_uid)
            dst_c = cg_uid_to_db_id.get(ce.callee_node_uid)
            if src_c and dst_c:
                self.db.add(
                    CallGraphEdge(
                        analysis_run_id=run.id,
                        caller_node_id=src_c,
                        callee_node_id=dst_c,
                        call_line=ce.call_line,
                        call_col=ce.call_col,
                        call_expr_text=ce.call_expr_text,
                    )
                )

        run.status = "COMPLETED_WITH_ERRORS" if result.has_errors else "COMPLETED"
        run.completed_at = datetime.now(timezone.utc)
        run.summary_json = {
            "function_count": len([f for f in result.functions if f.has_body]),
            "ast_node_count": len(result.ast_nodes),
            "cfg_block_count": total_cfg_nodes,
            "ddg_edge_count": total_ddg_edges,
            "cdg_edge_count": cdg_edge_count,
            "call_graph_nodes": len(cg_nodes),
            "call_graph_edges": len(cg_edges),
            "diagnostic_count": len(result.diagnostics),
            "has_compiler_errors": result.has_errors,
        }
        self.audit.record(
            entity_type="analysis_run",
            entity_id=run.id,
            event_type="static_analysis_completed",
            to_state=run.status,
            details=run.summary_json,
        )
        self.db.commit()
        self.db.refresh(run)
        return run
