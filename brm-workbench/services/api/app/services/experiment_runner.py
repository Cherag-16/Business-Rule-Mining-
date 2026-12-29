"""Strict Research Execution Engine & State Machine (Modules K & L, Section VIII.H & Appendix B)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from prompts import get_frozen_prompt, render_prompt_payload  # noqa: E402
from ..core.config import Settings  # noqa: E402
from ..core.logging import get_logger  # noqa: E402
from ..core.security import sha256_json  # noqa: E402
from ..db.models import (  # noqa: E402
    BenchmarkCase,
    BenchmarkVersion,
    EvaluationMetric,
    EvidenceItem,
    EvidencePackage,
    ExperimentRecord,
    ModelCall,
    Prediction,
    RuleCandidate,
    ValidationResult,
)
from ..db.repositories import AuditRepository  # noqa: E402
from ..llm import LLMCallRequest, LLMProvider, SimulationForbiddenError, build_llm_provider  # noqa: E402
from .analysis_service import AnalysisService  # noqa: E402
from .benchmark_service import BenchmarkService  # noqa: E402
from .rule_service import RuleExtractionService  # noqa: E402
from .slicing_service import SlicingService  # noqa: E402
from .validator import DeterministicRuleValidator, canonicalize_condition, extract_constants_and_operators, normalize_action_text  # noqa: E402

logger = get_logger("brm_workbench.experiment")

VALID_TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"PREFLIGHT", "INVALID"},
    "PREFLIGHT": {"RUNNING", "INVALID"},
    "RUNNING": {"EVALUATED", "INVALID"},
    "EVALUATED": {"VALID", "INVALID", "SUPERSEDED"},
    "VALID": {"SUPERSEDED"},
    "INVALID": set(),
    "SUPERSEDED": set(),
}


def compute_metrics_summary(
    *,
    tp: int,
    fp: int,
    fn: int,
    total_predictions: int,
    total_ground_truth: int,
    supported_count: int,
    unsupported_count: int,
    correct_class_count: int,
    evaluated_class_count: int,
    line_crs: list[float],
    token_crs: list[float],
    latencies: list[float],
    total_tokens: int,
    total_cost: float | None,
) -> dict[str, float | int | None]:
    """Compute Eq. (7)-(16) from exact case-level counts. Returns None (Unavailable) on zero denominators."""
    precision = (tp / (tp + fp)) if (tp + fp) > 0 else None
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else None
    f1 = (2 * precision * recall / (precision + recall)) if (precision is not None and recall is not None and (precision + recall) > 0) else None
    traceability = (supported_count / total_predictions) if total_predictions > 0 else None
    unsupported_rate = (unsupported_count / total_predictions) if total_predictions > 0 else None
    line_cr = (sum(line_crs) / len(line_crs)) if line_crs else None
    token_cr = (sum(token_crs) / len(token_crs)) if token_crs else None
    token_efficiency = (tp / total_tokens) if total_tokens > 0 else None
    class_acc = (correct_class_count / evaluated_class_count) if evaluated_class_count > 0 else None
    avg_lat = (sum(latencies) / len(latencies)) if latencies else None

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "total_predictions": total_predictions,
        "total_ground_truth": total_ground_truth,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
        "traceability": round(traceability, 4) if traceability is not None else None,
        "unsupported_rate": round(unsupported_rate, 4) if unsupported_rate is not None else None,
        "line_context_reduction": round(line_cr, 4) if line_cr is not None else None,
        "token_context_reduction": round(token_cr, 4) if token_cr is not None else None,
        "token_efficiency": round(token_efficiency, 6) if token_efficiency is not None else None,
        "classification_accuracy": round(class_acc, 4) if class_acc is not None else None,
        "avg_latency_ms": round(avg_lat, 2) if avg_lat is not None else None,
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 6) if total_cost is not None else None,
    }


class ExperimentRunnerService:
    """Executes benchmark experiments under the strict CREATED->PREFLIGHT->RUNNING->EVALUATED->VALID state machine."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.audit = AuditRepository(db)
        self.validator = DeterministicRuleValidator()

    def _transition(self, exp: ExperimentRecord, to_state: str, reason: str | None = None, details: dict | None = None) -> None:
        cur = exp.state
        if to_state not in VALID_TRANSITIONS.get(cur, set()):
            raise RuntimeError(f"Illegal experiment state transition: {cur} -> {to_state}")
        exp.state = to_state
        if reason and to_state == "INVALID":
            exp.invalid_reason = reason
        self.audit.record(
            entity_type="experiment",
            entity_id=exp.id,
            event_type="state_transition",
            from_state=cur,
            to_state=to_state,
            details={"reason": reason, **(details or {})},
        )
        self.db.flush()

    def create_experiment(
        self,
        *,
        name: str,
        benchmark_version: str,
        mode: str,
        ablation_code: str | None,
        execution_mode: str,
        provider: str | None,
        model_id: str | None,
        temperature: float = 0.0,
        case_codes: list[str] | None = None,
    ) -> ExperimentRecord:
        bench_svc = BenchmarkService(self.db, self.settings)
        bv = bench_svc.get_version_or_raise(benchmark_version)

        rule_svc = RuleExtractionService(self.db, self.settings)
        prompt_row = None if mode == "static_only" else rule_svc.ensure_prompt_version(mode, ablation_code)

        if mode == "static_only":
            eff_provider = "none"
            eff_model = "static-deterministic"
        else:
            eff_provider = (provider or self.settings.llm_provider).strip().lower()
            eff_model = (model_id or self.settings.llm_model_id).strip()

        exp = ExperimentRecord(
            name=name.strip(),
            benchmark_version_id=bv.id,
            project_id=None,
            mode=mode,
            ablation_code=ablation_code,
            execution_mode=execution_mode,
            state="CREATED",
            provider=eff_provider,
            model_id=eff_model,
            prompt_version_id=prompt_row.id if prompt_row else None,
            temperature=temperature,
            analyzer_version=self.settings.analyzer_version,
            evaluator_version=self.settings.evaluator_version,
            source_hash=bv.source_hash,
            ground_truth_hash=bv.ground_truth_hash,
            config_json={
                "benchmark_version": bv.version,
                "case_codes": case_codes or [],
                "is_official_benchmark": bv.is_official_benchmark,
            },
        )
        self.db.add(exp)
        self.db.flush()
        self.audit.record(
            entity_type="experiment",
            entity_id=exp.id,
            event_type="experiment_created",
            to_state="CREATED",
            details={"mode": mode, "execution_mode": execution_mode, "benchmark": bv.version},
        )
        self.db.commit()
        self.db.refresh(exp)
        return exp

    def supersede_experiment(self, old_id: str, new_id: str | None = None) -> ExperimentRecord:
        exp = self.db.get(ExperimentRecord, old_id)
        if exp is None:
            raise LookupError(f"Experiment '{old_id}' not found.")
        if exp.state not in ("VALID", "EVALUATED"):
            raise ValueError(f"Only VALID or EVALUATED experiments can be marked SUPERSEDED (current: {exp.state}).")
        exp.superseded_by_id = new_id
        self._transition(exp, "SUPERSEDED", reason="Superseded by newer experiment configuration.", details={"superseded_by": new_id})
        self.db.commit()
        self.db.refresh(exp)
        return exp

    async def execute_experiment(
        self,
        experiment_id: str,
        transport: httpx.AsyncBaseTransport | None = None,
        override_provider: LLMProvider | None = None,
    ) -> ExperimentRecord:
        """
        Execute all stages of a benchmark experiment with strict PREFLIGHT -> RUNNING -> EVALUATED -> VALID|INVALID checks.
        """
        exp = self.db.get(ExperimentRecord, experiment_id)
        if exp is None:
            raise LookupError(f"Experiment '{experiment_id}' not found.")
        if exp.state != "CREATED":
            raise ValueError(f"Experiment '{experiment_id}' is in state '{exp.state}', expected 'CREATED'.")

        self._transition(exp, "PREFLIGHT")
        exp.started_at = datetime.now(timezone.utc)
        self.db.commit()

        bv = self.db.get(BenchmarkVersion, exp.benchmark_version_id) if exp.benchmark_version_id else None
        if bv is None:
            self._transition(exp, "INVALID", reason="Missing benchmark version scope.")
            exp.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return exp

        # 1. Preflight check: benchmark integrity & cases
        bench_svc = BenchmarkService(self.db, self.settings)
        if bv.validation_status != "PASSED":
            report = bench_svc.validate_version(bv.version, run_clang_compile_check=True)
            if not report.get("passed"):
                self._transition(exp, "INVALID", reason="Benchmark failed 5-point validation integrity check.")
                exp.completed_at = datetime.now(timezone.utc)
                self.db.commit()
                return exp

        filter_codes = set((exp.config_json or {}).get("case_codes") or [])
        all_cases = list(
            self.db.scalars(
                select(BenchmarkCase)
                .options(joinedload(BenchmarkCase.ground_truth_rules))
                .where(BenchmarkCase.benchmark_version_id == bv.id)
                .order_by(BenchmarkCase.case_code.asc())
            ).unique().all()
        )
        cases = [c for c in all_cases if (not filter_codes or c.case_code in filter_codes)]
        if not cases:
            self._transition(exp, "INVALID", reason="No benchmark cases matched experiment scope.")
            exp.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return exp

        # 2. Preflight check: LLM provider & connectivity in research mode
        provider: LLMProvider | None = override_provider
        if exp.mode != "static_only":
            try:
                if provider is None:
                    provider = build_llm_provider(
                        self.settings,
                        provider_name=exp.provider,
                        model_id=exp.model_id,
                        execution_mode=exp.execution_mode,
                        transport=transport,
                    )
            except (SimulationForbiddenError, ValueError) as exc:
                self._transition(exp, "INVALID", reason=str(exc))
                exp.completed_at = datetime.now(timezone.utc)
                self.db.commit()
                return exp

            if exp.execution_mode == "research":
                ok, conn_msg = await provider.verify_connectivity()
                if not ok:
                    self._transition(exp, "INVALID", reason=f"Research preflight connectivity check failed: {conn_msg}")
                    exp.completed_at = datetime.now(timezone.utc)
                    self.db.commit()
                    return exp

        # 3. Structural pre-pass (for static_only & hybrid / A1..A4) to determine exact expected_calls
        analysis_svc = AnalysisService(self.db, self.settings)
        slicing_svc = SlicingService(self.db)
        rule_svc = RuleExtractionService(self.db, self.settings)

        case_artifacts: dict[str, dict] = {}
        expected_calls = 0

        for c in cases:
            if exp.mode == "llm_only":
                expected_calls += 1
                case_artifacts[c.id] = {"cands": [], "evs": {}, "slices": {}, "ev_items": {}}
                continue

            ar = analysis_svc.run_analysis(benchmark_case_id=c.id)
            if ar.status == "FAILED":
                self._transition(exp, "INVALID", reason=f"Clang static analysis failed for case {c.case_code}.")
                exp.completed_at = datetime.now(timezone.utc)
                self.db.commit()
                return exp

            cands, evs = slicing_svc.detect_and_build_evidence(ar.id)
            ev_by_cand = {e.candidate_id: e for e in evs}
            ev_items_by_pkg: dict[str, tuple[EvidencePackage, list[EvidenceItem]]] = {}
            slices_by_cand: dict[str, dict] = {}
            for ev in evs:
                items = list(self.db.scalars(select(EvidenceItem).where(EvidenceItem.evidence_package_id == ev.id)).all())
                ev_items_by_pkg[ev.id] = (ev, items)
                sl = self.db.get(
                    __import__("app.db.models", fromlist=["ProgramSlice"]).ProgramSlice, ev.slice_id
                )
                if sl:
                    slices_by_cand[ev.candidate_id] = {
                        "line_cr": sl.line_context_reduction,
                        "token_cr": sl.token_context_reduction,
                    }

            if exp.mode != "static_only":
                expected_calls += len(cands)

            case_artifacts[c.id] = {
                "analysis_run": ar,
                "cands": cands,
                "evs": ev_by_cand,
                "ev_items": ev_items_by_pkg,
                "slices": slices_by_cand,
            }

        exp.expected_calls = expected_calls
        self._transition(exp, "RUNNING", details={"expected_calls": expected_calls, "cases": len(cases)})
        self.db.commit()

        # 4. Execute calls & collect predictions
        spec = None if exp.mode == "static_only" else get_frozen_prompt(exp.mode, exp.ablation_code)
        call_counter = 0
        line_crs: list[float] = []
        token_crs: list[float] = []
        latencies: list[float] = []
        total_tokens = 0
        total_cost = 0.0
        cost_known = False

        for c in cases:
            art = case_artifacts[c.id]
            cands: list[RuleCandidate] = art["cands"]
            ev_by_cand: dict[str, EvidencePackage] = art["evs"]
            ev_items_map: dict[str, tuple[EvidencePackage, list[EvidenceItem]]] = art["ev_items"]
            for sl_metrics in art["slices"].values():
                line_crs.append(sl_metrics["line_cr"])
                token_crs.append(sl_metrics["token_cr"])

            case_preds: list[Prediction] = []

            if exp.mode == "static_only":
                for idx, cand in enumerate(cands, start=1):
                    ev = ev_by_cand.get(cand.id)
                    ev_ids = [it["id"] for it in (ev.payload_json.get("relevant_slice") or [])] if ev else []
                    pred = rule_svc._persist_prediction(
                        exp=exp,
                        benchmark_case_id=c.id,
                        model_call_id=None,
                        cand=cand,
                        ev=ev,
                        rule_code=f"{c.case_code}-S{idx}",
                        nl_rule=f"When {cand.condition_text}, execute {cand.action_text}.",
                        rule_type="Behavioral",
                        norm_cond=canonicalize_condition(cand.condition_text),
                        norm_act=normalize_action_text(cand.action_text),
                        constants=cand.constants_json,
                        source_file=cand.source_file,
                        start_line=cand.start_line,
                        end_line=cand.end_line,
                        evidence_ids=ev_ids,
                        unsupported=[],
                        support_score=1.0 if ev_ids else 0.0,
                        raw_obj={"source": "static_only", "candidate": cand.candidate_code},
                    )
                    case_preds.append(pred)

            elif exp.mode == "llm_only":
                assert provider is not None and spec is not None
                user_prompt = render_prompt_payload(spec, raw_source=c.source_code, file_path=c.file_name)
                req = LLMCallRequest(
                    system_prompt=spec.system_prompt,
                    user_prompt=user_prompt,
                    prompt_version=spec.version,
                    temperature=exp.temperature,
                    timeout_seconds=self.settings.llm_timeout_seconds,
                    max_retries=self.settings.llm_max_retries,
                    metadata={"mode": "llm_only", "file": c.file_name, "lines": [1, c.line_count]},
                )
                res = await provider.generate_structured_rules(req)
                mc = rule_svc._persist_model_call(exp.id, c.id, None, None, call_counter, res)
                call_counter += 1
                latencies.append(res.latency_ms)
                if res.input_tokens is not None or res.output_tokens is not None:
                    total_tokens += (res.input_tokens or 0) + (res.output_tokens or 0)
                if res.estimated_cost_usd is not None:
                    total_cost += res.estimated_cost_usd
                    cost_known = True

                if res.is_simulated:
                    exp.simulated_calls += 1
                if res.call_status == "success":
                    if not res.is_simulated:
                        exp.successful_live_calls += 1
                    for r_idx, r_item in enumerate(res.parsed_rules, start=1):
                        pred = rule_svc._persist_prediction(
                            exp=exp,
                            benchmark_case_id=c.id,
                            model_call_id=mc.id,
                            cand=None,
                            ev=None,
                            rule_code=r_item.rule_id or f"{c.case_code}-L{r_idx}",
                            nl_rule=r_item.natural_language_rule,
                            rule_type=r_item.rule_type,
                            norm_cond=canonicalize_condition(r_item.condition),
                            norm_act=normalize_action_text(r_item.action),
                            constants=r_item.constants or extract_constants_and_operators(r_item.condition)[0],
                            source_file=r_item.source_file or c.file_name,
                            start_line=r_item.start_line or 1,
                            end_line=r_item.end_line or c.line_count,
                            evidence_ids=r_item.evidence_ids,
                            unsupported=r_item.unsupported_assumptions,
                            support_score=0.0,
                            raw_obj=r_item.model_dump(),
                        )
                        case_preds.append(pred)
                else:
                    exp.failed_calls += 1

            else:
                # Hybrid or A1..A4
                assert provider is not None and spec is not None
                for cand in cands:
                    ev = ev_by_cand.get(cand.id)
                    ev_payload = dict(ev.payload_json) if ev else {}
                    if exp.ablation_code == "A2":
                        ev_payload.pop("dependencies", None)
                        ev_payload.pop("call_relationships", None)
                    elif exp.ablation_code == "A3":
                        ev_payload.pop("evidence_ids", None)

                    slice_txt = "\n".join(it.get("code", "") for it in (ev_payload.get("relevant_slice") or []))
                    user_prompt = render_prompt_payload(
                        spec,
                        evidence_payload=ev_payload,
                        raw_source=c.source_code if exp.ablation_code == "A1" else "",
                        file_path=c.file_name,
                        slice_code=slice_txt,
                    )
                    req = LLMCallRequest(
                        system_prompt=spec.system_prompt,
                        user_prompt=user_prompt,
                        prompt_version=spec.version,
                        temperature=exp.temperature,
                        timeout_seconds=self.settings.llm_timeout_seconds,
                        max_retries=self.settings.llm_max_retries,
                        metadata={
                            "mode": exp.mode,
                            "rule_candidate": cand.candidate_code,
                            "condition": cand.condition_text,
                            "action": cand.action_text,
                            "constants": cand.constants_json,
                            "file": c.file_name,
                            "lines": [cand.start_line, cand.end_line],
                            "evidence_ids": ev_payload.get("evidence_ids", []),
                        },
                    )
                    res = await provider.generate_structured_rules(req)
                    mc = rule_svc._persist_model_call(exp.id, c.id, cand.id, ev.id if ev else None, call_counter, res)
                    call_counter += 1
                    latencies.append(res.latency_ms)
                    if res.input_tokens is not None or res.output_tokens is not None:
                        total_tokens += (res.input_tokens or 0) + (res.output_tokens or 0)
                    if res.estimated_cost_usd is not None:
                        total_cost += res.estimated_cost_usd
                        cost_known = True

                    if res.is_simulated:
                        exp.simulated_calls += 1
                    if res.call_status == "success":
                        if not res.is_simulated:
                            exp.successful_live_calls += 1
                        valid_ids = {it["id"] for it in (ev_payload.get("relevant_slice") or [])}
                        for r_idx, r_item in enumerate(res.parsed_rules, start=1):
                            cited = [eid for eid in r_item.evidence_ids if eid in valid_ids]
                            supp = (len(cited) / len(r_item.evidence_ids)) if r_item.evidence_ids else 0.0
                            pred = rule_svc._persist_prediction(
                                exp=exp,
                                benchmark_case_id=c.id,
                                model_call_id=mc.id,
                                cand=cand,
                                ev=ev,
                                rule_code=r_item.rule_id or f"{c.case_code}-{cand.candidate_code}-R{r_idx}",
                                nl_rule=r_item.natural_language_rule,
                                rule_type=r_item.rule_type,
                                norm_cond=canonicalize_condition(r_item.condition),
                                norm_act=normalize_action_text(r_item.action),
                                constants=r_item.constants or extract_constants_and_operators(r_item.condition)[0],
                                source_file=r_item.source_file or c.file_name,
                                start_line=r_item.start_line or cand.start_line,
                                end_line=r_item.end_line or cand.end_line,
                                evidence_ids=r_item.evidence_ids,
                                unsupported=r_item.unsupported_assumptions,
                                support_score=round(supp, 3),
                                raw_obj=r_item.model_dump(),
                            )
                            case_preds.append(pred)
                    else:
                        exp.failed_calls += 1

            # 5. Deterministic case-level validation (NEVER counts failed API calls as FN if run becomes INVALID!)
            require_ev = exp.mode in ("static_only", "hybrid") and exp.ablation_code != "A3"
            outcomes = self.validator.validate_against_ground_truth(
                predictions=case_preds,
                gt_rules=list(c.ground_truth_rules),
                evidence_by_pkg_id=ev_items_map,
                file_line_counts={c.file_name: c.line_count},
                require_evidence_ids=require_ev,
            )
            for oc in outcomes:
                self.db.add(
                    ValidationResult(
                        experiment_id=exp.id,
                        prediction_id=oc.prediction_id,
                        ground_truth_rule_id=oc.ground_truth_rule_id,
                        cc_pass=oc.cc_pass,
                        ac_pass=oc.ac_pass,
                        kc_pass=oc.kc_pass,
                        tc_pass=oc.tc_pass,
                        sm_pass=oc.sm_pass,
                        ga_pass=oc.ga_pass,
                        evidence_pass=oc.evidence_pass,
                        span_pass=oc.span_pass,
                        us_pass=oc.us_pass,
                        duplicate_pass=oc.duplicate_pass,
                        is_tp=oc.is_tp,
                        is_traceable=oc.is_traceable,
                        is_unsupported=oc.is_unsupported,
                        classification=oc.classification,
                        error_category=oc.error_category,
                        failure_explanation=oc.failure_explanation,
                        details_json={"case_code": c.case_code, "tier": c.tier, "domain": c.domain, **oc.details},
                    )
                )
            self.db.commit()

        # 6. Aggregate EvaluationMetrics across overall, tier, domain, and rule_type
        self._transition(exp, "EVALUATED")
        self._persist_evaluation_metrics(
            exp=exp,
            cases=cases,
            line_crs=line_crs,
            token_crs=token_crs,
            latencies=latencies,
            total_tokens=total_tokens,
            total_cost=total_cost if cost_known else None,
        )

        # 7. Enforce final Research Execution Integrity gate (Module L)
        integrity_errors: list[str] = []
        if exp.execution_mode != "research":
            integrity_errors.append("Development execution mode runs cannot become VALID.")
        if exp.simulated_calls > 0:
            integrity_errors.append(f"Run recorded {exp.simulated_calls} simulated call(s).")
        if exp.failed_calls > 0:
            integrity_errors.append(f"Run recorded {exp.failed_calls} failed model call(s).")
        if exp.mode != "static_only" and exp.successful_live_calls != exp.expected_calls:
            integrity_errors.append(
                f"Incomplete live call coverage: {exp.successful_live_calls}/{exp.expected_calls}."
            )
        if filter_codes:
            integrity_errors.append("Partial case subset run cannot be reported as full-benchmark VALID.")

        if integrity_errors:
            self._transition(exp, "INVALID", reason=" ".join(integrity_errors))
        else:
            self._transition(exp, "VALID", details={"benchmark": bv.version, "cases": len(cases)})

        exp.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(exp)
        return exp

    def _persist_evaluation_metrics(
        self,
        *,
        exp: ExperimentRecord,
        cases: list[BenchmarkCase],
        line_crs: list[float],
        token_crs: list[float],
        latencies: list[float],
        total_tokens: int,
        total_cost: float | None,
    ) -> None:
        vrs = list(
            self.db.scalars(select(ValidationResult).where(ValidationResult.experiment_id == exp.id)).all()
        )
        preds_by_id = {
            p.id: p
            for p in self.db.scalars(select(Prediction).where(Prediction.experiment_id == exp.id)).all()
        }
        gt_by_id: dict[str, tuple[str, str, str]] = {}
        for c in cases:
            for gt in c.ground_truth_rules:
                gt_by_id[gt.id] = (c.tier, c.domain, gt.rule_type)

        def _compute_for_subset(scope_type: str, scope_value: str, subset: list[ValidationResult], gt_count: int) -> None:
            tp = sum(1 for r in subset if r.classification == "TP")
            fp = sum(1 for r in subset if r.classification == "FP")
            fn = sum(1 for r in subset if r.classification == "FN")
            pred_rows = [r for r in subset if r.prediction_id is not None]
            supported = sum(1 for r in pred_rows if r.is_traceable)
            unsupported = sum(1 for r in pred_rows if r.is_unsupported)
            eval_cls = [r for r in pred_rows if r.ground_truth_rule_id is not None]
            cls_ok = sum(1 for r in eval_cls if r.tc_pass)

            summary = compute_metrics_summary(
                tp=tp,
                fp=fp,
                fn=fn,
                total_predictions=len(pred_rows),
                total_ground_truth=gt_count,
                supported_count=supported,
                unsupported_count=unsupported,
                correct_class_count=cls_ok,
                evaluated_class_count=len(eval_cls),
                line_crs=line_crs if scope_type == "overall" else [],
                token_crs=token_crs if scope_type == "overall" else [],
                latencies=latencies if scope_type == "overall" else [],
                total_tokens=total_tokens if scope_type == "overall" else 0,
                total_cost=total_cost if scope_type == "overall" else None,
            )
            self.db.add(
                EvaluationMetric(
                    experiment_id=exp.id,
                    scope_type=scope_type,
                    scope_value=scope_value,
                    **summary,
                )
            )

        total_gt = sum(len(c.ground_truth_rules) for c in cases)
        _compute_for_subset("overall", "all", vrs, total_gt)

        # Tier-level metrics
        for tier in sorted({c.tier for c in cases}):
            tier_gt = sum(len(c.ground_truth_rules) for c in cases if c.tier == tier)
            sub = [r for r in vrs if (r.details_json or {}).get("tier") == tier]
            _compute_for_subset("tier", tier, sub, tier_gt)

        # Domain-level metrics
        for dom in sorted({c.domain for c in cases}):
            dom_gt = sum(len(c.ground_truth_rules) for c in cases if c.domain == dom)
            sub = [r for r in vrs if (r.details_json or {}).get("domain") == dom]
            _compute_for_subset("domain", dom, sub, dom_gt)

        # Rule-type metrics
        for rtype in ("Behavioral", "Constraint", "Structural"):
            rt_gt = sum(1 for c in cases for g in c.ground_truth_rules if g.rule_type == rtype)
            sub = []
            for r in vrs:
                gt_rt = gt_by_id.get(r.ground_truth_rule_id or "", ("", "", ""))[2]
                pred_rt = preds_by_id[r.prediction_id].rule_type if r.prediction_id in preds_by_id else ""
                if (r.classification == "FN" and gt_rt == rtype) or (r.classification != "FN" and (gt_rt == rtype or pred_rt == rtype)):
                    sub.append(r)
            _compute_for_subset("rule_type", rtype, sub, rt_gt)

        self.db.flush()
