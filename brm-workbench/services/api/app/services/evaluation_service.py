"""Metrics aggregation, error taxonomy analysis, paired statistics, and Human IAA (Modules M, N, O)."""

from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
import sys
from typing import Any

from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from packages.shared.research_constants import ERROR_TAXONOMY, PAPER_REFERENCE_BASELINE  # noqa: E402
from ..db.models import (  # noqa: E402
    Annotation,
    BenchmarkCase,
    BenchmarkVersion,
    EvaluationMetric,
    ExperimentRecord,
    GroundTruthRule,
    Prediction,
    PromptVersion,
    ValidationResult,
)
from .experiment_runner import compute_metrics_summary  # noqa: E402


class EvaluationService:
    """Computes metrics strictly from VALID experiments and real annotator records."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_dashboard_summary(self, benchmark_version: str | None = None) -> dict[str, Any]:
        versions = list(self.db.scalars(select(BenchmarkVersion).order_by(BenchmarkVersion.created_at.desc())).all())
        selected_bv: BenchmarkVersion | None = None
        if benchmark_version:
            selected_bv = next((v for v in versions if v.version == benchmark_version), None)
        elif versions:
            selected_bv = next((v for v in versions if v.is_official_benchmark), versions[0])

        all_exps = list(self.db.scalars(select(ExperimentRecord).order_by(ExperimentRecord.created_at.desc())).all())
        valid_exps = [
            e
            for e in all_exps
            if e.state == "VALID"
            and e.simulated_calls == 0
            and (selected_bv is None or e.benchmark_version_id == selected_bv.id)
        ]

        latest_exp = all_exps[0] if all_exps else None
        method_comparisons: list[dict[str, Any]] = []
        for exp in valid_exps:
            overall = self.db.scalars(
                select(EvaluationMetric).where(
                    EvaluationMetric.experiment_id == exp.id,
                    EvaluationMetric.scope_type == "overall",
                )
            ).first()
            if overall:
                method_comparisons.append(
                    {
                        "experiment_id": exp.id,
                        "name": exp.name,
                        "mode": exp.mode,
                        "ablation_code": exp.ablation_code,
                        "model_id": exp.model_id,
                        "provider": exp.provider,
                        "state": exp.state,
                        "tp": overall.tp,
                        "fp": overall.fp,
                        "fn": overall.fn,
                        "precision": overall.precision,
                        "recall": overall.recall,
                        "f1": overall.f1,
                        "traceability": overall.traceability,
                        "unsupported_rate": overall.unsupported_rate,
                        "line_context_reduction": overall.line_context_reduction,
                        "token_context_reduction": overall.token_context_reduction,
                        "token_efficiency": overall.token_efficiency,
                        "classification_accuracy": overall.classification_accuracy,
                        "avg_latency_ms": overall.avg_latency_ms,
                        "total_tokens": overall.total_tokens,
                        "total_cost_usd": overall.total_cost_usd,
                    }
                )

        state_counts = Counter(e.state for e in all_exps)
        return {
            "loaded_benchmark": (
                {
                    "version": selected_bv.version,
                    "name": selected_bv.name,
                    "dataset_kind": selected_bv.dataset_kind,
                    "is_official_benchmark": selected_bv.is_official_benchmark,
                    "is_frozen": selected_bv.is_frozen,
                    "validation_status": selected_bv.validation_status,
                    "total_cases": selected_bv.total_cases,
                    "total_rules": selected_bv.total_rules,
                    "source_hash": selected_bv.source_hash,
                    "ground_truth_hash": selected_bv.ground_truth_hash,
                }
                if selected_bv
                else None
            ),
            "official_benchmark_loaded": any(v.is_official_benchmark for v in versions),
            "latest_experiment": (
                {
                    "id": latest_exp.id,
                    "name": latest_exp.name,
                    "mode": latest_exp.mode,
                    "state": latest_exp.state,
                    "execution_mode": latest_exp.execution_mode,
                    "model_id": latest_exp.model_id,
                    "created_at": latest_exp.created_at.isoformat(),
                    "invalid_reason": latest_exp.invalid_reason,
                }
                if latest_exp
                else None
            ),
            "experiment_state_counts": dict(state_counts),
            "valid_method_comparisons": method_comparisons,
            "recent_activity": [
                {
                    "id": e.id,
                    "name": e.name,
                    "mode": e.mode,
                    "ablation_code": e.ablation_code,
                    "execution_mode": e.execution_mode,
                    "state": e.state,
                    "model_id": e.model_id,
                    "expected_calls": e.expected_calls,
                    "successful_live_calls": e.successful_live_calls,
                    "failed_calls": e.failed_calls,
                    "simulated_calls": e.simulated_calls,
                    "created_at": e.created_at.isoformat(),
                }
                for e in all_exps[:15]
            ],
            "paper_reference": PAPER_REFERENCE_BASELINE,
        }

    def get_valid_aggregated_metrics(
        self,
        benchmark_version: str | None = None,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """
        Aggregate metrics ONLY across VALID runs with zero simulated calls.
        Never includes INVALID or SUPERSEDED runs in scientific results.
        """
        stmt = select(ExperimentRecord).where(
            ExperimentRecord.state == "VALID",
            ExperimentRecord.simulated_calls == 0,
        )
        if benchmark_version:
            bv = self.db.scalars(select(BenchmarkVersion).where(BenchmarkVersion.version == benchmark_version)).first()
            if bv:
                stmt = stmt.where(ExperimentRecord.benchmark_version_id == bv.id)
            else:
                return {"valid_runs": [], "by_mode": [], "excluded_runs_count": 0}
        if mode:
            stmt = stmt.where(ExperimentRecord.mode == mode)

        valid_runs = list(self.db.scalars(stmt.order_by(ExperimentRecord.created_at.desc())).all())
        excluded_count = len(
            list(
                self.db.scalars(
                    select(ExperimentRecord).where(ExperimentRecord.state.in_(["INVALID", "SUPERSEDED"]))
                ).all()
            )
        )

        runs_payload: list[dict[str, Any]] = []
        for exp in valid_runs:
            metrics = list(
                self.db.scalars(select(EvaluationMetric).where(EvaluationMetric.experiment_id == exp.id)).all()
            )
            bv = self.db.get(BenchmarkVersion, exp.benchmark_version_id) if exp.benchmark_version_id else None
            runs_payload.append(
                {
                    "experiment_id": exp.id,
                    "name": exp.name,
                    "benchmark_version": bv.version if bv else None,
                    "mode": exp.mode,
                    "ablation_code": exp.ablation_code,
                    "model_id": exp.model_id,
                    "provider": exp.provider,
                    "state": exp.state,
                    "metrics": [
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
                }
            )

        return {
            "valid_runs": runs_payload,
            "excluded_runs_count": excluded_count,
            "paper_reference": PAPER_REFERENCE_BASELINE,
        }

    def get_case_level_details(self, experiment_id: str) -> list[dict[str, Any]]:
        exp = self.db.get(ExperimentRecord, experiment_id)
        if exp is None:
            raise LookupError(f"Experiment '{experiment_id}' not found.")
        if not exp.benchmark_version_id:
            return []

        cases = list(
            self.db.scalars(
                select(BenchmarkCase)
                .where(BenchmarkCase.benchmark_version_id == exp.benchmark_version_id)
                .order_by(BenchmarkCase.case_code.asc())
            ).all()
        )
        vrs = list(
            self.db.scalars(select(ValidationResult).where(ValidationResult.experiment_id == experiment_id)).all()
        )
        preds = list(self.db.scalars(select(Prediction).where(Prediction.experiment_id == experiment_id)).all())
        pred_case_map = {p.id: p.benchmark_case_id for p in preds}
        gt_case_map = {
            g.id: g.benchmark_case_id
            for g in self.db.scalars(select(GroundTruthRule)).all()
        }

        out: list[dict[str, Any]] = []
        for c in cases:
            case_vrs = []
            for vr in vrs:
                cid = pred_case_map.get(vr.prediction_id or "") or gt_case_map.get(vr.ground_truth_rule_id or "")
                if cid == c.id:
                    case_vrs.append(vr)
            tp = sum(1 for r in case_vrs if r.classification == "TP")
            fp = sum(1 for r in case_vrs if r.classification == "FP")
            fn = sum(1 for r in case_vrs if r.classification == "FN")
            pred_rows = [r for r in case_vrs if r.prediction_id is not None]
            summary = compute_metrics_summary(
                tp=tp,
                fp=fp,
                fn=fn,
                total_predictions=len(pred_rows),
                total_ground_truth=tp + fn,
                supported_count=sum(1 for r in pred_rows if r.is_traceable),
                unsupported_count=sum(1 for r in pred_rows if r.is_unsupported),
                correct_class_count=sum(1 for r in pred_rows if r.ground_truth_rule_id and r.tc_pass),
                evaluated_class_count=sum(1 for r in pred_rows if r.ground_truth_rule_id),
                line_crs=[],
                token_crs=[],
                latencies=[],
                total_tokens=0,
                total_cost=None,
            )
            out.append(
                {
                    "case_id": c.id,
                    "case_code": c.case_code,
                    "title": c.title,
                    "tier": c.tier,
                    "domain": c.domain,
                    **summary,
                }
            )
        return out

    def get_error_analysis(
        self,
        *,
        experiment_id: str | None = None,
        method: str | None = None,
        tier: str | None = None,
        domain: str | None = None,
        rule_type: str | None = None,
    ) -> dict[str, Any]:
        stmt = select(ValidationResult).where(ValidationResult.error_category.is_not(None))
        if experiment_id:
            stmt = stmt.where(ValidationResult.experiment_id == experiment_id)
        rows = list(self.db.scalars(stmt.order_by(ValidationResult.created_at.desc())).all())

        exps = {e.id: e for e in self.db.scalars(select(ExperimentRecord)).all()}
        preds = {p.id: p for p in self.db.scalars(select(Prediction)).all()}
        gts = {g.id: g for g in self.db.scalars(select(GroundTruthRule)).all()}
        cases = {c.id: c for c in self.db.scalars(select(BenchmarkCase)).all()}

        items: list[dict[str, Any]] = []
        counts: Counter[str] = Counter()

        for vr in rows:
            exp = exps.get(vr.experiment_id)
            if not exp:
                continue
            if method and exp.mode != method:
                continue

            pred = preds.get(vr.prediction_id or "")
            gt = gts.get(vr.ground_truth_rule_id or "")
            case = cases.get(
                (pred.benchmark_case_id if pred else None) or (gt.benchmark_case_id if gt else None) or ""
            )

            eff_tier = (vr.details_json or {}).get("tier") or (case.tier if case else None)
            eff_domain = (vr.details_json or {}).get("domain") or (case.domain if case else None)
            eff_rtype = gt.rule_type if gt else (pred.rule_type if pred else None)

            if tier and eff_tier != tier:
                continue
            if domain and eff_domain != domain:
                continue
            if rule_type and eff_rtype != rule_type:
                continue

            cat = vr.error_category or "unknown"
            counts[cat] += 1
            items.append(
                {
                    "validation_id": vr.id,
                    "experiment_id": vr.experiment_id,
                    "experiment_name": exp.name,
                    "experiment_state": exp.state,
                    "mode": exp.mode,
                    "case_code": case.case_code if case else None,
                    "tier": eff_tier,
                    "domain": eff_domain,
                    "rule_type": eff_rtype,
                    "classification": vr.classification,
                    "error_category": cat,
                    "failure_explanation": vr.failure_explanation,
                    "source_code": case.source_code if case else "",
                    "predicted_rule": (
                        {
                            "rule_code": pred.rule_code,
                            "natural_language_rule": pred.natural_language_rule,
                            "rule_type": pred.rule_type,
                            "condition": pred.normalized_condition,
                            "action": pred.normalized_action,
                            "evidence_ids": pred.evidence_ids_json,
                            "lines": [pred.start_line, pred.end_line],
                        }
                        if pred
                        else None
                    ),
                    "ground_truth": (
                        {
                            "rule_code": gt.rule_code,
                            "rule_statement": gt.rule_statement,
                            "rule_type": gt.rule_type,
                            "condition": gt.normalized_condition,
                            "action": gt.normalized_action,
                            "lines": [gt.start_line, gt.end_line],
                        }
                        if gt
                        else None
                    ),
                }
            )

        taxonomy_summary = [
            {
                "category": cat,
                "definition": defn,
                "diagnostic_stage": stage,
                "count": counts.get(cat, 0),
            }
            for cat, defn, stage in ERROR_TAXONOMY
        ]
        return {"taxonomy": taxonomy_summary, "items": items}

    def compare_paired_experiments(self, hybrid_exp_id: str, baseline_exp_id: str) -> dict[str, Any]:
        """Eq. (17) paired Wilcoxon signed-rank and McNemar tests strictly over VALID runs."""
        h_exp = self.db.get(ExperimentRecord, hybrid_exp_id)
        b_exp = self.db.get(ExperimentRecord, baseline_exp_id)
        if not h_exp or not b_exp:
            raise LookupError("One or both experiments not found.")
        if h_exp.state != "VALID" or b_exp.state != "VALID":
            return {
                "available": False,
                "reason": (
                    f"Statistical comparison requires both runs to be VALID "
                    f"(got {h_exp.state} vs {b_exp.state})."
                ),
            }
        if h_exp.benchmark_version_id != b_exp.benchmark_version_id:
            return {
                "available": False,
                "reason": "Paired comparison requires both runs to target the same benchmark version.",
            }

        h_cases = {c["case_code"]: c for c in self.get_case_level_details(hybrid_exp_id)}
        b_cases = {c["case_code"]: c for c in self.get_case_level_details(baseline_exp_id)}
        common = sorted(set(h_cases.keys()) & set(b_cases.keys()))
        if len(common) < 2:
            return {"available": False, "reason": "Insufficient paired cases (need >= 2)."}

        h_f1s = [float(h_cases[k]["f1"] or 0.0) for k in common]
        b_f1s = [float(b_cases[k]["f1"] or 0.0) for k in common]
        deltas = [round(h - b, 4) for h, b in zip(h_f1s, b_f1s)]
        mean_delta = sum(deltas) / len(deltas)

        non_zero = [d for d in deltas if abs(d) > 1e-12]
        if len(non_zero) >= 1:
            stat_val, p_val = stats.wilcoxon(h_f1s, b_f1s, zero_method="wilcox")
            wilcoxon_res = {
                "statistic": float(stat_val) if not math.isnan(stat_val) else None,
                "p_value": float(p_val) if not math.isnan(p_val) else None,
            }
        else:
            wilcoxon_res = {"statistic": 0.0, "p_value": 1.0, "note": "All paired differences are zero."}

        # Rule-level binary McNemar table on ground-truth recovery
        h_vrs = list(
            self.db.scalars(select(ValidationResult).where(ValidationResult.experiment_id == hybrid_exp_id)).all()
        )
        b_vrs = list(
            self.db.scalars(select(ValidationResult).where(ValidationResult.experiment_id == baseline_exp_id)).all()
        )
        h_tp_gt = {r.ground_truth_rule_id for r in h_vrs if r.classification == "TP" and r.ground_truth_rule_id}
        b_tp_gt = {r.ground_truth_rule_id for r in b_vrs if r.classification == "TP" and r.ground_truth_rule_id}
        all_gt_ids = sorted(
            {
                r.ground_truth_rule_id
                for r in (h_vrs + b_vrs)
                if r.ground_truth_rule_id is not None
            }
        )
        n11 = sum(1 for gid in all_gt_ids if gid in h_tp_gt and gid in b_tp_gt)
        n10 = sum(1 for gid in all_gt_ids if gid in h_tp_gt and gid not in b_tp_gt)
        n01 = sum(1 for gid in all_gt_ids if gid not in h_tp_gt and gid in b_tp_gt)
        n00 = sum(1 for gid in all_gt_ids if gid not in h_tp_gt and gid not in b_tp_gt)
        if (n10 + n01) > 0:
            mcnemar_stat = ((abs(n10 - n01) - 1) ** 2) / (n10 + n01) if (n10 + n01) >= 25 else None
            # Exact binomial two-sided p-value for McNemar discordant pairs
            mcnemar_p = float(stats.binomtest(min(n10, n01), n10 + n01, 0.5).pvalue)
        else:
            mcnemar_stat = 0.0
            mcnemar_p = 1.0

        return {
            "available": True,
            "n_paired_cases": len(common),
            "n_paired_gt_rules": len(all_gt_ids),
            "mean_f1_delta": round(mean_delta, 4),
            "case_deltas": [{"case_code": k, "hybrid_f1": h, "baseline_f1": b, "delta": d} for k, h, b, d in zip(common, h_f1s, b_f1s, deltas)],
            "wilcoxon": wilcoxon_res,
            "mcnemar": {
                "both_correct": n11,
                "hybrid_only_correct": n10,
                "baseline_only_correct": n01,
                "both_incorrect": n00,
                "chi2_cc": mcnemar_stat,
                "exact_p_value": round(mcnemar_p, 6),
            },
        }

    def add_annotation(
        self,
        *,
        experiment_id: str | None,
        prediction_id: str | None,
        ground_truth_rule_id: str | None,
        annotator_id: str,
        annotation_version: str,
        semantic_correctness: int,
        source_support: int,
        rule_type_accuracy: int,
        source_location_accuracy: int,
        readability: int,
        assigned_rule_type: str | None,
        notes: str,
    ) -> Annotation:
        ann = Annotation(
            experiment_id=experiment_id,
            prediction_id=prediction_id,
            ground_truth_rule_id=ground_truth_rule_id,
            annotator_id=annotator_id.strip(),
            annotation_version=annotation_version.strip(),
            semantic_correctness=semantic_correctness,
            source_support=source_support,
            rule_type_accuracy=rule_type_accuracy,
            source_location_accuracy=source_location_accuracy,
            readability=readability,
            assigned_rule_type=assigned_rule_type,
            notes=notes.strip(),
        )
        self.db.add(ann)
        self.db.commit()
        self.db.refresh(ann)
        return ann

    def compute_iaa(self, experiment_id: str | None = None) -> dict[str, Any]:
        """
        Compute Cohen's kappa Eq. (18) ONLY when >= 2 independent annotators have scored
        overlapping items. Never fabricates or assumes agreement values.
        """
        stmt = select(Annotation)
        if experiment_id:
            stmt = stmt.where(Annotation.experiment_id == experiment_id)
        rows = list(self.db.scalars(stmt.order_by(Annotation.annotated_at.asc())).all())
        annotators = sorted({r.annotator_id for r in rows})
        if len(annotators) < 2:
            return {
                "available": False,
                "status": "insufficient_independent_annotations",
                "annotator_count": len(annotators),
                "total_annotations": len(rows),
                "annotators": annotators,
                "message": "Cohen's kappa requires at least 2 independent annotators scoring overlapping rules.",
                "kappa_by_dimension": {},
            }

        # Group by target item (prediction_id or ground_truth_rule_id)
        a1, a2 = annotators[0], annotators[1]
        by_target: dict[str, dict[str, Annotation]] = {}
        for r in rows:
            key = r.prediction_id or r.ground_truth_rule_id
            if not key:
                continue
            by_target.setdefault(key, {})[r.annotator_id] = r

        paired = [pair for pair in by_target.values() if a1 in pair and a2 in pair]
        if not paired:
            return {
                "available": False,
                "status": "no_overlapping_items",
                "annotator_count": len(annotators),
                "total_annotations": len(rows),
                "annotators": annotators,
                "message": f"Annotators '{a1}' and '{a2}' have 0 overlapping annotated items.",
                "kappa_by_dimension": {},
            }

        dims = (
            "semantic_correctness",
            "source_support",
            "rule_type_accuracy",
            "source_location_accuracy",
            "readability",
        )
        kappa_map: dict[str, float | None] = {}
        for d in dims:
            v1 = [getattr(p[a1], d) for p in paired]
            v2 = [getattr(p[a2], d) for p in paired]
            kappa_map[d] = _cohens_kappa(v1, v2)

        rt_pairs = [
            (p[a1].assigned_rule_type, p[a2].assigned_rule_type)
            for p in paired
            if p[a1].assigned_rule_type and p[a2].assigned_rule_type
        ]
        if rt_pairs:
            kappa_map["assigned_rule_type"] = _cohens_kappa([x[0] for x in rt_pairs], [x[1] for x in rt_pairs])

        return {
            "available": True,
            "status": "computed",
            "annotators_compared": [a1, a2],
            "overlapping_items": len(paired),
            "total_annotations": len(rows),
            "kappa_by_dimension": kappa_map,
        }


def _cohens_kappa(labels_a: list[Any], labels_b: list[Any]) -> float | None:
    n = len(labels_a)
    if n == 0 or n != len(labels_b):
        return None
    po = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    cats = set(labels_a) | set(labels_b)
    pe = sum((labels_a.count(c) / n) * (labels_b.count(c) / n) for c in cats)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(po - 1.0) < 1e-12 else 0.0
    return round((po - pe) / (1.0 - pe), 4)
