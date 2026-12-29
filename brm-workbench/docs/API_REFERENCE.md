# BRM Workbench REST API Reference

Interactive OpenAPI documentation is automatically served at `GET /docs` and `GET /openapi.json` when the FastAPI server is running.

## Health & Environment
- `GET /api/health` — Returns database connectivity, dialect (`sqlite`/`postgresql`), detected Clang binary/version/target, configured LLM provider flags (booleans only, zero secrets), and analyzer/evaluator versions.

## Projects & Source Ingestion
- `GET /api/projects` — List projects with file counts.
- `POST /api/projects` — Create empty project.
- `GET /api/projects/{id}/files` — List C++17 files in a project.
- `POST /api/source/upload` — Upload JSON array of C++17 files (`{ project_name, files: [{ relative_path, content }] }`).
- `POST /api/source/upload-files` — Multipart upload for multiple `.cpp/.hpp` files or safe `.zip` archive (rejects zip-slip traversal, symlinks, and oversized payloads).
- `GET /api/source/{file_id}` — Retrieve source file metadata and content.

## Compiler-Backed Static Analysis
- `POST /api/analysis/parse` — Run Clang C++17 AST JSON + `debug.DumpCFG` + DDG + CDG + Call Graph on `{ project_id }` or `{ benchmark_case_id }`.
- `GET /api/analysis/runs/{id}` — Inspect analysis status, diagnostics, summary counts, and functions.
- `GET /api/analysis/ast?analysis_run_id=...&function_id=...` — Fetch navigable AST nodes with source locations.
- `GET /api/analysis/cfg?analysis_run_id=...&function_id=...` — Fetch CFG basic blocks and true/false/case edges.
- `GET /api/analysis/ddg?analysis_run_id=...&function_id=...` — Fetch reaching-definitions DDG nodes and edges.
- `GET /api/analysis/call-graph?analysis_run_id=...` — Fetch project Call Graph separating resolved vs external/unresolved calls.

## Candidates, Slicing & Evidence
- `GET /api/candidates?analysis_run_id=...` — Detect/list decision candidates $D_i = (C_i, A_i, L_i)$ and auto-build slices + evidence packages.
- `POST /api/slicing/compute` — Compute backward slice for a selected candidate, line number, or variable; returns effective path condition $C_{\text{path}}$, included/excluded lines, and line/token Context Reduction.
- `GET /api/evidence?analysis_run_id=...` & `GET /api/evidence/{id}` — Fetch `S1..Sn` evidence packages and span resolutions.

## Rule Extraction & Independent Deterministic Validation
- `POST /api/rules/extract` — Extract structured rules $R_i$ (`static_only`, `llm_only`, `hybrid`, or ablations `A1..A4`; `research` vs `development`) and run deterministic validation.
- `GET /api/rules` & `GET /api/rules/{id}` — List or inspect predictions alongside raw LLM JSON and validation verdicts.
- `POST /api/rules/{id}/validate` — Run/retrieve independent 10-check validation.
- `GET /api/rules/export?experiment_id=...&fmt=json|csv` — Export extracted rules.

## Benchmarks
- `GET /api/benchmarks` — List versions (auto-loads `DEV-FIXTURES-v0.1` if absent).
- `POST /api/benchmarks/import` & `POST /api/benchmarks/import-file` — Import and 5-point validate JSON benchmarks (returns `409 Conflict` if modifying a frozen version).
- `GET /api/benchmarks/{version}/cases?tier=...&domain=...&rule_type=...` — Filter cases and inspect ground-truth rules.
- `POST /api/benchmarks/validate` & `GET /api/benchmarks/{version}/export` — Re-validate or export benchmark JSON.

## Experiments, Metrics, IAA & Reports
- `GET /api/experiments`, `POST /api/experiments`, `POST /api/experiments/{id}/run?sync=false`, `GET /api/experiments/{id}/status`, `GET /api/experiments/{id}/events` (SSE), `GET /api/experiments/{id}/results`, `POST /api/experiments/{id}/supersede`.
- `GET /api/metrics/dashboard`, `GET /api/metrics`, `GET /api/metrics/cases/{experiment_id}`, `GET /api/metrics/errors`, `GET /api/metrics/statistics/paired`.
- `GET /api/metrics/annotations`, `POST /api/metrics/annotations`, `GET /api/metrics/iaa`.
- `GET /api/exports/manifest/{experiment_id}`, `GET /api/exports/cases/{experiment_id}.csv`, `GET /api/exports/latex`, `GET /api/reports/evidence.pdf`.
