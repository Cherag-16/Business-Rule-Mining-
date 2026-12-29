"""
Independent Deterministic Rule Validator implementing Eq. (6) and Section VIII.K / X.
Never allows the LLM to validate its own output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from ..db.models import EvidenceItem, EvidencePackage, GroundTruthRule, Prediction


_REL_OPS = {">=", "<=", "==", "!=", ">", "<"}
_FLIP_OP = {">=": "<=", "<=": ">=", ">": "<", "<": ">", "==": "==", "!=": "!="}
_NEG_OP = {">=": "<", "<=": ">", ">": "<=", "<": ">=", "==": "!=", "!=": "=="}
_TOKEN_RE = re.compile(
    r'\s*(>=|<=|==|!=|&&|\|\||->|[()!<>+\-*/%,]|\d+(?:\.\d+)?|"[^"]*"|\'[^\']*\'|[A-Za-z_][A-Za-z0-9_.:]*)'
)
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


def _norm_num(tok: str) -> str:
    try:
        val = float(tok)
        if val.is_integer():
            return str(int(val))
        return f"{val:g}"
    except ValueError:
        return tok


@dataclass(frozen=True)
class ExprNode:
    kind: str  # and | or | not | cmp | atom
    op: str = ""
    args: tuple[Any, ...] = ()

    def canonical(self) -> str:
        if self.kind == "and":
            parts = sorted({a.canonical() for a in self.args})
            return " && ".join(parts)
        if self.kind == "or":
            parts = sorted({a.canonical() for a in self.args})
            return " || ".join(parts)
        if self.kind == "not":
            return f"!({self.args[0].canonical()})"
        if self.kind == "cmp":
            return f"{self.args[0]} {self.op} {self.args[1]}"
        return str(self.args[0])


class _PredicateParser:
    """Recursive-descent parser for C++ / normalized business-rule boolean predicates."""

    def __init__(self, text: str) -> None:
        raw = text.strip()
        # Normalize English logical keywords outside quotes
        tokens = _TOKEN_RE.findall(raw)
        mapped: list[str] = []
        for t in tokens:
            low = t.lower()
            if low == "and":
                mapped.append("&&")
            elif low == "or":
                mapped.append("||")
            elif low == "not":
                mapped.append("!")
            else:
                mapped.append(t)
        self.tokens = mapped
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> str:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> ExprNode | None:
        if not self.tokens:
            return None
        node = self._parse_or()
        return _simplify(node)

    def _parse_or(self) -> ExprNode:
        left = self._parse_and()
        items = [left]
        while self.peek() == "||":
            self.consume()
            items.append(self._parse_and())
        return ExprNode("or", args=tuple(items)) if len(items) > 1 else items[0]

    def _parse_and(self) -> ExprNode:
        left = self._parse_not()
        items = [left]
        while self.peek() == "&&":
            self.consume()
            items.append(self._parse_not())
        return ExprNode("and", args=tuple(items)) if len(items) > 1 else items[0]

    def _parse_not(self) -> ExprNode:
        if self.peek() == "!":
            self.consume()
            return ExprNode("not", args=(self._parse_not(),))
        return self._parse_primary()

    def _parse_primary(self) -> ExprNode:
        if self.peek() == "(":
            self.consume()
            inner = self._parse_or()
            if self.peek() == ")":
                self.consume()
            return inner

        # Read comparison or atom up to logical operator or unmatched ')'
        lhs_tokens: list[str] = []
        depth = 0
        while self.peek() is not None:
            tok = self.peek()
            assert tok is not None
            if depth == 0 and tok in ("&&", "||", ")"):
                break
            if depth == 0 and tok in _REL_OPS:
                op = self.consume()
                rhs_tokens: list[str] = []
                while self.peek() is not None:
                    rt = self.peek()
                    assert rt is not None
                    if depth == 0 and rt in ("&&", "||", ")"):
                        break
                    if rt == "(":
                        depth += 1
                    elif rt == ")" and depth > 0:
                        depth -= 1
                    rhs_tokens.append(self.consume())
                return _make_cmp("".join(_join_expr(lhs_tokens)), op, "".join(_join_expr(rhs_tokens)))
            if tok == "(":
                depth += 1
            elif tok == ")" and depth > 0:
                depth -= 1
            lhs_tokens.append(self.consume())

        atom = "".join(_join_expr(lhs_tokens)).strip()
        return ExprNode("atom", args=(atom,))


def _join_expr(tokens: list[str]) -> list[str]:
    out: list[str] = []
    for i, tok in enumerate(tokens):
        if tok in ("+", "-", "*", "/", "%") and i > 0:
            out.append(f" {tok} ")
        else:
            out.append(tok)
    return out


def _make_cmp(lhs: str, op: str, rhs: str) -> ExprNode:
    l = _norm_num(lhs.strip())
    r = _norm_num(rhs.strip())
    # Normalize `flag == true` -> `flag`, `flag == false` -> `!flag`
    if r == "true" and op == "==":
        return ExprNode("atom", args=(l,))
    if r == "false" and op == "==":
        return ExprNode("not", args=(ExprNode("atom", args=(l,)),))
    if r == "true" and op == "!=":
        return ExprNode("not", args=(ExprNode("atom", args=(l,)),))
    if r == "false" and op == "!=":
        return ExprNode("atom", args=(l,))
    # Flip `700 <= creditScore` -> `creditScore >= 700`
    if _NUMBER_RE.match(l) and not _NUMBER_RE.match(r):
        return ExprNode("cmp", op=_FLIP_OP[op], args=(r, l))
    return ExprNode("cmp", op=op, args=(l, r))


def _simplify(node: ExprNode) -> ExprNode:
    if node.kind == "not":
        inner = _simplify(node.args[0])
        if inner.kind == "not":
            return inner.args[0]
        if inner.kind == "cmp" and inner.op in _NEG_OP:
            return ExprNode("cmp", op=_NEG_OP[inner.op], args=inner.args)
        if inner.kind == "and":
            return _simplify(ExprNode("or", args=tuple(ExprNode("not", args=(a,)) for a in inner.args)))
        if inner.kind == "or":
            return _simplify(ExprNode("and", args=tuple(ExprNode("not", args=(a,)) for a in inner.args)))
        return ExprNode("not", args=(inner,))

    if node.kind in ("and", "or"):
        flat: list[ExprNode] = []
        for a in node.args:
            sa = _simplify(a)
            if sa.kind == node.kind:
                flat.extend(sa.args)
            else:
                flat.append(sa)
        # Deduplicate preserving canonical sort
        dedup: dict[str, ExprNode] = {x.canonical(): x for x in flat}
        items = tuple(dedup[k] for k in sorted(dedup.keys()))
        if len(items) == 1:
            return items[0]
        return ExprNode(node.kind, args=items)

    return node


def canonicalize_condition(expr: str) -> str:
    parsed = _PredicateParser(expr).parse()
    if parsed is None:
        return expr.strip()
    return parsed.canonical()


def extract_constants_and_operators(expr: str) -> tuple[list[str], list[str]]:
    tokens = _TOKEN_RE.findall(expr or "")
    consts: list[str] = []
    ops: list[str] = []
    for t in tokens:
        low = t.lower()
        if low == "and":
            ops.append("&&")
        elif low == "or":
            ops.append("||")
        elif low == "not":
            ops.append("!")
        elif t in _REL_OPS or t in ("&&", "||", "!"):
            ops.append(t)
        elif _NUMBER_RE.match(t):
            consts.append(_norm_num(t))
        elif (t.startswith('"') and t.endswith('"')) or (t.startswith("'") and t.endswith("'")) or t in ("true", "false"):
            consts.append(t)
    return sorted(consts), sorted(ops)


def normalize_action_text(action: str) -> str:
    cleaned = " ".join((action or "").strip().rstrip(";").split())
    low = cleaned.lower()
    if low in ("approve", "approve loan", "approved", "grant", "allow", "accept"):
        return "return true"
    if low in ("reject", "reject loan", "deny", "decline"):
        return "return false"
    if low.startswith("return "):
        val = cleaned[7:].strip()
        return f"return {_norm_num(val)}"
    return cleaned


def actions_equivalent(pred_action: str, expected_action: str) -> bool:
    p = normalize_action_text(pred_action)
    e = normalize_action_text(expected_action)
    if p == e:
        return True
    # Allow equivalent whitespace around assignment/operators
    if re.sub(r"\s+", "", p) == re.sub(r"\s+", "", e):
        return True
    return False


def conditions_equivalent(pred_cond: str, expected_cond: str, variants: list[str] | None = None) -> bool:
    p_canon = canonicalize_condition(pred_cond)
    targets = [expected_cond] + list(variants or [])
    for t in targets:
        if p_canon == canonicalize_condition(t):
            return True
    return False


@dataclass
class ValidationOutcome:
    prediction_id: str | None
    ground_truth_rule_id: str | None
    cc_pass: bool
    ac_pass: bool
    kc_pass: bool
    tc_pass: bool
    sm_pass: bool
    ga_pass: bool
    evidence_pass: bool
    span_pass: bool
    us_pass: bool
    duplicate_pass: bool
    is_tp: bool
    is_traceable: bool
    is_unsupported: bool
    classification: str  # TP | FP | FN | UNANNOTATED_VERIFIED | UNANNOTATED_FAILED
    error_category: str | None
    failure_explanation: str
    details: dict[str, Any] = field(default_factory=dict)


class DeterministicRuleValidator:
    """Independent deterministic validator for predicted business rules against evidence and GT."""

    def validate_against_ground_truth(
        self,
        predictions: list[Prediction],
        gt_rules: list[GroundTruthRule],
        evidence_by_pkg_id: dict[str, tuple[EvidencePackage, list[EvidenceItem]]],
        file_line_counts: dict[str, int],
        require_evidence_ids: bool = True,
    ) -> list[ValidationOutcome]:
        """
        Validate all predictions for a single benchmark case against its ground-truth rules.
        Emits per-prediction records (TP/FP) plus FN records for unmatched GT rules.
        """
        outcomes: list[ValidationOutcome] = []
        claimed_gt_ids: set[str] = set()

        # Score candidate pairs so best semantic/condition match gets first claim on each GT rule
        def _pair_score(pred: Prediction, gt: GroundTruthRule) -> tuple[int, int, int, int]:
            c_ok = int(conditions_equivalent(pred.normalized_condition, gt.normalized_condition, gt.condition_variants_json))
            a_ok = int(actions_equivalent(pred.normalized_action, gt.normalized_action))
            t_ok = int(pred.rule_type.lower() == gt.rule_type.lower())
            span_ok = int(
                pred.start_line > 0
                and not (pred.end_line < gt.start_line or pred.start_line > gt.end_line)
            )
            return (c_ok, a_ok, t_ok, span_ok)

        for pred in predictions:
            pkg_tuple = evidence_by_pkg_id.get(pred.evidence_package_id or "")
            valid_ev_ids = {it.evidence_id for it in pkg_tuple[1]} if pkg_tuple else set()
            ev_source_text = "\n".join(it.content for it in pkg_tuple[1]) if pkg_tuple else ""

            # Check evidence IDs and source span independently of GT
            cited = list(pred.evidence_ids_json or [])
            if require_evidence_ids and pkg_tuple is not None:
                evidence_pass = len(cited) > 0 and all(eid in valid_ev_ids for eid in cited)
            elif cited and pkg_tuple is not None:
                evidence_pass = all(eid in valid_ev_ids for eid in cited)
            else:
                evidence_pass = pred.start_line > 0

            max_line = file_line_counts.get(pred.source_file, 10_000)
            span_in_bounds = 1 <= pred.start_line <= max(pred.start_line, pred.end_line) <= max_line

            # Find best GT match
            best_gt: GroundTruthRule | None = None
            best_score = (-1, -1, -1, -1)
            for gt in gt_rules:
                sc = _pair_score(pred, gt)
                if sc > best_score:
                    best_score = sc
                    best_gt = gt

            if best_gt is None:
                # No GT rule exists in this case -> False Positive
                us_pass = len(pred.unsupported_assumptions_json or []) == 0
                outcomes.append(
                    ValidationOutcome(
                        prediction_id=pred.id,
                        ground_truth_rule_id=None,
                        cc_pass=False,
                        ac_pass=False,
                        kc_pass=False,
                        tc_pass=False,
                        sm_pass=False,
                        ga_pass=False,
                        evidence_pass=evidence_pass,
                        span_pass=span_in_bounds,
                        us_pass=us_pass,
                        duplicate_pass=True,
                        is_tp=False,
                        is_traceable=evidence_pass and span_in_bounds,
                        is_unsupported=not us_pass or not evidence_pass,
                        classification="FP",
                        error_category="unsupported_claim" if not us_pass else "wrong_evidence",
                        failure_explanation="No ground-truth business rule exists to match this prediction.",
                        details={"predicted_condition": pred.normalized_condition, "predicted_action": pred.normalized_action},
                    )
                )
                continue

            cc_pass = conditions_equivalent(
                pred.normalized_condition, best_gt.normalized_condition, best_gt.condition_variants_json
            )
            ac_pass = actions_equivalent(pred.normalized_action, best_gt.normalized_action)

            pred_cond_consts, pred_ops = extract_constants_and_operators(pred.normalized_condition)
            pred_act_nums = [c for c in extract_constants_and_operators(pred.normalized_action)[0] if c not in ("true", "false")]
            pred_consts = sorted(set(pred_cond_consts) | set(pred_act_nums))

            gt_cond_consts, gt_ops = extract_constants_and_operators(best_gt.normalized_condition)
            gt_act_nums = [c for c in extract_constants_and_operators(best_gt.normalized_action)[0] if c not in ("true", "false")]
            gt_const_set = sorted({_norm_num(c) for c in (best_gt.constants_json or [])} | set(gt_cond_consts) | set(gt_act_nums))
            kc_pass = (sorted(set(pred_consts)) == sorted(set(gt_const_set))) and (sorted(set(pred_ops)) == sorted(set(gt_ops)))

            tc_pass = pred.rule_type.strip().lower() == best_gt.rule_type.strip().lower()
            span_overlaps = not (pred.end_line < best_gt.start_line or pred.start_line > best_gt.end_line)
            span_pass = span_in_bounds and span_overlaps

            # Unsupported claim check: no unsupported_assumptions flagged, and predicted constants appear in evidence
            pred_raw = pred.raw_output_json or {}
            insufficient = bool(pred_raw.get("insufficient_evidence", False))
            has_unsupported_notes = len(pred.unsupported_assumptions_json or []) > 0
            if pkg_tuple is not None and ev_source_text:
                ev_consts, _ = extract_constants_and_operators(ev_source_text)
                ungrounded_consts = [c for c in pred_consts if c not in ev_consts and c not in ("true", "false")]
            else:
                ungrounded_consts = []
            us_pass = (not insufficient) and (not has_unsupported_notes) and (len(ungrounded_consts) == 0)

            # Semantic match requires structured condition + action + non-empty meaningful rule statement
            nl_clean = (pred.natural_language_rule or "").strip()
            sm_pass = cc_pass and ac_pass and kc_pass and len(nl_clean) >= 8 and "[DEV_SIMULATED" not in nl_clean

            # Ground-truth association + duplicate check
            duplicate_pass = best_gt.id not in claimed_gt_ids
            ga_pass = (cc_pass or ac_pass or span_overlaps) and duplicate_pass
            evidence_ok = evidence_pass if require_evidence_ids else True
            is_tp = bool(
                cc_pass
                and ac_pass
                and kc_pass
                and tc_pass
                and sm_pass
                and ga_pass
                and us_pass
                and duplicate_pass
                and evidence_ok
                and span_pass
            )
            if is_tp:
                claimed_gt_ids.add(best_gt.id)
            is_traceable = bool(evidence_pass and span_pass)
            is_unsupported = not us_pass or (require_evidence_ids and not evidence_pass)

            err_cat, reason = _classify_error(
                is_tp=is_tp,
                cc_pass=cc_pass,
                ac_pass=ac_pass,
                kc_pass=kc_pass,
                tc_pass=tc_pass,
                us_pass=us_pass,
                evidence_pass=evidence_pass,
                span_pass=span_pass,
                duplicate_pass=duplicate_pass,
                pred=pred,
                gt=best_gt,
            )

            outcomes.append(
                ValidationOutcome(
                    prediction_id=pred.id,
                    ground_truth_rule_id=best_gt.id,
                    cc_pass=cc_pass,
                    ac_pass=ac_pass,
                    kc_pass=kc_pass,
                    tc_pass=tc_pass,
                    sm_pass=sm_pass,
                    ga_pass=ga_pass,
                    evidence_pass=evidence_pass,
                    span_pass=span_pass,
                    us_pass=us_pass,
                    duplicate_pass=duplicate_pass,
                    is_tp=is_tp,
                    is_traceable=is_traceable,
                    is_unsupported=is_unsupported,
                    classification="TP" if is_tp else "FP",
                    error_category=err_cat,
                    failure_explanation=reason,
                    details={
                        "expected_condition": best_gt.normalized_condition,
                        "predicted_condition": pred.normalized_condition,
                        "expected_action": best_gt.normalized_action,
                        "predicted_action": pred.normalized_action,
                        "expected_type": best_gt.rule_type,
                        "predicted_type": pred.rule_type,
                        "expected_constants": gt_const_set,
                        "predicted_constants": pred_consts,
                        "expected_span": [best_gt.start_line, best_gt.end_line],
                        "predicted_span": [pred.start_line, pred.end_line],
                        "ungrounded_constants": ungrounded_consts,
                    },
                )
            )

        # Any unclaimed ground-truth rules become False Negatives (`missed_rule`)
        for gt in gt_rules:
            if gt.id not in claimed_gt_ids:
                outcomes.append(
                    ValidationOutcome(
                        prediction_id=None,
                        ground_truth_rule_id=gt.id,
                        cc_pass=False,
                        ac_pass=False,
                        kc_pass=False,
                        tc_pass=False,
                        sm_pass=False,
                        ga_pass=False,
                        evidence_pass=False,
                        span_pass=False,
                        us_pass=True,
                        duplicate_pass=True,
                        is_tp=False,
                        is_traceable=False,
                        is_unsupported=False,
                        classification="FN",
                        error_category="missed_rule",
                        failure_explanation=f"Ground-truth rule '{gt.rule_code}' was not recovered.",
                        details={
                            "expected_condition": gt.normalized_condition,
                            "expected_action": gt.normalized_action,
                            "expected_type": gt.rule_type,
                            "expected_span": [gt.start_line, gt.end_line],
                        },
                    )
                )

        return outcomes

    def validate_project_prediction(
        self,
        pred: Prediction,
        evidence_pkg: EvidencePackage | None,
        evidence_items: list[EvidenceItem],
        file_line_counts: dict[str, int],
    ) -> ValidationOutcome:
        """Validate a single prediction extracted from an unannotated user C++17 project."""
        valid_ev_ids = {it.evidence_id for it in evidence_items}
        ev_text = "\n".join(it.content for it in evidence_items)
        cited = list(pred.evidence_ids_json or [])

        if evidence_pkg is not None:
            evidence_pass = len(cited) > 0 and all(eid in valid_ev_ids for eid in cited)
            cc_pass = conditions_equivalent(
                pred.normalized_condition,
                evidence_pkg.payload_json.get("effective_path_condition") or evidence_pkg.condition_text,
                [evidence_pkg.condition_text],
            )
            ac_pass = actions_equivalent(pred.normalized_action, evidence_pkg.action_text)
            pred_c, pred_o = extract_constants_and_operators(f"{pred.normalized_condition} {pred.normalized_action}")
            ev_c, ev_o = extract_constants_and_operators(f"{evidence_pkg.condition_text} {evidence_pkg.action_text}")
            kc_pass = sorted(set(pred_c)) == sorted(set(ev_c)) and sorted(set(pred_o)) == sorted(set(ev_o))
            span_overlaps = not (pred.end_line < evidence_pkg.start_line or pred.start_line > evidence_pkg.end_line)
        else:
            evidence_pass = len(cited) > 0
            cc_pass = bool(pred.normalized_condition.strip())
            ac_pass = bool(pred.normalized_action.strip())
            kc_pass = True
            span_overlaps = True

        max_line = file_line_counts.get(pred.source_file, 10_000)
        span_pass = (1 <= pred.start_line <= max(pred.start_line, pred.end_line) <= max_line) and span_overlaps
        pred_raw = pred.raw_output_json or {}
        us_pass = (
            len(pred.unsupported_assumptions_json or []) == 0
            and not bool(pred_raw.get("insufficient_evidence", False))
        )
        tc_pass = pred.rule_type in ("Behavioral", "Constraint", "Structural")
        sm_pass = cc_pass and ac_pass and kc_pass and len(pred.natural_language_rule.strip()) >= 8
        verified = cc_pass and ac_pass and kc_pass and tc_pass and sm_pass and evidence_pass and span_pass and us_pass

        err_cat, reason = _classify_error(
            is_tp=verified,
            cc_pass=cc_pass,
            ac_pass=ac_pass,
            kc_pass=kc_pass,
            tc_pass=tc_pass,
            us_pass=us_pass,
            evidence_pass=evidence_pass,
            span_pass=span_pass,
            duplicate_pass=True,
            pred=pred,
            gt=None,
            evidence_pkg=evidence_pkg,
        )

        return ValidationOutcome(
            prediction_id=pred.id,
            ground_truth_rule_id=None,
            cc_pass=cc_pass,
            ac_pass=ac_pass,
            kc_pass=kc_pass,
            tc_pass=tc_pass,
            sm_pass=sm_pass,
            ga_pass=False,  # No GT exists in standalone project mode
            evidence_pass=evidence_pass,
            span_pass=span_pass,
            us_pass=us_pass,
            duplicate_pass=True,
            is_tp=False,
            is_traceable=evidence_pass and span_pass,
            is_unsupported=not us_pass or not evidence_pass,
            classification="UNANNOTATED_VERIFIED" if verified else "UNANNOTATED_FAILED",
            error_category=err_cat,
            failure_explanation=reason,
            details={
                "predicted_condition": pred.normalized_condition,
                "expected_condition": evidence_pkg.condition_text if evidence_pkg else "",
                "predicted_action": pred.normalized_action,
                "expected_action": evidence_pkg.action_text if evidence_pkg else "",
                "evidence_text": ev_text,
            },
        )


def _classify_error(
    *,
    is_tp: bool,
    cc_pass: bool,
    ac_pass: bool,
    kc_pass: bool,
    tc_pass: bool,
    us_pass: bool,
    evidence_pass: bool,
    span_pass: bool,
    duplicate_pass: bool,
    pred: Prediction,
    gt: GroundTruthRule | None,
    evidence_pkg: EvidencePackage | None = None,
) -> tuple[str | None, str]:
    if is_tp:
        return None, "All strict condition, action, constant, type, association, and grounding checks passed."

    if not duplicate_pass:
        return "partial_rule", "Duplicate prediction mapping to an already matched ground-truth rule."
    if not us_pass:
        return "unsupported_claim", "Prediction contains unsupported assumptions or constants absent from evidence."
    if not evidence_pass or not span_pass:
        return "wrong_evidence", "Cited evidence IDs or source line spans do not resolve cleanly to source evidence."
    if not kc_pass:
        return "wrong_constant", "Numeric constants or comparison operators were altered or omitted."
    if not cc_pass:
        # Check if predicted condition omits a conjunct present in expected condition -> dependency_omission or partial_rule
        expected_c = gt.normalized_condition if gt else (evidence_pkg.condition_text if evidence_pkg else "")
        if expected_c and "&&" in expected_c and "&&" not in pred.normalized_condition:
            return "partial_rule", f"Predicted condition '{pred.normalized_condition}' captured only part of '{expected_c}'."
        return "wrong_condition", f"Expected condition '{expected_c}', got '{pred.normalized_condition}'."
    if not ac_pass:
        expected_a = gt.normalized_action if gt else (evidence_pkg.action_text if evidence_pkg else "")
        return "wrong_action", f"Expected action '{expected_a}', got '{pred.normalized_action}'."
    if not tc_pass:
        expected_t = gt.rule_type if gt else "Behavioral|Constraint|Structural"
        return "wrong_type", f"Expected rule type '{expected_t}', got '{pred.rule_type}'."
    return "unsupported_claim", "Prediction failed semantic validation criteria."
