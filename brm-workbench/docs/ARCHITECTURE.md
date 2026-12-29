# BRM Workbench Architecture

BRM Workbench implements the **Source-to-Rule (S2R)** hybrid static analysis and LLM business-rule mining framework by **Cherag Saxena**.

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite + TS Workbench\n(Monaco, React Flow, Recharts, Zustand)"] --> API["FastAPI REST + SSE API\n(services/api)"]
    API --> WS["Workspace & Archive Security\n(Safe ZIP, SHA-256, Path Guards)"]
    API --> CLANG["Clang 17 C++17 Engine\n(-ast-dump=json + debug.DumpCFG)"]
    CLANG --> GRAPHS["Graph Builders\n(DDG Reaching Defs, CDG Post-Dom, CG)"]
    GRAPHS --> SLICE["Decision Detector + Slicer\n(Di, C_path, Backward Slice, S1..Sn)"]
    SLICE --> LLM["Provider-Independent LLM Layer\n(Gemini / OpenAI / Anthropic; No Fallback)"]
    LLM --> VAL["Independent Deterministic Validator\n(AST Predicate Norm + 10 Checks)"]
    VAL --> EVAL["Metrics, Wilcoxon/McNemar, IAA & Exports\n(VALID Runs Only)"]
    API --> DB[("SQLite WAL / PostgreSQL\n27 Normalized Tables + Alembic")]
```

## Research Execution State Machine

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> PREFLIGHT
    CREATED --> INVALID: Preflight aborted
    PREFLIGHT --> RUNNING: Benchmark + Live API OK
    PREFLIGHT --> INVALID: Benchmark/Connectivity failed
    RUNNING --> EVALUATED: Execution complete
    RUNNING --> INVALID: Unrecoverable error
    EVALUATED --> VALID: Research mode AND 100% live calls AND 0 simulated
    EVALUATED --> INVALID: Failed calls OR simulated_calls > 0 OR dev mode
    VALID --> SUPERSEDED: Replaced by newer run
```

## Key Architectural Guarantees
1. **No Regex C++ Parsing:** All AST and CFG artifacts come directly from `clang++ -std=c++17 -fsyntax-only`.
2. **PostgreSQL Portability:** SQLAlchemy 2.0 ORM + Alembic migrations + repository modules (`services/api/app/db/repositories/`) isolate dialect specifics so switching `DATABASE_URL` from SQLite to PostgreSQL requires zero business logic changes.
3. **Strict Evidence Boundary:** Hybrid mode sends ONLY the statically derived `EvidencePackage` (`S1..Sn`, slice lines, dependencies, call relationships) rather than raw repositories; LLM-only sends raw source + frozen focus hint; Static-only executes 0 LLM calls.
4. **Independent Validator:** Predictions are never self-graded by the LLM. A recursive-descent C++ boolean/relational predicate parser verifies operators, constants, actions, types, spans, evidence IDs, and ground-truth associations deterministically.
