"""Shared research constants, taxonomy classes, and paper-reference baseline metadata."""

from __future__ import annotations

RULE_TYPES = ("Behavioral", "Constraint", "Structural")

DIFFICULTY_TIERS = (
    "Simple",
    "Compound",
    "Nested",
    "Data-Dependent",
    "Cross-Function",
)

BENCHMARK_DOMAINS = (
    "Banking",
    "Payroll",
    "Insurance",
    "Billing",
    "Inventory",
    "Fintech",
)

ERROR_TAXONOMY = (
    ("missed_rule", "Ground-truth rule has no matched prediction", "Candidate detection / interpretation"),
    ("wrong_condition", "Predicate or effective path condition differs", "Candidate / slicing / LLM"),
    ("wrong_action", "Action or outcome differs", "Candidate / LLM"),
    ("wrong_constant", "Numeric/literal value or operator is changed or omitted", "Parsing / LLM"),
    ("wrong_type", "Structural / Behavioral / Constraint mismatch", "Classification"),
    ("unsupported_claim", "Semantic statement cannot be justified by evidence", "LLM / validator"),
    ("wrong_evidence", "Rule points to unrelated or insufficient source span", "Evidence construction"),
    ("dependency_omission", "Upstream data/call dependency is absent", "Slicing / graph analysis"),
    ("partial_rule", "Only one component of a multi-part rule is recovered", "Candidate / path analysis"),
)

EXPERIMENT_STATES = (
    "CREATED",
    "PREFLIGHT",
    "RUNNING",
    "EVALUATED",
    "VALID",
    "INVALID",
    "SUPERSEDED",
)

# Published reference constants (BRM-v1.1.1, Section IX, Table XI.A).
PAPER_REFERENCE_BASELINE = {
    "citation": "Cherag Saxena, 'A Hybrid LLM and Static Analysis Framework for Automated Business Rule Mining from Legacy C++ Systems'",
    "benchmark_version": "BRM-v1.1.1",
    "total_cases": 50,
    "total_rules": 64,
    "tier_distribution": {tier: 10 for tier in DIFFICULTY_TIERS},
    "rule_class_distribution": {"Behavioral": 40, "Constraint": 12, "Structural": 12},
    "results": {
        "static_only": {
            "precision": 0.301,
            "recall": 0.391,
            "f1": 0.340,
            "traceability": 1.000,
            "classification_accuracy": None,
            "unsupported_rate": None,
            "validity": "VALID",
            "note": "Published paper Static-only reference on BRM-v1.1.1 (exact confusion counts must come from imported run).",
        },
        "llm_only": {
            "precision": None,
            "recall": None,
            "f1": None,
            "traceability": None,
            "validity": "INVALID",
            "note": "Paper reports early LLM-only run invalidated due to development fallback simulation on API timeouts.",
        },
        "hybrid": {
            "precision": None,
            "recall": None,
            "f1": None,
            "traceability": None,
            "validity": "INVALID",
            "note": "Paper reports early Hybrid run invalidated due to development fallback simulation on API timeouts.",
        },
    },
}
