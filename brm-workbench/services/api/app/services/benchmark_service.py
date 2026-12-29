"""Benchmark management, immutability, and 5-point validation service (Module C & Section VIII.M)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

WORKBENCH_ROOT = Path(__file__).resolve().parents[4]
if str(WORKBENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKBENCH_ROOT))

from analysis.clang import ClangCpp17Analyzer, ClangUnavailableError  # noqa: E402
from ..core.config import Settings  # noqa: E402
from ..core.security import sha256_json, sha256_text  # noqa: E402
from ..db.models import BenchmarkCase, BenchmarkVersion, GroundTruthRule  # noqa: E402
from ..db.repositories import AuditRepository  # noqa: E402
from ..schemas.benchmark import BenchmarkImportRequest  # noqa: E402
from .validator import extract_constants_and_operators  # noqa: E402

_COMMENT_RE = re.compile(r"//.*?$|/\*.*?\*/", re.MULTILINE | re.DOTALL)
_LEAK_TOKENS = ("RULE:", "GROUND_TRUTH", "GT:", "BEHAVIORAL", "CONSTRAINT", "STRUCTURAL", "BUSINESS RULE")


class BenchmarkFrozenError(RuntimeError):
    """Raised when attempting to modify or overwrite a frozen benchmark version."""


class BenchmarkService:
    """Handles benchmark import, 5-point quality validation, immutability, and export."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.audit = AuditRepository(db)

    def list_versions(self) -> list[BenchmarkVersion]:
        stmt = select(BenchmarkVersion).order_by(BenchmarkVersion.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def get_version_or_raise(self, version: str) -> BenchmarkVersion:
        bv = self.db.scalars(select(BenchmarkVersion).where(BenchmarkVersion.version == version)).first()
        if bv is None:
            raise LookupError(f"Benchmark version '{version}' not found.")
        return bv

    def list_cases(
        self,
        version: str,
        tier: str | None = None,
        domain: str | None = None,
        rule_type: str | None = None,
    ) -> list[BenchmarkCase]:
        bv = self.get_version_or_raise(version)
        stmt = (
            select(BenchmarkCase)
            .options(joinedload(BenchmarkCase.ground_truth_rules))
            .where(BenchmarkCase.benchmark_version_id == bv.id)
        )
        if tier:
            stmt = stmt.where(BenchmarkCase.tier == tier)
        if domain:
            stmt = stmt.where(BenchmarkCase.domain == domain)
        stmt = stmt.order_by(BenchmarkCase.case_code.asc())
        cases = list(self.db.scalars(stmt).unique().all())
        if rule_type:
            cases = [c for c in cases if any(r.rule_type == rule_type for r in c.ground_truth_rules)]
        return cases

    def import_benchmark(self, req: BenchmarkImportRequest) -> BenchmarkVersion:
        existing = self.db.scalars(
            select(BenchmarkVersion).where(BenchmarkVersion.version == req.version)
        ).first()
        if existing is not None:
            if existing.is_frozen:
                raise BenchmarkFrozenError(
                    f"Benchmark version '{req.version}' is frozen and immutable. Create a new version instead."
                )
            # Replace unfrozen mutable draft cleanly
            self.db.delete(existing)
            self.db.flush()

        # Official BRM-v1.1.1 safeguard: never claim official benchmark unless counts & flag match
        total_rules = sum(len(c.ground_truth_rules) for c in req.cases)
        is_official = bool(req.is_official_benchmark) and req.dataset_kind == "official_benchmark"
        if req.dataset_kind == "development_fixture":
            is_official = False

        source_hash_parts: list[str] = []
        gt_hash_parts: list[dict[str, Any]] = []

        bv = BenchmarkVersion(
            version=req.version.strip(),
            name=req.name.strip(),
            description=req.description.strip(),
            dataset_kind=req.dataset_kind,
            is_official_benchmark=is_official,
            is_frozen=False,
            validation_status="UNVALIDATED",
            total_cases=len(req.cases),
            total_rules=total_rules,
            metadata_json=req.metadata,
        )
        self.db.add(bv)
        self.db.flush()

        for c in req.cases:
            c_hash = sha256_text(c.source_code)
            lines = c.source_code.splitlines()
            source_hash_parts.append(f"{c.case_code}:{c.file_name}:{c_hash}")
            bc = BenchmarkCase(
                benchmark_version_id=bv.id,
                case_code=c.case_code,
                title=c.title,
                tier=c.tier,
                domain=c.domain,
                file_name=c.file_name,
                source_code=c.source_code,
                line_count=len(lines),
                source_hash=c_hash,
                metadata_json={},
            )
            self.db.add(bc)
            self.db.flush()

            for r in c.ground_truth_rules:
                s_idx = max(0, r.start_line - 1)
                e_idx = min(len(lines), r.end_line)
                span_txt = "\n".join(lines[s_idx:e_idx])
                span_hash = sha256_text(span_txt)
                gt_hash_parts.append(
                    {
                        "case": c.case_code,
                        "rule": r.rule_code,
                        "type": r.rule_type,
                        "cond": r.normalized_condition,
                        "act": r.normalized_action,
                        "span": [r.start_line, r.end_line],
                    }
                )
                self.db.add(
                    GroundTruthRule(
                        benchmark_case_id=bc.id,
                        rule_code=r.rule_code,
                        rule_statement=r.rule_statement,
                        rule_type=r.rule_type,
                        normalized_condition=r.normalized_condition,
                        normalized_action=r.normalized_action,
                        condition_variants_json=r.condition_variants,
                        constants_json=r.constants,
                        source_file=r.source_file,
                        start_line=r.start_line,
                        end_line=r.end_line,
                        span_hash=span_hash,
                    )
                )

        bv.source_hash = sha256_text("|".join(sorted(source_hash_parts)))
        bv.ground_truth_hash = sha256_json(gt_hash_parts)
        self.db.flush()

        # Run deterministic validation immediately; freeze if requested
        self.validate_version(bv.version, run_clang_compile_check=True)
        self.db.refresh(bv)
        if req.freeze:
            bv.is_frozen = True
            bv.frozen_at = datetime.now(timezone.utc)
        self.audit.record(
            entity_type="benchmark_version",
            entity_id=bv.id,
            event_type="benchmark_imported",
            details={
                "version": bv.version,
                "cases": bv.total_cases,
                "rules": bv.total_rules,
                "is_official": bv.is_official_benchmark,
                "is_frozen": bv.is_frozen,
            },
        )
        self.db.commit()
        self.db.refresh(bv)
        return bv

    def import_dev_fixtures_if_missing(self) -> BenchmarkVersion:
        existing = self.db.scalars(
            select(BenchmarkVersion).where(BenchmarkVersion.version == "DEV-FIXTURES-v0.1")
        ).first()
        if existing is not None:
            return existing
        fixture_path = WORKBENCH_ROOT / "benchmark" / "fixtures" / "dev_fixtures_v0_1.json"
        raw = json.loads(fixture_path.read_text(encoding="utf-8"))
        req = BenchmarkImportRequest.model_validate(raw)
        return self.import_benchmark(req)

    def freeze_version(self, version: str) -> BenchmarkVersion:
        bv = self.get_version_or_raise(version)
        if not bv.is_frozen:
            bv.is_frozen = True
            bv.frozen_at = datetime.now(timezone.utc)
            self.audit.record(
                entity_type="benchmark_version",
                entity_id=bv.id,
                event_type="benchmark_frozen",
                details={"version": bv.version, "source_hash": bv.source_hash, "ground_truth_hash": bv.ground_truth_hash},
            )
            self.db.commit()
            self.db.refresh(bv)
        return bv

    def validate_version(self, version: str, run_clang_compile_check: bool = True) -> dict[str, Any]:
        """Run the 5-point benchmark quality control checks (Paper Section VIII.M)."""
        bv = self.get_version_or_raise(version)
        cases = self.list_cases(version)

        compile_failures: list[dict[str, Any]] = []
        span_failures: list[dict[str, Any]] = []
        constant_failures: list[dict[str, Any]] = []
        duplicate_rules: list[str] = []
        comment_leaks: list[dict[str, Any]] = []

        seen_rule_codes: set[str] = set()
        seen_signatures: set[tuple[str, int, int, str]] = set()
        clang_checked = 0

        analyzer: ClangCpp17Analyzer | None = None
        if run_clang_compile_check:
            analyzer = ClangCpp17Analyzer(
                clang_binary_path=self.settings.clang_binary_path,
                clang_target_triple=self.settings.clang_target_triple,
                timeout_seconds=self.settings.clang_timeout_seconds,
            )
            if not analyzer.toolchain.available:
                analyzer = None

        for c in cases:
            lines = c.source_code.splitlines()

            # 1. C++17 Clang compilation check
            if analyzer is not None:
                clang_checked += 1
                with tempfile.TemporaryDirectory(prefix="brm_bench_qc_") as td:
                    try:
                        res = analyzer.analyze_project(Path(td), {c.file_name: c.source_code})
                        if res.has_errors:
                            compile_failures.append(
                                {
                                    "case_code": c.case_code,
                                    "errors": [d.message for d in res.diagnostics if d.severity in ("error", "fatal error")],
                                }
                            )
                    except ClangUnavailableError:
                        pass

            # 5. Comment-leak detection
            for m in _COMMENT_RE.finditer(c.source_code):
                comment_txt = m.group(0)
                upper = comment_txt.upper()
                if any(tok in upper for tok in _LEAK_TOKENS) or any(
                    r.rule_statement.lower()[:24] in comment_txt.lower() for r in c.ground_truth_rules if len(r.rule_statement) >= 24
                ):
                    comment_leaks.append({"case_code": c.case_code, "comment": comment_txt[:120]})

            for r in c.ground_truth_rules:
                # 4. Duplicate rule checks
                if r.rule_code in seen_rule_codes:
                    duplicate_rules.append(r.rule_code)
                seen_rule_codes.add(r.rule_code)

                sig = (c.case_code, r.start_line, r.end_line, r.normalized_condition)
                if sig in seen_signatures:
                    duplicate_rules.append(f"{r.rule_code} (duplicate span/condition)")
                seen_signatures.add(sig)

                # 2. Ground-truth line-span check
                if r.start_line < 1 or r.end_line > len(lines) or r.start_line > r.end_line:
                    span_failures.append(
                        {"rule_code": r.rule_code, "reason": f"Invalid line span [{r.start_line}, {r.end_line}] for {len(lines)} lines."}
                    )
                    continue
                span_txt = "\n".join(lines[r.start_line - 1 : r.end_line])
                if not span_txt.strip():
                    span_failures.append({"rule_code": r.rule_code, "reason": "Empty source span."})

                # 3. Constant validation against source span
                span_consts, _ = extract_constants_and_operators(span_txt)
                declared_consts = list(r.constants_json or [])
                missing = [cn for cn in declared_consts if cn not in span_consts and cn not in span_txt]
                if missing:
                    constant_failures.append({"rule_code": r.rule_code, "missing_constants": missing})

        all_ok = (
            len(compile_failures) == 0
            and len(span_failures) == 0
            and len(constant_failures) == 0
            and len(duplicate_rules) == 0
            and len(comment_leaks) == 0
        )
        # Verify official BRM-v1.1.1 completeness if flagged as official
        official_spec_errors: list[str] = []
        if bv.is_official_benchmark:
            if bv.total_cases != 50:
                official_spec_errors.append(f"Official BRM-v1.1.1 requires 50 cases (found {bv.total_cases}).")
            if bv.total_rules != 64:
                official_spec_errors.append(f"Official BRM-v1.1.1 requires 64 rules (found {bv.total_rules}).")
            if official_spec_errors:
                all_ok = False

        report = {
            "version": bv.version,
            "is_official_benchmark": bv.is_official_benchmark,
            "clang_compiled_cases": clang_checked,
            "total_cases": bv.total_cases,
            "total_rules": bv.total_rules,
            "compile_failures": compile_failures,
            "span_failures": span_failures,
            "constant_failures": constant_failures,
            "duplicate_rules": duplicate_rules,
            "comment_leaks": comment_leaks,
            "official_spec_errors": official_spec_errors,
            "passed": all_ok,
        }
        bv.validation_status = "PASSED" if all_ok else "FAILED"
        bv.validation_report_json = report
        self.db.commit()
        self.db.refresh(bv)
        return report

    def export_version(self, version: str) -> dict[str, Any]:
        bv = self.get_version_or_raise(version)
        cases = self.list_cases(version)
        return {
            "version": bv.version,
            "name": bv.name,
            "description": bv.description,
            "dataset_kind": bv.dataset_kind,
            "is_official_benchmark": bv.is_official_benchmark,
            "is_frozen": bv.is_frozen,
            "validation_status": bv.validation_status,
            "source_hash": bv.source_hash,
            "ground_truth_hash": bv.ground_truth_hash,
            "metadata": bv.metadata_json,
            "cases": [
                {
                    "case_code": c.case_code,
                    "title": c.title,
                    "tier": c.tier,
                    "domain": c.domain,
                    "file_name": c.file_name,
                    "source_code": c.source_code,
                    "source_hash": c.source_hash,
                    "ground_truth_rules": [
                        {
                            "rule_code": r.rule_code,
                            "rule_statement": r.rule_statement,
                            "rule_type": r.rule_type,
                            "normalized_condition": r.normalized_condition,
                            "normalized_action": r.normalized_action,
                            "condition_variants": r.condition_variants_json,
                            "constants": r.constants_json,
                            "source_file": r.source_file,
                            "start_line": r.start_line,
                            "end_line": r.end_line,
                            "span_hash": r.span_hash,
                        }
                        for r in c.ground_truth_rules
                    ],
                }
                for c in cases
            ],
        }
