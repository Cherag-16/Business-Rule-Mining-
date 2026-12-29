"""Reproducibility Manifests, CSV/JSON/LaTeX Exporters, and Programmatic PDF Evidence Report."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import (
    BenchmarkVersion,
    EvaluationMetric,
    ExperimentRecord,
    ModelCall,
    Prediction,
    PromptVersion,
    ValidationResult,
)
from .evaluation_service import EvaluationService


class ReportService:
    """Exports auditable replication artifacts and real database-derived PDF reports."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.eval_svc = EvaluationService(db)

    def build_experiment_manifest(self, experiment_id: str) -> dict[str, Any]:
        exp = self.db.get(ExperimentRecord, experiment_id)
        if exp is None:
            raise LookupError(f"Experiment '{experiment_id}' not found.")
        bv = self.db.get(BenchmarkVersion, exp.benchmark_version_id) if exp.benchmark_version_id else None
        pv = self.db.get(PromptVersion, exp.prompt_version_id) if exp.prompt_version_id else None
        calls = list(
            self.db.scalars(
                select(ModelCall).where(ModelCall.experiment_id == exp.id).order_by(ModelCall.call_index.asc())
            ).all()
        )
        preds = list(self.db.scalars(select(Prediction).where(Prediction.experiment_id == exp.id)).all())
        metrics = list(
            self.db.scalars(select(EvaluationMetric).where(EvaluationMetric.experiment_id == exp.id)).all()
        )
        vrs = list(
            self.db.scalars(select(ValidationResult).where(ValidationResult.experiment_id == exp.id)).all()
        )
        return {
            "manifest_generated_at": datetime.now(timezone.utc).isoformat(),
            "experiment": {
                "id": exp.id,
                "name": exp.name,
                "state": exp.state,
                "execution_mode": exp.execution_mode,
                "mode": exp.mode,
                "ablation_code": exp.ablation_code,
                "provider": exp.provider,
                "model_id": exp.model_id,
                "temperature": exp.temperature,
                "analyzer_version": exp.analyzer_version,
                "evaluator_version": exp.evaluator_version,
                "expected_calls": exp.expected_calls,
                "successful_live_calls": exp.successful_live_calls,
                "failed_calls": exp.failed_calls,
                "simulated_calls": exp.simulated_calls,
                "invalid_reason": exp.invalid_reason,
                "started_at": exp.started_at.isoformat() if exp.started_at else None,
                "completed_at": exp.completed_at.isoformat() if exp.completed_at else None,
            },
            "benchmark": (
                {
                    "version": bv.version,
                    "is_official_benchmark": bv.is_official_benchmark,
                    "is_frozen": bv.is_frozen,
                    "source_hash": bv.source_hash,
                    "ground_truth_hash": bv.ground_truth_hash,
                    "validation_status": bv.validation_status,
                }
                if bv
                else None
            ),
            "prompt": (
                {
                    "version": pv.version,
                    "sha256_hash": pv.sha256_hash,
                    "is_frozen": pv.is_frozen,
                    "system_prompt": pv.system_prompt,
                }
                if pv
                else None
            ),
            "metrics": [
                {
                    "scope_type": m.scope_type,
                    "scope_value": m.scope_value,
                    "tp": m.tp,
                    "fp": m.fp,
                    "fn": m.fn,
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
            "model_calls": [
                {
                    "call_index": c.call_index,
                    "provider": c.provider,
                    "model_id": c.model_id,
                    "prompt_version": c.prompt_version,
                    "call_status": c.call_status,
                    "is_simulated": c.is_simulated,
                    "latency_ms": c.latency_ms,
                    "input_tokens": c.input_tokens,
                    "output_tokens": c.output_tokens,
                    "request_hash": c.request_hash,
                    "response_hash": c.response_hash,
                    "raw_request_text": c.raw_request_text,
                    "raw_response_text": c.raw_response_text,
                    "error_detail": c.error_detail,
                }
                for c in calls
            ],
            "predictions": [
                {
                    "rule_code": p.rule_code,
                    "rule_type": p.rule_type,
                    "condition": p.normalized_condition,
                    "action": p.normalized_action,
                    "evidence_ids": p.evidence_ids_json,
                    "source_file": p.source_file,
                    "lines": [p.start_line, p.end_line],
                    "prediction_hash": p.prediction_hash,
                }
                for p in preds
            ],
            "validation_results": [
                {
                    "prediction_id": v.prediction_id,
                    "ground_truth_rule_id": v.ground_truth_rule_id,
                    "classification": v.classification,
                    "error_category": v.error_category,
                    "is_tp": v.is_tp,
                    "is_traceable": v.is_traceable,
                    "cc_pass": v.cc_pass,
                    "ac_pass": v.ac_pass,
                    "kc_pass": v.kc_pass,
                    "tc_pass": v.tc_pass,
                    "sm_pass": v.sm_pass,
                    "ga_pass": v.ga_pass,
                    "evidence_pass": v.evidence_pass,
                    "span_pass": v.span_pass,
                    "us_pass": v.us_pass,
                    "duplicate_pass": v.duplicate_pass,
                    "failure_explanation": v.failure_explanation,
                }
                for v in vrs
            ],
        }

    def export_case_results_csv(self, experiment_id: str) -> str:
        cases = self.eval_svc.get_case_level_details(experiment_id)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "case_code", "title", "tier", "domain", "tp", "fp", "fn",
            "precision", "recall", "f1", "traceability", "unsupported_rate", "classification_accuracy",
        ])
        for row in cases:
            writer.writerow([
                row["case_code"], row["title"], row["tier"], row["domain"],
                row["tp"], row["fp"], row["fn"],
                row["precision"] if row["precision"] is not None else "Unavailable",
                row["recall"] if row["recall"] is not None else "Unavailable",
                row["f1"] if row["f1"] is not None else "Unavailable",
                row["traceability"] if row["traceability"] is not None else "Unavailable",
                row["unsupported_rate"] if row["unsupported_rate"] is not None else "Unavailable",
                row["classification_accuracy"] if row["classification_accuracy"] is not None else "Unavailable",
            ])
        return buf.getvalue()

    def export_latex_comparison_table(self, benchmark_version: str | None = None) -> str:
        agg = self.eval_svc.get_valid_aggregated_metrics(benchmark_version=benchmark_version)
        valid_runs = agg["valid_runs"]
        by_mode: dict[str, dict[str, Any]] = {}
        for r in valid_runs:
            overall = next((m for m in r["metrics"] if m["scope_type"] == "overall"), None)
            if overall and r["mode"] not in by_mode:
                by_mode[r["mode"]] = overall

        def _pct(val: float | None) -> str:
            return f"{val * 100:.1f}\\%" if val is not None else "[pending live run]"

        rows_tex: list[str] = []
        for label, key in [("Static-only", "static_only"), ("LLM-only", "llm_only"), ("Hybrid", "hybrid")]:
            m = by_mode.get(key)
            if m:
                rows_tex.append(
                    f"{label} & {_pct(m['precision'])} & {_pct(m['recall'])} & {_pct(m['f1'])} & "
                    f"{_pct(m['classification_accuracy'])} & {_pct(m['traceability'])} & {_pct(m['unsupported_rate'])} \\\\"
                )
            else:
                rows_tex.append(
                    f"{label} & [live run] & [live run] & [live run] & [live run] & [live run] & [live run] \\\\"
                )

        bname = benchmark_version or "VALID Runs"
        return (
            "\\begin{table}[htbp]\n"
            f"\\caption{{Empirical Comparison on {bname} (VALID runs only; simulated/invalid excluded)}}\n"
            "\\centering\n"
            "\\begin{tabular}{lcccccc}\n"
            "\\hline\n"
            "Method & Precision & Recall & F1 & Class. Acc. & Traceability & Unsupported \\\\\n"
            "\\hline\n"
            + "\n".join(rows_tex)
            + "\n\\hline\n"
            "\\end{tabular}\n"
            "\\end{table}\n"
        )

    def generate_evidence_pdf(self, benchmark_version: str | None = None, output_path: Path | None = None) -> bytes:
        """Generate a real PDF Research Implementation & Evidence Report from persisted DB data."""
        summary = self.eval_svc.get_dashboard_summary(benchmark_version=benchmark_version)
        agg = self.eval_svc.get_valid_aggregated_metrics(benchmark_version=benchmark_version)
        iaa = self.eval_svc.compute_iaa()

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter, title="BRM Workbench Research Evidence Report")
        styles = getSampleStyleSheet()
        h1 = styles["Heading1"]
        h2 = styles["Heading2"]
        body = styles["BodyText"]
        mono = ParagraphStyle("Mono", parent=body, fontName="Courier", fontSize=8, leading=10)

        story = [
            Paragraph("BRM Workbench — Research Implementation Evidence Report", h1),
            Paragraph(
                f"Generated (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} | "
                "Author: Cherag Saxena (Hybrid LLM + Static Analysis S2R Pipeline)",
                body,
            ),
            Spacer(1, 12),
        ]

        bv = summary.get("loaded_benchmark")
        story.append(Paragraph("1. Benchmark Corpus Status", h2))
        if bv:
            story.append(
                Paragraph(
                    f"Version: <b>{bv['version']}</b> ({bv['dataset_kind']}) | "
                    f"Official BRM-v1.1.1: <b>{bv['is_official_benchmark']}</b> | "
                    f"Frozen: <b>{bv['is_frozen']}</b> | Validation: <b>{bv['validation_status']}</b> | "
                    f"Cases: <b>{bv['total_cases']}</b> | Ground-Truth Rules: <b>{bv['total_rules']}</b>",
                    body,
                )
            )
            story.append(Paragraph(f"Source SHA-256: {bv['source_hash']}", mono))
            story.append(Paragraph(f"Ground-Truth SHA-256: {bv['ground_truth_hash']}", mono))
        else:
            story.append(Paragraph("No benchmark corpus currently loaded in database.", body))
        story.append(Spacer(1, 10))

        story.append(Paragraph("2. Validated Scientific Results (VALID Runs Only)", h2))
        valid_runs = agg["valid_runs"]
        if valid_runs:
            table_data = [["Experiment", "Mode", "Model", "P", "R", "F1", "TS", "URR"]]
            for r in valid_runs:
                om = next((m for m in r["metrics"] if m["scope_type"] == "overall"), None)
                if not om:
                    continue
                fmt = lambda x: f"{x * 100:.1f}%" if x is not None else "Unavailable"
                table_data.append([
                    r["name"][:22],
                    f"{r['mode']}" + (f" ({r['ablation_code']})" if r["ablation_code"] else ""),
                    r["model_id"][:18],
                    fmt(om["precision"]),
                    fmt(om["recall"]),
                    fmt(om["f1"]),
                    fmt(om["traceability"]),
                    fmt(om["unsupported_rate"]),
                ])
            tbl = Table(table_data, repeatRows=1)
            tbl.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#18222d")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ])
            )
            story.append(tbl)
        else:
            story.append(
                Paragraph(
                    "No VALID research benchmark runs are recorded yet. INVALID and SUPERSEDED runs "
                    f"({agg['excluded_runs_count']}) are strictly excluded from scientific tables.",
                    body,
                )
            )
        story.append(Spacer(1, 10))

        story.append(Paragraph("3. Human Evaluation & Inter-Annotator Agreement (Cohen's Kappa)", h2))
        if iaa["available"]:
            story.append(
                Paragraph(
                    f"Annotators: {', '.join(iaa['annotators_compared'])} | "
                    f"Overlapping items: {iaa['overlapping_items']} | "
                    f"Kappa scores: {iaa['kappa_by_dimension']}",
                    body,
                )
            )
        else:
            story.append(Paragraph(iaa["message"], body))

        doc.build(story)
        pdf_bytes = buf.getvalue()
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(pdf_bytes)
        return pdf_bytes
