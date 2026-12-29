import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

function renderApp(initialPath = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("BRM Workbench Frontend — Complete Module Coverage", () => {
  beforeEach(() => {
    const mockFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            app_name: "BRM Workbench",
            environment: "development",
            database_connected: true,
            database_dialect: "sqlite",
            clang_available: true,
            clang_binary_path: "clang++.exe",
            clang_version: "clang 17.0.2",
            clang_target_triple: "x86_64-linux-android34",
            configured_llm_providers: { gemini: false, openai: false, anthropic: false },
            default_llm_provider: "gemini",
            default_llm_model: "gemini-2.5-flash",
            analyzer_version: "brm-clang17-ast-cfg-v1.0.0",
            evaluator_version: "brm-strict-tp-v1.0.0",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/metrics/dashboard")) {
        return new Response(
          JSON.stringify({
            loaded_benchmark: {
              version: "DEV-FIXTURES-v0.1",
              name: "Dev Fixtures",
              dataset_kind: "development_fixture",
              is_official_benchmark: false,
              is_frozen: true,
              validation_status: "PASSED",
              total_cases: 8,
              total_rules: 11,
              source_hash: "abc123",
              ground_truth_hash: "def456",
            },
            official_benchmark_loaded: false,
            latest_experiment: {
              id: "exp-1",
              name: "DEV-FIXTURES Static Baseline",
              mode: "static_only",
              state: "VALID",
              execution_mode: "research",
              model_id: "static-deterministic",
              created_at: "2026-12-29T00:00:00Z",
              invalid_reason: null,
            },
            experiment_state_counts: { VALID: 1 },
            valid_method_comparisons: [
              {
                experiment_id: "exp-1",
                name: "DEV-FIXTURES Static Baseline",
                mode: "static_only",
                ablation_code: null,
                model_id: "static-deterministic",
                provider: "none",
                state: "VALID",
                tp: 4,
                fp: 4,
                fn: 7,
                precision: 0.5,
                recall: 0.3636,
                f1: 0.4211,
                traceability: 1.0,
                unsupported_rate: 0.0,
                line_context_reduction: 0.35,
                token_context_reduction: 0.4,
                token_efficiency: null,
                classification_accuracy: 0.625,
                avg_latency_ms: null,
                total_tokens: 0,
                total_cost_usd: null,
              },
            ],
            recent_activity: [],
            paper_reference: {
              results: {
                static_only: { precision: 0.301, recall: 0.391, f1: 0.34, traceability: 1.0 },
              },
            },
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/source/upload") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            project: {
              id: "proj-1",
              workspace_id: "ws-1",
              name: "Loan Demo",
              description: "",
              source_hash: "h1",
              file_count: 1,
              created_at: "2026-12-29T00:00:00Z",
              updated_at: "2026-12-29T00:00:00Z",
            },
            imported_files: [
              {
                id: "file-1",
                project_id: "proj-1",
                relative_path: "loan.cpp",
                extension: ".cpp",
                line_count: 6,
                byte_size: 140,
                sha256_hash: "h1",
                created_at: "2026-12-29T00:00:00Z",
              },
            ],
            skipped_files: [],
          }),
          { status: 201 }
        );
      }
      if (url.includes("/api/projects")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.includes("/api/source/file-1")) {
        return new Response(
          JSON.stringify({
            id: "file-1",
            project_id: "proj-1",
            relative_path: "loan.cpp",
            extension: ".cpp",
            line_count: 6,
            byte_size: 140,
            sha256_hash: "h1",
            created_at: "2026-12-29T00:00:00Z",
            content: "bool approveLoan(int creditScore, double annualIncome) { return creditScore >= 700; }",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/benchmarks?") || url.endsWith("/api/benchmarks")) {
        return new Response(
          JSON.stringify([
            {
              id: "bv-1",
              version: "DEV-FIXTURES-v0.1",
              name: "Dev Fixtures",
              description: "",
              dataset_kind: "development_fixture",
              is_official_benchmark: false,
              is_frozen: true,
              validation_status: "PASSED",
              total_cases: 8,
              total_rules: 11,
              source_hash: "abc",
              ground_truth_hash: "def",
              validation_report_json: {},
              metadata_json: {},
              created_at: "2026-12-29T00:00:00Z",
              frozen_at: "2026-12-29T00:00:00Z",
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/benchmarks/DEV-FIXTURES-v0.1/cases")) {
        return new Response(
          JSON.stringify([
            {
              id: "c1",
              case_code: "DEV-CASE-001",
              title: "Canonical Loan Approval Eligibility",
              tier: "Compound",
              domain: "Banking",
              file_name: "loan_approval.cpp",
              line_count: 6,
              source_hash: "h1",
              ground_truth_rules: [],
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/experiments") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: "exp-new",
            name: "Static Baseline Run",
            benchmark_version_id: "bv-1",
            benchmark_version: "DEV-FIXTURES-v0.1",
            mode: "static_only",
            ablation_code: null,
            execution_mode: "research",
            state: init?.method === "POST" && url.includes("/run") ? "VALID" : "CREATED",
            provider: "none",
            model_id: "static-deterministic",
            prompt_version: null,
            temperature: 0,
            analyzer_version: "v1",
            evaluator_version: "v1",
            source_hash: "a",
            ground_truth_hash: "b",
            expected_calls: 0,
            successful_live_calls: 0,
            failed_calls: 0,
            simulated_calls: 0,
            invalid_reason: null,
            superseded_by_id: null,
            started_at: null,
            completed_at: null,
            created_at: "2026-12-29T00:00:00Z",
          }),
          { status: 201 }
        );
      }
      if (url.includes("/api/experiments/exp-new/results")) {
        return new Response(
          JSON.stringify({
            experiment: { id: "exp-new", name: "Static Baseline Run", state: "VALID" },
            metrics: [],
            predictions: [],
            model_calls: [],
            validation_records: [],
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/experiments")) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.includes("/api/metrics/errors")) {
        return new Response(JSON.stringify({ taxonomy: [], items: [] }), { status: 200 });
      }
      if (url.includes("/api/metrics/iaa")) {
        return new Response(
          JSON.stringify({
            available: false,
            message: "Cohen's kappa requires at least 2 independent annotators scoring overlapping rules.",
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/metrics")) {
        return new Response(JSON.stringify({ valid_runs: [], excluded_runs_count: 0 }), { status: 200 });
      }
      if (url.includes("/api/rules")) {
        return new Response(
          JSON.stringify([
            {
              id: "r1",
              experiment_id: "exp-1",
              benchmark_case_id: null,
              candidate_id: "cand-1",
              evidence_package_id: "ev-1",
              rule_code: "BRM-C-001-R1",
              natural_language_rule: "Loan approved when creditScore >= 700 and annualIncome > 50000.",
              rule_type: "Behavioral",
              normalized_condition: "creditScore >= 700 && annualIncome > 50000",
              normalized_action: "return true",
              constants_json: ["700", "50000"],
              source_file: "loan.cpp",
              start_line: 2,
              end_line: 3,
              evidence_ids_json: ["S1", "S2"],
              unsupported_assumptions_json: [],
              support_score: 1.0,
              raw_output_json: { rule_id: "BRM-C-001-R1" },
              normalized_repr_json: { ID: "BRM-C-001-R1", T: "Behavioral" },
              prediction_hash: "h",
              created_at: "2026-12-29T00:00:00Z",
              validation: {
                id: "v1",
                experiment_id: "exp-1",
                prediction_id: "r1",
                ground_truth_rule_id: "gt1",
                cc_pass: true,
                ac_pass: true,
                kc_pass: true,
                tc_pass: true,
                sm_pass: true,
                ga_pass: true,
                evidence_pass: true,
                span_pass: true,
                us_pass: true,
                duplicate_pass: true,
                is_tp: true,
                is_traceable: true,
                is_unsupported: false,
                classification: "TP",
                error_category: null,
                failure_explanation: "All strict checks passed.",
                details_json: {},
              },
            },
          ]),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify([]), { status: 200 });
    });
    vi.stubGlobal("fetch", mockFetch);
  });

  it("renders dashboard metrics and author attribution without reference baseline box", async () => {
    renderApp("/");
    expect(await screen.findByText("Research Dashboard")).toBeInTheDocument();
    expect(await screen.findByText("DEV-FIXTURES-v0.1")).toBeInTheDocument();
    expect(await screen.findByText("Author: Cherag Saxena")).toBeInTheDocument();
    expect(screen.queryByText(/Reference Baseline/i)).not.toBeInTheDocument();
    expect(await screen.findByText("50.0% / 36.4% / 42.1%")).toBeInTheDocument();
  });

  it("supports source upload flow in Source Workspace", async () => {
    renderApp("/workspace");
    expect(await screen.findByText("Source Code Workspace")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Save C\+\+17 Source into Project/i }));
    expect(await screen.findByText(/Imported 1 C\+\+17 file/)).toBeInTheDocument();
  });

  it("supports benchmark explorer filtering", async () => {
    renderApp("/benchmarks");
    expect(await screen.findByText("DEV-CASE-001")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Tier Filter"), { target: { value: "Compound" } });
    await waitFor(() => expect(screen.getByText("DEV-CASE-001")).toBeInTheDocument());
  });

  it("renders Rule Inspector & 10-check Validator", async () => {
    renderApp("/rules");
    expect(await screen.findByText("BRM-C-001-R1")).toBeInTheDocument();
    expect(await screen.findByText("Independent Deterministic Validator")).toBeInTheDocument();
    expect(screen.getAllByText("TP").length).toBeGreaterThanOrEqual(2);
  });

  it("creates and runs an experiment in Experiment Lab and renders IAA & Report exports", async () => {
    renderApp("/experiments");
    expect(await screen.findByText(/Experiment Lab & Execution Integrity/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Run Experiment/i }));
    await waitFor(() => expect(globalThis.fetch).toHaveBeenCalledWith("/api/experiments", expect.anything()));

    fireEvent.click(screen.getByRole("link", { name: "Metrics & Errors" }));
    expect(await screen.findByText(/Research Error Taxonomy Analysis/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "Human IAA & Reports" }));
    expect(await screen.findByText(/Download PDF Evidence Report/)).toBeInTheDocument();
    expect(await screen.findByText(/Export LaTeX Table/)).toBeInTheDocument();
  });
});
