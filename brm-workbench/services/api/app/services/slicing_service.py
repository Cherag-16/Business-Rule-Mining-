"""Service orchestrating decision candidate detection, backward slicing, and evidence construction."""

from __future__ import annotations

import uuid
from pathlib import Path
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang.models import ParsedASTNode, ParsedCFGBlock, ParsedCFGEdge, ParsedFunction, ParsedFunctionCFG, ParsedParameter  # noqa: E402
from analysis.graphs import build_cdg_for_function  # noqa: E402
from analysis.graphs.models import CallGraphEdgeData, CallGraphNodeData, ControlDependenceEdge, DependencyEdgeData, DependencyNodeData  # noqa: E402
from analysis.slicing import (  # noqa: E402
    build_evidence_package,
    compute_backward_slice,
    detect_candidates,
)
from analysis.slicing.models import RuleCandidateData  # noqa: E402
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
    EvidenceItem,
    EvidencePackage,
    ProgramSlice,
    RuleCandidate,
    SourceFile,
    SourceFunction,
)
from ..db.repositories import AnalysisRepository  # noqa: E402


class SlicingService:
    """Reconstructs structural IR from DB and persists candidates, slices, and evidence packages."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.analysis_repo = AnalysisRepository(db)

    def _load_ir(self, analysis_run_id: str):
        run = self.analysis_repo.get(analysis_run_id)
        if run is None:
            raise LookupError(f"Analysis run '{analysis_run_id}' not found.")

        source_lines_by_file: dict[str, list[str]] = {}
        if run.project_id:
            sfs = list(self.db.scalars(select(SourceFile).where(SourceFile.project_id == run.project_id)).all())
            for sf in sfs:
                source_lines_by_file[sf.relative_path] = sf.content.splitlines()
        elif run.benchmark_case_id:
            bc = self.db.get(BenchmarkCase, run.benchmark_case_id)
            if bc:
                source_lines_by_file[bc.file_name] = bc.source_code.splitlines()

        fn_rows = self.analysis_repo.list_functions(analysis_run_id)
        functions: list[ParsedFunction] = []
        for fr in fn_rows:
            params = [
                ParsedParameter(
                    name=p.get("name", ""),
                    qual_type=p.get("qual_type", ""),
                    line=int(p.get("line") or 0),
                    col=int(p.get("col") or 0),
                )
                for p in (fr.parameters_json or [])
            ]
            # Check if CFG nodes exist -> has_body
            cfg_nodes_db = self.analysis_repo.list_cfg_nodes(analysis_run_id, fr.id)
            functions.append(
                ParsedFunction(
                    uid=fr.id,
                    clang_node_id=fr.id,
                    file_path=fr.file_path,
                    name=fr.name,
                    qualified_name=fr.qualified_name,
                    return_type=fr.return_type,
                    signature=fr.signature,
                    parameters=params,
                    start_line=fr.start_line,
                    start_col=fr.start_col,
                    end_line=fr.end_line,
                    end_col=fr.end_col,
                    is_method=fr.is_method,
                    class_name=fr.class_name,
                    has_body=len(cfg_nodes_db) > 0,
                )
            )

        ast_rows = self.analysis_repo.list_ast_nodes(analysis_run_id)
        ast_nodes: list[ParsedASTNode] = []
        for ar in ast_rows:
            if ar.kind == "CompoundStmt" and ar.function_id:
                for fn in functions:
                    if fn.uid == ar.function_id:
                        fn.has_body = True
            node = ParsedASTNode(
                uid=ar.id,
                clang_node_id=ar.clang_node_id,
                parent_uid=ar.parent_id,
                kind=ar.kind,
                name=ar.name,
                qual_type=ar.qual_type,
                operator_code=ar.operator_code,
                value_literal=ar.value_literal,
                file_path=ar.file_path,
                start_line=ar.start_line,
                start_col=ar.start_col,
                end_line=ar.end_line,
                end_col=ar.end_col,
                source_snippet=ar.source_snippet,
            )
            setattr(node, "function_uid", ar.function_id)
            ast_nodes.append(node)

        cfgs: dict[str, ParsedFunctionCFG] = {}
        cdg_edges: list[ControlDependenceEdge] = []
        for fn in functions:
            cn_rows = self.analysis_repo.list_cfg_nodes(analysis_run_id, fn.uid)
            if not cn_rows:
                continue
            ce_rows = self.analysis_repo.list_cfg_edges(analysis_run_id, fn.uid)
            id_to_lbl = {r.id: r.block_label for r in cn_rows}
            preds_by_lbl: dict[str, list[str]] = {r.block_label: [] for r in cn_rows}
            succs_by_lbl: dict[str, list[str]] = {r.block_label: [] for r in cn_rows}
            parsed_edges: list[ParsedCFGEdge] = []
            for er in ce_rows:
                sl = id_to_lbl.get(er.source_node_id)
                tl = id_to_lbl.get(er.target_node_id)
                if sl and tl:
                    succs_by_lbl[sl].append(tl)
                    preds_by_lbl[tl].append(sl)
                    parsed_edges.append(
                        ParsedCFGEdge(
                            source_label=sl,
                            target_label=tl,
                            edge_kind=er.edge_kind,
                            condition_text=er.condition_text,
                        )
                    )
            blocks = [
                ParsedCFGBlock(
                    block_label=r.block_label,
                    node_type=r.node_type,
                    statements=r.statements_json,
                    terminator_text=r.terminator_text,
                    preds=preds_by_lbl[r.block_label],
                    succs=succs_by_lbl[r.block_label],
                    start_line=r.start_line,
                    end_line=r.end_line,
                    is_reachable=r.is_reachable,
                )
                for r in cn_rows
            ]
            fcfg = ParsedFunctionCFG(
                function_uid=fn.uid,
                function_name=fn.name,
                qualified_name=fn.qualified_name,
                blocks=blocks,
                edges=parsed_edges,
            )
            cfgs[fn.uid] = fcfg
            cdg_edges.extend(build_cdg_for_function(fcfg))

        dn_rows = self.analysis_repo.list_ddg_nodes(analysis_run_id)
        ddg_nodes = [
            DependencyNodeData(
                uid=r.id,
                function_uid=r.function_id,
                file_path="",
                var_name=r.var_name,
                var_type=r.var_type,
                kind=r.kind,
                line=r.line,
                col=r.col,
                ast_node_uid=r.ast_node_id,
                expression_text=r.expression_text,
            )
            for r in dn_rows
        ]
        de_rows = self.analysis_repo.list_ddg_edges(analysis_run_id)
        ddg_edges = [
            DependencyEdgeData(
                function_uid=r.function_id,
                from_node_uid=r.from_node_id,
                to_node_uid=r.to_node_id,
                dep_kind=r.dep_kind,
                variable_name=r.variable_name,
                from_line=r.from_line,
                to_line=r.to_line,
            )
            for r in de_rows
        ]

        cgn_rows = self.analysis_repo.list_cg_nodes(analysis_run_id)
        cg_nodes = [
            CallGraphNodeData(
                uid=r.id,
                function_uid=r.function_id,
                symbol_name=r.symbol_name,
                qualified_name=r.qualified_name,
                file_path=r.file_path,
                start_line=r.start_line,
                is_external=r.is_external,
                resolution_status=r.resolution_status,
            )
            for r in cgn_rows
        ]
        cge_rows = self.analysis_repo.list_cg_edges(analysis_run_id)
        cg_edges = [
            CallGraphEdgeData(
                caller_node_uid=r.caller_node_id,
                callee_node_uid=r.callee_node_id,
                call_line=r.call_line,
                call_col=r.call_col,
                call_expr_text=r.call_expr_text,
            )
            for r in cge_rows
        ]

        return functions, ast_nodes, cfgs, ddg_nodes, ddg_edges, cdg_edges, cg_nodes, cg_edges, source_lines_by_file

    def detect_and_build_evidence(self, analysis_run_id: str) -> tuple[list[RuleCandidate], list[EvidencePackage]]:
        """Detect candidates Di, slice each, and build S1..Sn evidence packages (idempotent per run)."""
        existing_cands = list(
            self.db.scalars(
                select(RuleCandidate)
                .where(RuleCandidate.analysis_run_id == analysis_run_id)
                .order_by(RuleCandidate.start_line.asc())
            ).all()
        )
        if existing_cands:
            existing_evs = list(
                self.db.scalars(
                    select(EvidencePackage)
                    .where(EvidencePackage.analysis_run_id == analysis_run_id)
                    .order_by(EvidencePackage.start_line.asc())
                ).all()
            )
            return existing_cands, existing_evs

        functions, ast_nodes, cfgs, ddg_nodes, ddg_edges, cdg_edges, cg_nodes, cg_edges, source_lines = self._load_ir(
            analysis_run_id
        )
        candidates = detect_candidates(functions, ast_nodes, cfgs, source_lines)

        db_cands: list[RuleCandidate] = []
        db_evs: list[EvidencePackage] = []

        for idx, cand in enumerate(candidates, start=1):
            c_row = RuleCandidate(
                id=cand.uid,
                analysis_run_id=analysis_run_id,
                function_id=cand.function_uid,
                candidate_code=cand.candidate_code,
                detection_kind=cand.detection_kind,
                detection_reason=cand.detection_reason,
                condition_text=cand.condition_text,
                action_text=cand.action_text,
                source_file=cand.source_file,
                start_line=cand.start_line,
                start_col=cand.start_col,
                end_line=cand.end_line,
                end_col=cand.end_col,
                structural_confidence=cand.structural_confidence,
                operators_json=cand.operators,
                constants_json=cand.constants,
                variables_json=cand.variables,
            )
            self.db.add(c_row)
            self.db.flush()
            db_cands.append(c_row)

            sl_data = compute_backward_slice(
                functions=functions,
                ast_nodes=ast_nodes,
                cfgs=cfgs,
                ddg_nodes=ddg_nodes,
                ddg_edges=ddg_edges,
                cdg_edges=cdg_edges,
                cg_nodes=cg_nodes,
                cg_edges=cg_edges,
                source_lines_by_file=source_lines,
                function_uid=cand.function_uid,
                criterion_line=cand.action_start_line or cand.start_line,
                candidate=cand,
            )
            sl_row = ProgramSlice(
                id=sl_data.uid,
                analysis_run_id=analysis_run_id,
                candidate_id=c_row.id,
                function_id=cand.function_uid,
                criterion_line=sl_data.criterion_line,
                criterion_variable=sl_data.criterion_variable,
                direction=sl_data.direction,
                included_lines_json=sl_data.included_lines,
                excluded_lines_json=sl_data.excluded_lines,
                slice_code=sl_data.slice_code,
                effective_path_condition=sl_data.effective_path_condition,
                dependency_edges_json=sl_data.dependency_edges,
                original_line_count=sl_data.original_line_count,
                sliced_line_count=sl_data.sliced_line_count,
                original_token_count=sl_data.original_token_count,
                sliced_token_count=sl_data.sliced_token_count,
                line_context_reduction=sl_data.line_context_reduction,
                token_context_reduction=sl_data.token_context_reduction,
                approximation_note=sl_data.approximation_note,
            )
            self.db.add(sl_row)
            self.db.flush()

            ev_data = build_evidence_package(
                candidate=cand,
                program_slice=sl_data,
                cg_nodes=cg_nodes,
                cg_edges=cg_edges,
                source_lines_by_file=source_lines,
                package_index=idx,
            )
            ev_row = EvidencePackage(
                id=ev_data.uid,
                analysis_run_id=analysis_run_id,
                candidate_id=c_row.id,
                slice_id=sl_row.id,
                package_code=ev_data.package_code,
                function_name=ev_data.function_name,
                file_path=ev_data.file_path,
                start_line=ev_data.start_line,
                end_line=ev_data.end_line,
                condition_text=ev_data.condition_text,
                action_text=ev_data.action_text,
                dependencies_json=ev_data.dependencies,
                call_relationships_json=ev_data.call_relationships,
                payload_json=ev_data.payload,
                source_hash=ev_data.source_hash,
            )
            self.db.add(ev_row)
            self.db.flush()

            for item in ev_data.items:
                self.db.add(
                    EvidenceItem(
                        evidence_package_id=ev_row.id,
                        evidence_id=item.evidence_id,
                        source_file=item.source_file,
                        start_line=item.start_line,
                        end_line=item.end_line,
                        start_col=item.start_col,
                        end_col=item.end_col,
                        content=item.content,
                        role=item.role,
                    )
                )
            db_evs.append(ev_row)

        self.db.commit()
        return db_cands, db_evs

    def compute_custom_slice(
        self,
        analysis_run_id: str,
        function_id: str | None = None,
        candidate_id: str | None = None,
        criterion_line: int | None = None,
        criterion_variable: str | None = None,
        direction: str = "backward",
    ) -> ProgramSlice:
        functions, ast_nodes, cfgs, ddg_nodes, ddg_edges, cdg_edges, cg_nodes, cg_edges, source_lines = self._load_ir(
            analysis_run_id
        )
        cand_data: RuleCandidateData | None = None
        if candidate_id:
            crow = self.db.get(RuleCandidate, candidate_id)
            if crow is None or crow.analysis_run_id != analysis_run_id:
                raise LookupError(f"Rule candidate '{candidate_id}' not found.")
            function_id = crow.function_id
            criterion_line = criterion_line or crow.start_line
            cand_data = RuleCandidateData(
                uid=crow.id,
                function_uid=crow.function_id,
                function_name="",
                candidate_code=crow.candidate_code,
                detection_kind=crow.detection_kind,
                detection_reason=crow.detection_reason,
                condition_text=crow.condition_text,
                action_text=crow.action_text,
                source_file=crow.source_file,
                start_line=crow.start_line,
                start_col=crow.start_col,
                end_line=crow.end_line,
                end_col=crow.end_col,
                condition_start_line=crow.start_line,
                condition_end_line=crow.start_line,
                action_start_line=crow.end_line,
                action_end_line=crow.end_line,
                structural_confidence=crow.structural_confidence,
                operators=crow.operators_json,
                constants=crow.constants_json,
                variables=crow.variables_json,
            )

        if not function_id:
            # Infer function from criterion_line
            if criterion_line:
                for fn in functions:
                    if fn.has_body and fn.start_line <= criterion_line <= fn.end_line:
                        function_id = fn.uid
                        break
            if not function_id:
                body_fns = [f for f in functions if f.has_body]
                if not body_fns:
                    raise ValueError("No analyzed function bodies available for slicing.")
                function_id = body_fns[0].uid

        target_fn = next((f for f in functions if f.uid == function_id), None)
        if target_fn is None:
            raise LookupError(f"Function '{function_id}' not found in analysis run.")

        line_to_slice = criterion_line or target_fn.end_line
        sl_data = compute_backward_slice(
            functions=functions,
            ast_nodes=ast_nodes,
            cfgs=cfgs,
            ddg_nodes=ddg_nodes,
            ddg_edges=ddg_edges,
            cdg_edges=cdg_edges,
            cg_nodes=cg_nodes,
            cg_edges=cg_edges,
            source_lines_by_file=source_lines,
            function_uid=function_id,
            criterion_line=line_to_slice,
            criterion_variable=criterion_variable,
            candidate=cand_data,
            direction=direction,
        )

        row = ProgramSlice(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            candidate_id=candidate_id,
            function_id=function_id,
            criterion_line=sl_data.criterion_line,
            criterion_variable=sl_data.criterion_variable,
            direction=sl_data.direction,
            included_lines_json=sl_data.included_lines,
            excluded_lines_json=sl_data.excluded_lines,
            slice_code=sl_data.slice_code,
            effective_path_condition=sl_data.effective_path_condition,
            dependency_edges_json=sl_data.dependency_edges,
            original_line_count=sl_data.original_line_count,
            sliced_line_count=sl_data.sliced_line_count,
            original_token_count=sl_data.original_token_count,
            sliced_token_count=sl_data.sliced_token_count,
            line_context_reduction=sl_data.line_context_reduction,
            token_context_reduction=sl_data.token_context_reduction,
            approximation_note=sl_data.approximation_note,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row
