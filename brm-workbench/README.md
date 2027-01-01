# BRM Workbench

**A Hybrid LLM and Static Analysis Research Workbench for Automated Business Rule Mining from Legacy C++17 Systems**

Research implementation of the Source-to-Rule (S2R) pipeline defined in:  
**Author: Cherag Saxena** — *“A Hybrid LLM and Static Analysis Framework for Automated Business Rule Mining from Legacy C++ Systems”* (SAGE University, Indore).

---

## Implemented Source-to-Rule (S2R) Pipeline

```text
C++17 Source Code
  → Clang 17 AST JSON + Compiler Diagnostics
  → Clang Static Analyzer Control Flow Graph (CFG)
  → Data Dependency Graph (DDG via iterative reaching definitions)
  → Control Dependence Graph (CDG via post-dominators) & Call Graph (CG)
  → Decision Point Detection: D_i = (C_i, A_i, L_i)
  → Effective Path Condition Composition: C_path = AND(P_j)
  → Backward Intra/Inter-Procedural Program Slicing: Slice(P, K)
  → Stable Evidence Package Construction: [S1..Sn] + SHA-256 source_hash
  → Constrained LLM Semantic Interpretation (Hybrid / LLM-only / A1–A4, temp=0)
  → Structured Rule Representation: R_i = (ID_i, T_i, C_i, A_i, E_i, L_i, S_i)
  → Independent Deterministic Rule Validator (Strict Eq. 6 TP + 10 Checks)
  → Evaluation Metrics, Wilcoxon/McNemar Statistics, Cohen's Kappa IAA & PDF/LaTeX Reports
```

---

## Environment & Prerequisites

- **Python:** 3.11+ (tested on Python `3.13.1`)
- **Node.js:** 20+ / 22+ (`v22.13.1` + `pnpm 10.29.3`)
- **C++17 Compiler:** Clang / LLVM (`clang++` with C++17 support).
  - Auto-detects `clang++` on `PATH`, `C:\Program Files\LLVM\bin\clang++.exe`, MSYS2, or Android NDK LLVM 17 (`--target=x86_64-linux-android34`). Override explicitly via `CLANG_BINARY_PATH` and `CLANG_TARGET_TRIPLE` in `.env`.
- **Database:** SQLite (WAL mode with `PRAGMA foreign_keys=ON`) by default; switchable to PostgreSQL via `DATABASE_URL` with zero business-logic changes.

---

## Installation & Setup

### 1. Environment Configuration
```powershell
cd d:\Research_Paper\brm-workbench
copy .env.example .env
```
Edit `.env` to add your server-side LLM API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`) for live `research` runs. **Never commit `.env` or expose API keys to the frontend.**

### 2. Backend Setup & Database Migration
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r services\api\requirements.txt

cd services\api
..\..\.venv\Scripts\alembic.exe upgrade head
cd ..\..
```

### 3. Frontend Setup
```powershell
cd apps\web
pnpm install
cd ..\..
```

### 4. Bootstrap Verification Fixtures & Evidence Report
```powershell
.\.venv\Scripts\python.exe scripts\bootstrap_and_verify.py
```

---

## Running Development Servers

### Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`)
```powershell
cd d:\Research_Paper\brm-workbench
.\.venv\Scripts\uvicorn.exe app.main:app --app-dir services/api --host 127.0.0.1 --port 8000 --reload
```
Interactive API docs: `http://127.0.0.1:8000/docs`.

### Terminal 2 — React + Vite Workbench (`http://127.0.0.1:5173`)
```powershell
cd d:\Research_Paper\brm-workbench\apps\web
pnpm dev
```

---

## Running Tests

### Backend Unit & Integration Suite
```powershell
cd d:\Research_Paper\brm-workbench
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

### Frontend Component & Navigation Tests + Production Build
```powershell
cd d:\Research_Paper\brm-workbench\apps\web
pnpm test
pnpm build
```

---

## Production Deployment

1. Build the static frontend bundle:
   ```powershell
   cd apps\web
   pnpm build
   ```
2. Run FastAPI with multiple workers or via Docker (`docker compose up --build`):
   ```powershell
   uvicorn app.main:app --app-dir services/api --host 0.0.0.0 --port 8000 --workers 2
   ```
3. Set `DATABASE_URL=postgresql+psycopg://user:pass@host:5432/brm_workbench` in `.env` and run `alembic upgrade head` for PostgreSQL production deployments.

### All-in-One Vercel Deployment (`Dockerfile.vercel` + Marketplace Postgres)
1. Provision a PostgreSQL integration (e.g., **Neon** via Vercel Marketplace: `vercel integration add neon`) so `DATABASE_URL` / `POSTGRES_URL` is injected automatically (Vercel Functions are stateless, so SQLite does not persist across cold starts).
2. Vercel detects root `Dockerfile.vercel` and `vercel.json` (`"framework": "container"`), builds the Vite frontend + Python/Clang C++17 FastAPI image, and serves everything from one deployment URL on port `80` (`$PORT`).
3. Set `GEMINI_API_KEY` (or `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`) in Vercel Project Environment Variables for live research runs, then deploy with `vercel --prod` or Git integration.

---

## Honest Status of Benchmark & Environment-Dependent Items

- **Official `BRM-v1.1.1` Corpus:** The 50-case / 64-rule official benchmark archive was not included in the workspace attachments. The system ships with the clearly labelled 8-case / 11-rule `DEV-FIXTURES-v0.1` suite (`is_official_benchmark=false`) and complete import/5-point validation tooling so `BRM-v1.1.1` can be imported directly via Benchmark Explorer (`POST /api/benchmarks/import`) without modifying code.
- **Live LLM Experiments:** Research-mode live `llm_only`, `hybrid`, and `A1–A4` runs require configuring a valid `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` in `.env`. Without credentials, `research` preflight rejects execution and marks incomplete runs `INVALID` (simulation fallback is strictly prohibited in research mode).
- **Documentation:** See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/METHODOLOGY_AND_LIMITATIONS.md](docs/METHODOLOGY_AND_LIMITATIONS.md), [docs/BENCHMARK_AND_EXPERIMENT_PROTOCOL.md](docs/BENCHMARK_AND_EXPERIMENT_PROTOCOL.md), and [docs/API_REFERENCE.md](docs/API_REFERENCE.md).
