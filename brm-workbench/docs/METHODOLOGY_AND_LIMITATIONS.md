# Research Methodology Mapping & Known Limitations

## Paper-to-Implementation Mapping

| Paper Artifact / Equation | Implementation Module | Verification Coverage |
|---|---|---|
| Eq. (1) $R_i = (ID_i, T_i, C_i, A_i, E_i, L_i, S_i)$ | `services/api/app/db/models.py` (`Prediction`), `rule_service.py` | Stores raw LLM output alongside normalized structure & support score |
| Eq. (2) $A = [AST, CFG, DDG, CG, V, C]$ | `analysis/clang/adapter.py`, `analysis/graphs/` | Real Clang 17 AST JSON + `debug.DumpCFG` + reaching defs + post-dom CDG + CG |
| Eq. (3) $D_i = (C_i, A_i, L_i)$ | `analysis/slicing/candidate_detector.py` | Detects `if`, `if/else`, nested guards, `switch/case`, ternary, return predicates |
| Eq. (4) $\text{Slice}(P, K)$ | `analysis/slicing/slicer.py` | Backward transitive closure over `DDG + CDG + CG` (intra & interprocedural) |
| Eq. (5) $C_{\text{path}} = \bigwedge P_j$ | `analysis/slicing/path_condition.py` | Lexical enclosing guards + negated `else` + CFG early-return dominator guards |
| Evidence `S1..Sn` (Sec. V.D, VIII.J) | `analysis/slicing/evidence_builder.py` | Stable 1:1 line-span items + `source_hash` |
| Frozen Prompts & Temp = 0 (Sec. V.E, VIII.O) | `prompts/registry.py` | SHA-256 frozen prompts for `hybrid`, `llm_only`, `A1`, `A2`, `A3`, `A4` |
| Eq. (6) Strict $TP_i$ Matching | `services/api/app/services/validator.py` | Independent predicate AST normalizer + 10 checks (`cc, ac, kc, tc, sm, ga, us, ev, span, dup`) |
| Eq. (7)–(16) Metrics, Latency, Cost | `experiment_runner.py`, `evaluation_service.py` | Case-level aggregation; zero denominators yield `None` (`Unavailable`) |
| Eq. (17)–(18) Wilcoxon, McNemar, Cohen's $\kappa$ | `evaluation_service.py` | `scipy.stats.wilcoxon` & `binomtest`; $\kappa$ computed strictly from $\ge 2$ annotators |
| 9-Class Error Taxonomy (Sec. X) | `packages/shared/research_constants.py`, `validator.py` | Automatic failure classification across all 9 categories |

## Known Limitations (Faithful to Paper Section XV)
1. **Slicing Approximation:** Backward static slicing over AST/CFG/DDG/CG is a deterministic useful approximation; it does not resolve arbitrary C++ pointer aliasing, heap mutations, virtual dispatch polymorphism across external libraries, preprocessor macro metaprogramming, or multi-threaded concurrency.
2. **Compiler Header Scope:** On hosts using Android NDK Clang without MSVC/MinGW headers, Clang runs with `--target=x86_64-linux-android34` and NDK `libc++` C++17 headers. Projects requiring platform-specific Windows/Win32 SDK headers must configure `CLANG_BINARY_PATH` and `CLANG_TARGET_TRIPLE` in `.env`.
3. **Official `BRM-v1.1.1` Corpus Absence:** The original 50-case / 64-rule `BRM-v1.1.1` archive was not supplied in the workspace. The platform ships with a clearly labelled non-official 8-case / 11-rule `DEV-FIXTURES-v0.1` suite plus complete import/validation tooling for the full 50-case format.
4. **Live Model Credentials:** No LLM API keys are bundled or committed. `research` mode runs for `llm_only`, `hybrid`, and `A1..A4` require a valid `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY` in `.env`.
