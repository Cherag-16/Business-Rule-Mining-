# BRM Workbench — Test & Benchmark Validation Report

## 1. Automated Test Execution Summary

| Suite | Command | Scope & Mocking | Result |
|---|---|---|---|
| **Backend (`pytest`)** | `.venv\Scripts\python.exe -m pytest tests/ -v` | 34 unit & integration tests. C++17 parsing, AST JSON, CFG, DDG, CDG, Call Graph, slicing, benchmark QC, DB persistence, and PDF export run against **real Clang 17.0.2** & **real SQLite**. LLM provider transport tests (`test_llm_contracts.py`, `test_experiment_integrity.py`, `test_metrics_and_statistics.py`, `test_canonical_demo_e2e.py`) use `httpx.MockTransport` because no live API key is configured in `.env`. | **34 passed, 0 failed** (`98.34s`) |
| **Frontend (`vitest`)** | `cd apps\web && pnpm test` | 5 component & navigation tests covering Dashboard, Workspace source upload, Benchmark Explorer filtering, Rule Inspector / 10-check Validator, Experiment Lab, Metrics/Errors, and IAA/Report exports (using `fetch` mocks). | **5 passed, 0 failed** (`16.67s`) |
| **Frontend Build** | `cd apps\web && pnpm build` | Strict TypeScript check (`tsc -b`) + Vite production bundle (`dist/`). | **Passed** (`17.41s`) |
| **Live Server & UI** | `bootstrap_and_verify.py` + `uvicorn` + headless Chrome `1440x900` | Verified live FastAPI `/api/health`, `/api/metrics/dashboard`, `/api/reports/evidence.pdf`, SPA routing, and rendered screenshots (`artifacts/ui_*.png`). | **Passed** (`ServerUp=True`, `DashboardLoaded=True`) |

---

## 2. Benchmark Validation Status

- **Official `BRM-v1.1.1` (50 cases / 64 rules):** **Not yet loaded** (original corpus files were not present in workspace/attachments). Can be imported immediately via `POST /api/benchmarks/import` or Benchmark Explorer once supplied.
- **Development Fixtures (`DEV-FIXTURES-v0.1`):** **PASSED** all 5 automated quality checks (`8` Clang-compiled C++17 cases, `11` ground-truth rules across all 5 tiers and 6 domains, `0` compile errors, `0` span failures, `0` missing constants, `0` duplicate rules, `0` comment leaks). Frozen (`is_frozen = true`) and explicitly flagged `is_official_benchmark = false`.
- **Static-only Baseline Execution on `DEV-FIXTURES-v0.1`:** Executed via `scripts/bootstrap_and_verify.py`, transitioned strictly to `VALID`:
  - `Precision = 21.4%`, `Recall = 27.3%`, `F1 = 24.0%`, `Traceability = 92.9%`, `Unsupported Rate = 7.1%`, `Line Context Reduction = 18.3%` (`3` TP, `11` FP, `8` FN across `8` fixture cases).
  - Note: These figures reflect the non-official `DEV-FIXTURES-v0.1` corpus and confirm the paper's structural-only failure modes on nested/data-dependent/constraint rules.

---

## 3. Environment-Dependent / Pending Items

1. **Live LLM Runs (`llm_only`, `hybrid`, `A1–A4`):** Require setting `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` in `d:\Research_Paper\brm-workbench\.env`. No live external LLM API requests were executed in this environment because credentials are unset.
2. **Official `BRM-v1.1.1` Empirical Comparison:** Pending import of the official 50-case / 64-rule archive.
3. **Human Inter-Annotator Agreement ($\kappa$):** Currently `Unavailable` in the live database because no human reviewers have submitted overlapping 1–3 scale annotations yet (verified via unit test with synthetic annotator rows).
4. **Native `libclang.dll`:** Not bundled in Android NDK `26.1.10909125`; replaced cleanly by driving `clang++.exe` directly (`--target=x86_64-linux-android34 -std=c++17 -fsyntax-only -Xclang -ast-dump=json` and `-Xclang -analyzer-checker=debug.DumpCFG`).
