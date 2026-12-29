"""Single-project interactive rule extraction and independent validation service (Modules H, I, J)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from prompts import get_frozen_prompt, render_prompt_payload  # noqa: E402
from ..core.config import Settings  # noqa: E402
from ..core.security import sha256_json  # noqa: E402
from ..db.models import (  # noqa: E402
    AnalysisRun,
    EvidenceItem,
    EvidencePackage,
    ExperimentRecord,
    ModelCall,
    Prediction,
    PromptVersion,
    RuleCandidate,
    SourceFile,
    ValidationResult,
)
from ..db.repositories import AuditRepository  # noqa: E402
from ..llm import LLMCallRequest, SimulationForbiddenError, build_llm_provider  # noqa: E402
from .slicing_service import SlicingService  # noqa: E402
from .validator import DeterministicRuleValidator, canonicalize_condition, extract_constants_and_operators, normalize_action_text  # noqa: E402


class RuleExtractionService:
    """Extracts structured business rules R_i = (ID, T, C, A, E, L, S) and runs independent validation."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.audit = AuditRepository(db)
        self.validator = DeterministicRuleValidator()

    def ensure_prompt_version(self, mode: str, ablation_code: str | None) -> PromptVersion:
        spec = get_frozen_prompt(mode, ablation_code)
        existing = self.db.scalars(select(PromptVersion).where(PromptVersion.version == spec.version)).first()
        if existing is not None:
            return existing
        row = PromptVersion(
            version=spec.version,
            mode=spec.mode,
            ablation_code=spec.ablation_code,
            system_prompt=spec.system_prompt,
            user_template=spec.user_template,
            sha256_hash=spec.sha256_hash,
            is_frozen=True,
        )
        self.db.add(row)
        self.db.flush()
        return row

    async def extract_for_analysis_run(
        self,
        analysis_run_id: str,
        candidate_id: str | None = None,
        mode: str = "hybrid",
        ablation_code: str | None = None,
        execution_mode: str = "research",
        provider_name: str | None = None,
        model_id: str | None = None,
    ) -> tuple[ExperimentRecord, list[Prediction], str | None]:
        run = self.db.get(AnalysisRun, analysis_run_id)
        if run is None:
            raise LookupError(f"Analysis run '{analysis_run_id}' not found.")

        slicing_svc = SlicingService(self.db)
        cands, evs = slicing_svc.detect_and_build_evidence(analysis_run_id)
        if candidate_id:
            cands = [c for c in cands if c.id == candidate_id]
            if not cands:
                raise LookupError(f"Rule candidate '{candidate_id}' not found in run.")

        ev_by_cand = {e.candidate_id: e for e in evs}
        source_files = (
            list(self.db.scalars(select(SourceFile).where(SourceFile.project_id == run.project_id)).all())
            if run.project_id
            else []
        )
        file_line_counts = {sf.relative_path: sf.line_count for sf in source_files}
        raw_sources_by_path = {sf.relative_path: sf.content for sf in source_files}

        prompt_row = None if mode == "static_only" else self.ensure_prompt_version(mode, ablation_code)
        exp = ExperimentRecord(
            name=f"Interactive {mode} extraction",
            project_id=run.project_id,
            mode=mode,
            ablation_code=ablation_code,
            execution_mode=execution_mode,
            state="RUNNING",
            provider="none" if mode == "static_only" else (provider_name or self.settings.llm_provider),
            model_id="static-deterministic" if mode == "static_only" else (model_id or self.settings.llm_model_id),
            prompt_version_id=prompt_row.id if prompt_row else None,
            temperature=0.0,
            analyzer_version=self.settings.analyzer_version,
            evaluator_version=self.settings.evaluator_version,
            expected_calls=0 if mode == "static_only" else (len(source_files) or 1 if mode == "llm_only" else len(cands)),
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(exp)
        self.db.flush()

        created_preds: list[Prediction] = []
        last_call_status: str | None = None

        if mode == "static_only":
            for idx, cand in enumerate(cands, start=1):
                ev = ev_by_cand.get(cand.id)
                ev_ids = [it["id"] for it in (ev.payload_json.get("relevant_slice") or [])] if ev else []
                norm_c = canonicalize_condition(cand.condition_text)
                norm_a = normalize_action_text(cand.action_text)
                raw_obj = {
                    "rule_id": f"STATIC-{cand.candidate_code}",
                    "condition": cand.condition_text,
                    "action": cand.action_text,
                    "detection_kind": cand.detection_kind,
                }
                pred = self._persist_prediction(
                    exp=exp,
                    benchmark_case_id=None,
                    model_call_id=None,
                    cand=cand,
                    ev=ev,
                    rule_code=f"STATIC-{idx:03d}",
                    nl_rule=f"When {cand.condition_text}, execute {cand.action_text}.",
                    rule_type="Behavioral",
                    norm_cond=norm_c,
                    norm_act=norm_a,
                    constants=cand.constants_json,
                    source_file=cand.source_file,
                    start_line=cand.start_line,
                    end_line=cand.end_line,
                    evidence_ids=ev_ids,
                    unsupported=[],
                    support_score=1.0 if ev_ids else 0.0,
                    raw_obj=raw_obj,
                )
                created_preds.append(pred)
                self._validate_single_project_pred(pred, ev, file_line_counts)
            exp.state = "EVALUATED"
            exp.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            return exp, created_preds, "static_only"

        provider = build_llm_provider(
            self.settings,
            provider_name=provider_name,
            model_id=model_id,
            execution_mode=execution_mode,
        )
        spec = get_frozen_prompt(mode, ablation_code)

        if mode == "llm_only":
            items_to_query = [
                (sf.relative_path, sf.content, None, None) for sf in source_files
            ] or [("source.cpp", "", None, None)]
            for idx, (fpath, content, _, _) in enumerate(items_to_query):
                user_prompt = render_prompt_payload(spec, raw_source=content, file_path=fpath)
                req = LLMCallRequest(
                    system_prompt=spec.system_prompt,
                    user_prompt=user_prompt,
                    prompt_version=spec.version,
                    temperature=0.0,
                    timeout_seconds=self.settings.llm_timeout_seconds,
                    max_retries=self.settings.llm_max_retries,
                    metadata={"mode": "llm_only", "file": fpath, "lines": [1, len(content.splitlines())]},
                )
                res = await provider.generate_structured_rules(req)
                last_call_status = res.call_status
                mc = self._persist_model_call(exp.id, None, None, None, idx, res)
                if res.is_simulated:
                    exp.simulated_calls += 1
                if res.call_status == "success":
                    if not res.is_simulated:
                        exp.successful_live_calls += 1
                    for r_idx, r_item in enumerate(res.parsed_rules, start=1):
                        pred = self._persist_prediction(
                            exp=exp,
                            benchmark_case_id=None,
                            model_call_id=mc.id,
                            cand=None,
                            ev=None,
                            rule_code=r_item.rule_id or f"LLM-{idx+1}-{r_idx}",
                            nl_rule=r_item.natural_language_rule,
                            rule_type=r_item.rule_type,
                            norm_cond=canonicalize_condition(r_item.condition),
                            norm_act=normalize_action_text(r_item.action),
                            constants=r_item.constants,
                            source_file=r_item.source_file or fpath,
                            start_line=r_item.start_line,
                            end_line=r_item.end_line,
                            evidence_ids=r_item.evidence_ids,
                            unsupported=r_item.unsupported_assumptions,
                            support_score=0.0,
                            raw_obj=r_item.model_dump(),
                        )
                        created_preds.append(pred)
                        self._validate_single_project_pred(pred, None, file_line_counts)
                else:
                    exp.failed_calls += 1
        else:
            # Hybrid (or A1..A4)
            for idx, cand in enumerate(cands):
                ev = ev_by_cand.get(cand.id)
                ev_payload = dict(ev.payload_json) if ev else {}
                if ablation_code == "A2":
                    ev_payload.pop("dependencies", None)
                    ev_payload.pop("call_relationships", None)
                elif ablation_code == "A3":
                    ev_payload.pop("evidence_ids", None)

                raw_src = raw_sources_by_path.get(cand.source_file, "")
                slice_txt = "\n".join(it.get("code", "") for it in (ev_payload.get("relevant_slice") or []))
                user_prompt = render_prompt_payload(
                    spec,
                    evidence_payload=ev_payload,
                    raw_source=raw_src if ablation_code == "A1" else "",
                    file_path=cand.source_file,
                    slice_code=slice_txt,
                )
                req = LLMCallRequest(
                    system_prompt=spec.system_prompt,
                    user_prompt=user_prompt,
                    prompt_version=spec.version,
                    temperature=0.0,
                    timeout_seconds=self.settings.llm_timeout_seconds,
                    max_retries=self.settings.llm_max_retries,
                    metadata={
                        "mode": mode,
                        "rule_candidate": cand.candidate_code,
                        "condition": cand.condition_text,
                        "action": cand.action_text,
                        "constants": cand.constants_json,
                        "file": cand.source_file,
                        "lines": [cand.start_line, cand.end_line],
                        "evidence_ids": ev_payload.get("evidence_ids", []),
                    },
                )
                res = await provider.generate_structured_rules(req)
                last_call_status = res.call_status
                mc = self._persist_model_call(exp.id, None, cand.id, ev.id if ev else None, idx, res)
                if res.is_simulated:
                    exp.simulated_calls += 1
                if res.call_status == "success":
                    if not res.is_simulated:
                        exp.successful_live_calls += 1
                    for r_idx, r_item in enumerate(res.parsed_rules, start=1):
                        valid_ids = {it["id"] for it in (ev_payload.get("relevant_slice") or [])}
                        cited = [eid for eid in r_item.evidence_ids if eid in valid_ids]
                        support_score = (len(cited) / len(r_item.evidence_ids)) if r_item.evidence_ids else 0.0
                        pred = self._persist_prediction(
                            exp=exp,
                            benchmark_case_id=None,
                            model_call_id=mc.id,
                            cand=cand,
                            ev=ev,
                            rule_code=r_item.rule_id or f"HYB-{cand.candidate_code}-{r_idx}",
                            nl_rule=r_item.natural_language_rule,
                            rule_type=r_item.rule_type,
                            norm_cond=canonicalize_condition(r_item.condition),
                            norm_act=normalize_action_text(r_item.action),
                            constants=r_item.constants or extract_constants_and_operators(r_item.condition)[0],
                            source_file=r_item.source_file or cand.source_file,
                            start_line=r_item.start_line or cand.start_line,
                            end_line=r_item.end_line or cand.end_line,
                            evidence_ids=r_item.evidence_ids,
                            unsupported=r_item.unsupported_assumptions,
                            support_score=round(support_score, 3),
                            raw_obj=r_item.model_dump(),
                        )
                        created_preds.append(pred)
                        self._validate_single_project_pred(pred, ev, file_line_counts)
                else:
                    exp.failed_calls += 1

        # Ad-hoc single project extraction never qualifies as a benchmark-VALID research run
        if exp.failed_calls > 0:
            exp.state = "INVALID"
            exp.invalid_reason = f"{exp.failed_calls} model call(s) failed ({last_call_status})."
        elif exp.simulated_calls > 0:
            exp.state = "INVALID"
            exp.invalid_reason = "Development simulator output cannot be marked VALID."
        else:
            exp.state = "EVALUATED"
        exp.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        return exp, created_preds, last_call_status

    def validate_rule_by_id(self, prediction_id: str) -> ValidationResult:
        pred = self.db.get(Prediction, prediction_id)
        if pred is None:
            raise LookupError(f"Prediction '{prediction_id}' not found.")
        existing = self.db.scalars(select(ValidationResult).where(ValidationResult.prediction_id == pred.id)).first()
        if existing is not None:
            return existing
        ev = self.db.get(EvidencePackage, pred.evidence_package_id) if pred.evidence_package_id else None
        vr = self._validate_single_project_pred(pred, ev, {})
        self.db.commit()
        return vr

    def _validate_single_project_pred(
        self,
        pred: Prediction,
        ev: EvidencePackage | None,
        file_line_counts: dict[str, int],
    ) -> ValidationResult:
        ev_items = (
            list(self.db.scalars(select(EvidenceItem).where(EvidenceItem.evidence_package_id == ev.id)).all())
            if ev
            else []
        )
        outcome = self.validator.validate_project_prediction(pred, ev, ev_items, file_line_counts)
        vr = ValidationResult(
            experiment_id=pred.experiment_id,
            prediction_id=pred.id,
            ground_truth_rule_id=None,
            cc_pass=outcome.cc_pass,
            ac_pass=outcome.ac_pass,
            kc_pass=outcome.kc_pass,
            tc_pass=outcome.tc_pass,
            sm_pass=outcome.sm_pass,
            ga_pass=outcome.ga_pass,
            evidence_pass=outcome.evidence_pass,
            span_pass=outcome.span_pass,
            us_pass=outcome.us_pass,
            duplicate_pass=outcome.duplicate_pass,
            is_tp=outcome.is_tp,
            is_traceable=outcome.is_traceable,
            is_unsupported=outcome.is_unsupported,
            classification=outcome.classification,
            error_category=outcome.error_category,
            failure_explanation=outcome.failure_explanation,
            details_json=outcome.details,
        )
        self.db.add(vr)
        self.db.flush()
        return vr

    def _persist_model_call(self, exp_id: str, case_id: str | None, cand_id: str | None, ev_id: str | None, idx: int, res) -> ModelCall:
        mc = ModelCall(
            experiment_id=exp_id,
            benchmark_case_id=case_id,
            candidate_id=cand_id,
            evidence_package_id=ev_id,
            call_index=idx,
            provider=res.provider,
            model_id=res.model_id,
            prompt_version=res.prompt_version,
            temperature=res.temperature,
            request_timestamp=res.request_timestamp,
            response_timestamp=res.response_timestamp,
            latency_ms=res.latency_ms,
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            estimated_cost_usd=res.estimated_cost_usd,
            raw_request_text=res.raw_request_text,
            raw_response_text=res.raw_response_text,
            request_hash=res.request_hash,
            response_hash=res.response_hash,
            parsed_prediction_json=res.parsed_json,
            call_status=res.call_status,
            error_detail=res.error_detail,
            is_simulated=res.is_simulated,
        )
        self.db.add(mc)
        self.db.flush()
        return mc

    def _persist_prediction(
        self,
        *,
        exp: ExperimentRecord,
        benchmark_case_id: str | None,
        model_call_id: str | None,
        cand: RuleCandidate | None,
        ev: EvidencePackage | None,
        rule_code: str,
        nl_rule: str,
        rule_type: str,
        norm_cond: str,
        norm_act: str,
        constants: list[str],
        source_file: str,
        start_line: int,
        end_line: int,
        evidence_ids: list[str],
        unsupported: list[str],
        support_score: float,
        raw_obj: dict,
    ) -> Prediction:
        norm_repr = {
            "ID": rule_code,
            "T": rule_type,
            "C": norm_cond,
            "A": norm_act,
            "E": evidence_ids,
            "L": {"file": source_file, "lines": [start_line, end_line]},
            "S": support_score,
        }
        pred = Prediction(
            id=str(uuid.uuid4()),
            experiment_id=exp.id,
            benchmark_case_id=benchmark_case_id,
            model_call_id=model_call_id,
            candidate_id=cand.id if cand else None,
            evidence_package_id=ev.id if ev else None,
            rule_code=rule_code,
            natural_language_rule=nl_rule,
            rule_type=rule_type,
            normalized_condition=norm_cond,
            normalized_action=norm_act,
            constants_json=constants,
            source_file=source_file,
            start_line=start_line,
            end_line=end_line,
            evidence_ids_json=evidence_ids,
            unsupported_assumptions_json=unsupported,
            support_score=support_score,
            raw_output_json=raw_obj,
            normalized_repr_json=norm_repr,
            prediction_hash=sha256_json(norm_repr),
        )
        self.db.add(pred)
        self.db.flush()
        return pred
