# Benchmark Format & Experiment Protocol

## 1. Benchmark Schema (`benchmark/schemas/benchmark_schema.json`)
Official `BRM-v1.1.1` compliance requires:
- `50` C++17 source cases (`10` each across `Simple`, `Compound`, `Nested`, `Data-Dependent`, `Cross-Function`)
- `64` annotated ground-truth business rules (`40` Behavioral, `12` Constraint, `12` Structural)
- Coverage across `Banking`, `Payroll`, `Insurance`, `Billing`, `Inventory`, and `Fintech`
- Passing all 5 automated quality checks:
  1. Clang C++17 compilation (`0` errors)
  2. Ground-truth line span validity (`1 <= start_line <= end_line <= line_count`)
  3. Constant presence inside source span
  4. Duplicate rule/span detection
  5. Semantic comment-leak detection

Once frozen (`is_frozen = true`), any modification attempt returns HTTP `409 Conflict`.

## 2. Development Fixtures vs. Official Benchmark
- `benchmark/fixtures/dev_fixtures_v0_1.json` provides `DEV-FIXTURES-v0.1` (`8` cases, `11` rules, `is_official_benchmark = false`, `dataset_kind = "development_fixture"`).
- Development fixtures **must never** be presented as official `BRM-v1.1.1` empirical results.

## 3. Experiment Integrity Protocol
- **`research` mode:** Simulation fallback is forbidden. Preflight checks benchmark validation status, SHA-256 integrity, and live LLM connectivity. Any incomplete live call coverage, timeout, rate limit, auth failure, or malformed JSON marks the run `INVALID` without synthesizing predictions or inflating FN counts.
- **`development` mode:** Permits `dev_simulator` for pipeline and UI verification (`simulated_calls > 0`), and automatically terminates as `INVALID` so simulated artifacts never enter scientific aggregation.
- **Aggregation Gate:** `EvaluationService` queries strictly `state == 'VALID' AND simulated_calls == 0`.

## 4. Reproducibility Checklist
1. Freeze benchmark version and inspect `source_hash` and `ground_truth_hash`.
2. Record exact `model_id`, `prompt_version` + `sha256_hash`, `temperature=0.0`, `analyzer_version`, and `evaluator_version`.
3. Execute under `execution_mode = "research"`.
4. Export full manifest (`/api/exports/manifest/{experiment_id}`), case CSV (`/api/exports/cases/{experiment_id}.csv`), LaTeX table (`/api/exports/latex`), and PDF report (`/api/reports/evidence.pdf`).
