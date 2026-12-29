"""Frozen versioned prompt templates for BRM Workbench (Cherag Saxena, Sections V.E, VI.C-D, VIII.O)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any


FROZEN_SYSTEM_PROMPT = (
    "You are a software reverse-engineering assistant.\n"
    "Extract business rules using ONLY the supplied source evidence.\n"
    "Do not invent policies, thresholds, entities, or outcomes.\n"
    "Every rule must cite the supplied evidence identifiers.\n"
    "Preserve all comparison operators, numeric constants, logical operators, and action semantics.\n"
    "If the evidence is insufficient, explicitly report insufficient evidence.\n"
    "Return a structured rule object with rule statement, type, condition, action, "
    "source locations, evidence identifiers, and unsupported assumptions."
)

LLM_ONLY_SYSTEM_PROMPT = (
    "You are a software reverse-engineering assistant.\n"
    "Analyze the provided legacy C++17 source code and extract embedded business rules.\n"
    "Preserve all comparison operators, numeric constants, logical operators, and action semantics.\n"
    "Classify each rule strictly as Behavioral, Constraint, or Structural.\n"
    "Return JSON containing a list of extracted rules with rule_id, natural_language_rule, rule_type, "
    "condition, action, constants, source_file, start_line, end_line, evidence_ids, and unsupported_assumptions."
)

RESPONSE_JSON_SCHEMA_HINT = (
    'Respond strictly with valid JSON matching:\n'
    '{\n'
    '  "rules": [\n'
    '    {\n'
    '      "rule_id": "string",\n'
    '      "natural_language_rule": "string",\n'
    '      "rule_type": "Behavioral | Constraint | Structural",\n'
    '      "condition": "exact normalized boolean/relational predicate",\n'
    '      "action": "exact normalized action or outcome",\n'
    '      "constants": ["string"],\n'
    '      "source_file": "string",\n'
    '      "start_line": 0,\n'
    '      "end_line": 0,\n'
    '      "evidence_ids": ["S1"],\n'
    '      "unsupported_assumptions": ["string"],\n'
    '      "insufficient_evidence": false\n'
    '    }\n'
    '  ]\n'
    '}'
)


@dataclass(frozen=True)
class FrozenPromptSpec:
    version: str
    mode: str
    ablation_code: str | None
    system_prompt: str
    user_template: str
    sha256_hash: str


def _make_spec(version: str, mode: str, ablation_code: str | None, system_prompt: str, user_template: str) -> FrozenPromptSpec:
    digest = hashlib.sha256(f"{version}\n{system_prompt}\n{user_template}".encode("utf-8")).hexdigest()
    return FrozenPromptSpec(
        version=version,
        mode=mode,
        ablation_code=ablation_code,
        system_prompt=system_prompt,
        user_template=user_template,
        sha256_hash=digest,
    )


FROZEN_PROMPTS: dict[tuple[str, str | None], FrozenPromptSpec] = {
    ("hybrid", None): _make_spec(
        version="hybrid-s2r-v1.0.0",
        mode="hybrid",
        ablation_code=None,
        system_prompt=FROZEN_SYSTEM_PROMPT,
        user_template=(
            "Extract the business rule represented by the following statically constructed evidence package.\n"
            "Cite ONLY the supplied evidence_ids (S1..Sn).\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "EVIDENCE_PACKAGE_JSON:\n{{EVIDENCE_JSON}}"
        ),
    ),
    ("llm_only", None): _make_spec(
        version="llm-only-focus-v1.0.0",
        mode="llm_only",
        ablation_code=None,
        system_prompt=LLM_ONLY_SYSTEM_PROMPT,
        user_template=(
            "Focus Hint: Identify all conditional business decisions, validation constraints, and structural "
            "rules implemented in the C++17 source below.\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "FILE: {{FILE_PATH}}\n"
            "SOURCE_CODE:\n```cpp\n{{RAW_SOURCE}}\n```"
        ),
    ),
    ("hybrid", "A1"): _make_spec(
        version="ablation-A1-no-slice-v1.0.0",
        mode="hybrid",
        ablation_code="A1",
        system_prompt=FROZEN_SYSTEM_PROMPT,
        user_template=(
            "Ablation A1 (No program slicing; full static candidate + dependency/call context + full function).\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "STATIC_CONTEXT_JSON:\n{{EVIDENCE_JSON}}\n\n"
            "FULL_SOURCE:\n```cpp\n{{RAW_SOURCE}}\n```"
        ),
    ),
    ("hybrid", "A2"): _make_spec(
        version="ablation-A2-no-ddg-cg-v1.0.0",
        mode="hybrid",
        ablation_code="A2",
        system_prompt=FROZEN_SYSTEM_PROMPT,
        user_template=(
            "Ablation A2 (No def-use or call-graph context; candidate slice only).\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "MINIMAL_SLICE_JSON:\n{{EVIDENCE_JSON}}"
        ),
    ),
    ("hybrid", "A3"): _make_spec(
        version="ablation-A3-no-evidence-ids-v1.0.0",
        mode="hybrid",
        ablation_code="A3",
        system_prompt=(
            "You are a software reverse-engineering assistant. Extract business rules from the provided "
            "C++ code fragment. Preserve operators, constants, and actions. Return structured JSON rules."
        ),
        user_template=(
            "Ablation A3 (No explicit evidence IDs or traceability links).\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "CODE_FRAGMENT:\n```cpp\n{{SLICE_CODE}}\n```"
        ),
    ),
    ("hybrid", "A4"): _make_spec(
        version="ablation-A4-calibration-v1.0.0",
        mode="hybrid",
        ablation_code="A4",
        system_prompt=FROZEN_SYSTEM_PROMPT,
        user_template=(
            "Ablation A4 (Controlled calibration comparison without ground-truth guidance leakage).\n"
            f"{RESPONSE_JSON_SCHEMA_HINT}\n\n"
            "EVIDENCE_PACKAGE_JSON:\n{{EVIDENCE_JSON}}"
        ),
    ),
}


def get_frozen_prompt(mode: str, ablation_code: str | None = None) -> FrozenPromptSpec:
    key = (mode, ablation_code)
    if key in FROZEN_PROMPTS:
        return FROZEN_PROMPTS[key]
    if mode == "hybrid":
        return FROZEN_PROMPTS[("hybrid", None)]
    return FROZEN_PROMPTS[("llm_only", None)]


def render_prompt_payload(
    spec: FrozenPromptSpec,
    evidence_payload: dict[str, Any] | None = None,
    raw_source: str = "",
    file_path: str = "",
    slice_code: str = "",
) -> str:
    rendered = spec.user_template
    ev_json = json.dumps(evidence_payload or {}, indent=2)
    rendered = rendered.replace("{{EVIDENCE_JSON}}", ev_json)
    rendered = rendered.replace("{{RAW_SOURCE}}", raw_source)
    rendered = rendered.replace("{{FILE_PATH}}", file_path)
    rendered = rendered.replace("{{SLICE_CODE}}", slice_code)
    return rendered
