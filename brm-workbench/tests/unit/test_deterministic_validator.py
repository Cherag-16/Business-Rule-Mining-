"""Unit tests for the Independent Deterministic Rule Validator (Eq. 6 & Section 7)."""

from __future__ import annotations

import sys
from pathlib import Path

WORKBENCH_ROOT = Path(__file__).resolve().parents[2]
API_ROOT = WORKBENCH_ROOT / "services" / "api"
for p in (str(WORKBENCH_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.db.models import EvidenceItem, EvidencePackage, GroundTruthRule, Prediction  # noqa: E402
from app.services.validator import DeterministicRuleValidator, canonicalize_condition  # noqa: E402


def _make_gt() -> GroundTruthRule:
    return GroundTruthRule(
        id="gt-1",
        benchmark_case_id="case-1",
        rule_code="BRM-C-001-R1",
        rule_statement="A loan is approved when credit score is at least 700 and annual income exceeds 50000.",
        rule_type="Behavioral",
        normalized_condition="creditScore >= 700 && annualIncome > 50000",
        normalized_action="return true;",
        condition_variants_json=[],
        constants_json=["700", "50000"],
        source_file="loan.cpp",
        start_line=2,
        end_line=3,
        span_hash="abc",
    )


def _make_evidence() -> dict[str, tuple[EvidencePackage, list[EvidenceItem]]]:
    pkg = EvidencePackage(
        id="pkg-1",
        analysis_run_id="ar-1",
        candidate_id="c-1",
        slice_id="s-1",
        package_code="EV-001",
        function_name="approveLoan",
        file_path="loan.cpp",
        start_line=2,
        end_line=3,
        condition_text="creditScore >= 700 && annualIncome > 50000",
        action_text="return true;",
        dependencies_json=["creditScore", "annualIncome"],
        call_relationships_json=[],
        payload_json={},
        source_hash="deadbeef",
    )
    items = [
        EvidenceItem(
            id="ei-1",
            evidence_package_id="pkg-1",
            evidence_id="S1",
            source_file="loan.cpp",
            start_line=2,
            end_line=2,
            start_col=1,
            end_col=50,
            content="if (creditScore >= 700 && annualIncome > 50000) {",
            role="predicate",
        ),
        EvidenceItem(
            id="ei-2",
            evidence_package_id="pkg-1",
            evidence_id="S2",
            source_file="loan.cpp",
            start_line=3,
            end_line=3,
            start_col=1,
            end_col=20,
            content="return true;",
            role="action",
        ),
    ]
    return {"pkg-1": (pkg, items)}


def _make_pred(**overrides) -> Prediction:
    defaults = dict(
        id="pred-1",
        experiment_id="exp-1",
        benchmark_case_id="case-1",
        model_call_id=None,
        candidate_id="c-1",
        evidence_package_id="pkg-1",
        rule_code="R1",
        natural_language_rule="A loan is approved when creditScore is >= 700 and annualIncome > 50000.",
        rule_type="Behavioral",
        normalized_condition="creditScore >= 700 AND annualIncome > 50000",
        normalized_action="return true",
        constants_json=["700", "50000"],
        source_file="loan.cpp",
        start_line=2,
        end_line=3,
        evidence_ids_json=["S1", "S2"],
        unsupported_assumptions_json=[],
        support_score=1.0,
        raw_output_json={"insufficient_evidence": False},
        normalized_repr_json={},
        prediction_hash="h1",
    )
    defaults.update(overrides)
    return Prediction(**defaults)


def test_canonicalizer_preserves_operator_strictness() -> None:
    assert canonicalize_condition("annualIncome > 50000 && creditScore >= 700") == canonicalize_condition(
        "700 <= creditScore AND annualIncome > 50000"
    )
    assert canonicalize_condition("creditScore > 700") != canonicalize_condition("creditScore >= 700")


def test_validator_passes_strict_tp() -> None:
    v = DeterministicRuleValidator()
    outcomes = v.validate_against_ground_truth([_make_pred()], [_make_gt()], _make_evidence(), {"loan.cpp": 6})
    assert len(outcomes) == 1
    o = outcomes[0]
    assert o.is_tp is True
    assert o.is_traceable is True
    assert o.is_unsupported is False
    assert o.classification == "TP"
    assert o.error_category is None


def test_validator_rejects_flipped_operator_and_changed_constant() -> None:
    v = DeterministicRuleValidator()
    # >= changed to >
    o_op = v.validate_against_ground_truth(
        [_make_pred(normalized_condition="creditScore > 700 && annualIncome > 50000")],
        [_make_gt()],
        _make_evidence(),
        {"loan.cpp": 6},
    )[0]
    assert o_op.is_tp is False
    assert o_op.kc_pass is False
    assert o_op.classification == "FP"

    # 700 changed to 750
    o_const = v.validate_against_ground_truth(
        [_make_pred(normalized_condition="creditScore >= 750 && annualIncome > 50000")],
        [_make_gt()],
        _make_evidence(),
        {"loan.cpp": 6},
    )[0]
    assert o_const.is_tp is False
    assert o_const.kc_pass is False
    assert o_const.us_pass is False


def test_validator_rejects_wrong_action_wrong_type_missing_evidence_bad_span_unsupported_and_duplicate() -> None:
    v = DeterministicRuleValidator()
    ev = _make_evidence()
    gt = [_make_gt()]

    # Wrong action
    o_act = v.validate_against_ground_truth(
        [_make_pred(normalized_action="return false;")], gt, ev, {"loan.cpp": 6}
    )[0]
    assert o_act.is_tp is False and o_act.ac_pass is False and o_act.error_category == "wrong_action"

    # Wrong type
    o_type = v.validate_against_ground_truth(
        [_make_pred(rule_type="Constraint")], gt, ev, {"loan.cpp": 6}
    )[0]
    assert o_type.is_tp is False and o_type.tc_pass is False and o_type.error_category == "wrong_type"

    # Missing/nonexistent evidence ID
    o_ev = v.validate_against_ground_truth(
        [_make_pred(evidence_ids_json=["S99"])], gt, ev, {"loan.cpp": 6}
    )[0]
    assert o_ev.is_tp is False and o_ev.evidence_pass is False and o_ev.is_traceable is False

    # Invalid source span
    o_span = v.validate_against_ground_truth(
        [_make_pred(start_line=99, end_line=105)], gt, ev, {"loan.cpp": 6}
    )[0]
    assert o_span.is_tp is False and o_span.span_pass is False

    # Unsupported claim
    o_unsup = v.validate_against_ground_truth(
        [_make_pred(unsupported_assumptions_json=["Assumes applicant is over 21"])], gt, ev, {"loan.cpp": 6}
    )[0]
    assert o_unsup.is_tp is False and o_unsup.us_pass is False and o_unsup.error_category == "unsupported_claim"

    # Duplicate predictions for same GT rule -> only 1 TP, second is FP
    dups = v.validate_against_ground_truth(
        [_make_pred(id="p1"), _make_pred(id="p2")], gt, ev, {"loan.cpp": 6}
    )
    assert [d.classification for d in dups] == ["TP", "FP"]
    assert dups[1].duplicate_pass is False
