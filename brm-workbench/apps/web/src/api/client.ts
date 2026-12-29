export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  database_connected: boolean;
  database_dialect: string;
  clang_available: boolean;
  clang_binary_path: string | null;
  clang_version: string;
  clang_target_triple: string | null;
  configured_llm_providers: Record<string, boolean>;
  default_llm_provider: string;
  default_llm_model: string;
  analyzer_version: string;
  evaluator_version: string;
}

export interface ProjectOut {
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  source_hash: string;
  file_count: number;
  created_at: string;
  updated_at: string;
}

export interface SourceFileOut {
  id: string;
  project_id: string;
  relative_path: string;
  extension: string;
  line_count: number;
  byte_size: number;
  sha256_hash: string;
  created_at: string;
  content?: string;
}

export interface SourceFunctionOut {
  id: string;
  analysis_run_id: string;
  file_path: string;
  name: string;
  qualified_name: string;
  return_type: string;
  signature: string;
  parameters_json: Array<{ name: string; qual_type: string; line: number; col: number }>;
  start_line: number;
  start_col: number;
  end_line: number;
  end_col: number;
  is_method: boolean;
  class_name: string | null;
}

export interface AnalysisRunOut {
  id: string;
  project_id: string | null;
  benchmark_case_id: string | null;
  status: string;
  analyzer_version: string;
  clang_version: string;
  diagnostics_json: Array<{ severity: string; file_path: string; line: number; column: number; message: string }>;
  summary_json: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  functions: SourceFunctionOut[];
}

export interface ASTNodeOut {
  id: string;
  clang_node_id: string;
  parent_id: string | null;
  function_id: string | null;
  kind: string;
  name: string | null;
  qual_type: string | null;
  operator_code: string | null;
  value_literal: string | null;
  file_path: string;
  start_line: number;
  start_col: number;
  end_line: number;
  end_col: number;
  source_snippet: string;
}

export interface CFGNodeOut {
  id: string;
  function_id: string;
  block_label: string;
  node_type: string;
  statements_json: Array<{ index: number; raw: string; resolved: string; case_label?: string }>;
  terminator_text: string | null;
  start_line: number;
  end_line: number;
  is_reachable: boolean;
}

export interface CFGEdgeOut {
  id: string;
  function_id: string;
  source_node_id: string;
  target_node_id: string;
  edge_kind: string;
  condition_text: string | null;
}

export interface DependencyNodeOut {
  id: string;
  function_id: string;
  var_name: string;
  var_type: string;
  kind: string;
  line: number;
  col: number;
  expression_text: string;
}

export interface DependencyEdgeOut {
  id: string;
  function_id: string;
  from_node_id: string;
  to_node_id: string;
  dep_kind: string;
  variable_name: string;
  from_line: number;
  to_line: number;
}

export interface CallGraphNodeOut {
  id: string;
  function_id: string | null;
  symbol_name: string;
  qualified_name: string;
  file_path: string;
  start_line: number;
  is_external: boolean;
  resolution_status: string;
}

export interface CallGraphEdgeOut {
  id: string;
  caller_node_id: string;
  callee_node_id: string;
  call_line: number;
  call_col: number;
  call_expr_text: string;
}

export interface RuleCandidateOut {
  id: string;
  analysis_run_id: string;
  function_id: string;
  candidate_code: string;
  detection_kind: string;
  detection_reason: string;
  condition_text: string;
  action_text: string;
  source_file: string;
  start_line: number;
  start_col: number;
  end_line: number;
  end_col: number;
  structural_confidence: number;
  operators_json: string[];
  constants_json: string[];
  variables_json: string[];
}

export interface ProgramSliceOut {
  id: string;
  analysis_run_id: string;
  candidate_id: string | null;
  function_id: string;
  criterion_line: number;
  criterion_variable: string | null;
  direction: string;
  included_lines_json: Array<{ file: string; line: number; content: string; role: string }>;
  excluded_lines_json: Array<{ file: string; line: number; content: string }>;
  slice_code: string;
  effective_path_condition: string;
  dependency_edges_json: Array<{ type: string; file: string; from_line: number; to_line: number; label: string }>;
  original_line_count: number;
  sliced_line_count: number;
  original_token_count: number;
  sliced_token_count: number;
  line_context_reduction: number;
  token_context_reduction: number;
  approximation_note: string;
}

export interface EvidenceItemOut {
  id: string;
  evidence_id: string;
  source_file: string;
  start_line: number;
  end_line: number;
  start_col: number;
  end_col: number;
  content: string;
  role: string;
}

export interface EvidencePackageOut {
  id: string;
  analysis_run_id: string;
  candidate_id: string;
  slice_id: string;
  package_code: string;
  function_name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  condition_text: string;
  action_text: string;
  dependencies_json: string[];
  call_relationships_json: Array<Record<string, unknown>>;
  payload_json: Record<string, unknown>;
  source_hash: string;
  created_at: string;
  items: EvidenceItemOut[];
}

export interface ValidationResultOut {
  id: string;
  experiment_id: string;
  prediction_id: string | null;
  ground_truth_rule_id: string | null;
  cc_pass: boolean;
  ac_pass: boolean;
  kc_pass: boolean;
  tc_pass: boolean;
  sm_pass: boolean;
  ga_pass: boolean;
  evidence_pass: boolean;
  span_pass: boolean;
  us_pass: boolean;
  duplicate_pass: boolean;
  is_tp: boolean;
  is_traceable: boolean;
  is_unsupported: boolean;
  classification: string;
  error_category: string | null;
  failure_explanation: string;
  details_json: Record<string, unknown>;
}

export interface PredictionOut {
  id: string;
  experiment_id: string;
  benchmark_case_id: string | null;
  candidate_id: string | null;
  evidence_package_id: string | null;
  rule_code: string;
  natural_language_rule: string;
  rule_type: string;
  normalized_condition: string;
  normalized_action: string;
  constants_json: string[];
  source_file: string;
  start_line: number;
  end_line: number;
  evidence_ids_json: string[];
  unsupported_assumptions_json: string[];
  support_score: number;
  raw_output_json: Record<string, unknown>;
  normalized_repr_json: Record<string, unknown>;
  prediction_hash: string;
  created_at: string;
  validation?: ValidationResultOut | null;
}

export interface BenchmarkVersionOut {
  id: string;
  version: string;
  name: string;
  description: string;
  dataset_kind: string;
  is_official_benchmark: boolean;
  is_frozen: boolean;
  validation_status: string;
  total_cases: number;
  total_rules: number;
  source_hash: string;
  ground_truth_hash: string;
  validation_report_json: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  created_at: string;
  frozen_at: string | null;
}

export interface GroundTruthRuleOut {
  id: string;
  rule_code: string;
  rule_statement: string;
  rule_type: string;
  normalized_condition: string;
  normalized_action: string;
  condition_variants_json: string[];
  constants_json: string[];
  source_file: string;
  start_line: number;
  end_line: number;
  span_hash: string;
}

export interface BenchmarkCaseOut {
  id: string;
  case_code: string;
  title: string;
  tier: string;
  domain: string;
  file_name: string;
  line_count: number;
  source_hash: string;
  source_code?: string;
  ground_truth_rules: GroundTruthRuleOut[];
}

export interface ExperimentOut {
  id: string;
  name: string;
  benchmark_version_id: string | null;
  benchmark_version: string | null;
  mode: string;
  ablation_code: string | null;
  execution_mode: string;
  state: string;
  provider: string;
  model_id: string;
  prompt_version: string | null;
  temperature: number;
  analyzer_version: string;
  evaluator_version: string;
  source_hash: string;
  ground_truth_hash: string;
  expected_calls: number;
  successful_live_calls: number;
  failed_calls: number;
  simulated_calls: number;
  invalid_reason: string | null;
  superseded_by_id: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, init);
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      msg = errBody.detail || JSON.stringify(errBody);
    } catch {
      msg = await resp.text();
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  dashboard: (benchmarkVersion?: string) =>
    request<Record<string, any>>(
      `/api/metrics/dashboard${benchmarkVersion ? `?benchmark_version=${encodeURIComponent(benchmarkVersion)}` : ""}`
    ),

  // Projects & Source
  listProjects: () => request<ProjectOut[]>("/api/projects"),
  listProjectFiles: (projectId: string) => request<SourceFileOut[]>(`/api/projects/${projectId}/files`),
  getSourceFile: (fileId: string) => request<SourceFileOut>(`/api/source/${fileId}`),
  uploadSourceJson: (payload: {
    project_id?: string | null;
    project_name?: string;
    description?: string;
    files: Array<{ relative_path: string; content: string }>;
  }) =>
    request<{ project: ProjectOut; imported_files: SourceFileOut[]; skipped_files: string[] }>("/api/source/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  uploadMultipart: (formData: FormData) =>
    request<{ project: ProjectOut; imported_files: SourceFileOut[]; skipped_files: string[] }>(
      "/api/source/upload-files",
      { method: "POST", body: formData }
    ),

  // Static Analysis
  parseAnalysis: (payload: { project_id?: string; benchmark_case_id?: string }) =>
    request<AnalysisRunOut>("/api/analysis/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getLatestProjectAnalysis: (projectId: string) => request<AnalysisRunOut | null>(`/api/analysis/projects/${projectId}/latest`),
  getAnalysisRun: (runId: string) => request<AnalysisRunOut>(`/api/analysis/runs/${runId}`),
  getAstNodes: (runId: string, functionId?: string) =>
    request<ASTNodeOut[]>(
      `/api/analysis/ast?analysis_run_id=${encodeURIComponent(runId)}${
        functionId ? `&function_id=${encodeURIComponent(functionId)}` : ""
      }`
    ),
  getCfg: (runId: string, functionId: string) =>
    request<{ nodes: CFGNodeOut[]; edges: CFGEdgeOut[] }>(
      `/api/analysis/cfg?analysis_run_id=${encodeURIComponent(runId)}&function_id=${encodeURIComponent(functionId)}`
    ),
  getDdg: (runId: string, functionId?: string) =>
    request<{ nodes: DependencyNodeOut[]; edges: DependencyEdgeOut[] }>(
      `/api/analysis/ddg?analysis_run_id=${encodeURIComponent(runId)}${
        functionId ? `&function_id=${encodeURIComponent(functionId)}` : ""
      }`
    ),
  getCallGraph: (runId: string) =>
    request<{ nodes: CallGraphNodeOut[]; edges: CallGraphEdgeOut[] }>(
      `/api/analysis/call-graph?analysis_run_id=${encodeURIComponent(runId)}`
    ),

  // Candidates, Slicing, Evidence
  getCandidates: (runId: string) => request<RuleCandidateOut[]>(`/api/candidates?analysis_run_id=${encodeURIComponent(runId)}`),
  listSlices: (runId: string) => request<ProgramSliceOut[]>(`/api/slicing?analysis_run_id=${encodeURIComponent(runId)}`),
  computeSlice: (payload: {
    analysis_run_id: string;
    function_id?: string | null;
    candidate_id?: string | null;
    criterion_line?: number | null;
    criterion_variable?: string | null;
    direction?: string;
  }) =>
    request<ProgramSliceOut>("/api/slicing/compute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listEvidence: (runId: string) => request<EvidencePackageOut[]>(`/api/evidence?analysis_run_id=${encodeURIComponent(runId)}`),

  // Rules & Validator
  extractRules: (payload: {
    analysis_run_id: string;
    candidate_id?: string | null;
    mode: string;
    ablation_code?: string | null;
    execution_mode: string;
    provider?: string | null;
    model_id?: string | null;
  }) =>
    request<{
      experiment_id: string;
      state: string;
      execution_mode: string;
      mode: string;
      invalid_reason: string | null;
      rules: PredictionOut[];
      model_call_status: string | null;
    }>("/api/rules/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listRules: (experimentId?: string) =>
    request<PredictionOut[]>(`/api/rules${experimentId ? `?experiment_id=${encodeURIComponent(experimentId)}` : ""}`),

  // Benchmarks
  listBenchmarks: () => request<BenchmarkVersionOut[]>("/api/benchmarks?ensure_dev_fixtures=true"),
  listBenchmarkCases: (version: string, params?: { tier?: string; domain?: string; rule_type?: string }) => {
    const qs = new URLSearchParams();
    if (params?.tier) qs.set("tier", params.tier);
    if (params?.domain) qs.set("domain", params.domain);
    if (params?.rule_type) qs.set("rule_type", params.rule_type);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<BenchmarkCaseOut[]>(`/api/benchmarks/${encodeURIComponent(version)}/cases${suffix}`);
  },
  getBenchmarkCaseDetail: (version: string, caseId: string) =>
    request<BenchmarkCaseOut>(`/api/benchmarks/${encodeURIComponent(version)}/cases/${encodeURIComponent(caseId)}`),
  validateBenchmark: (version: string) =>
    request<Record<string, unknown>>("/api/benchmarks/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version, run_clang_compile_check: true }),
    }),
  importBenchmarkJson: (payload: unknown) =>
    request<BenchmarkVersionOut>("/api/benchmarks/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  exportBenchmark: (version: string) => request<Record<string, unknown>>(`/api/benchmarks/${encodeURIComponent(version)}/export`),

  // Experiments
  listExperiments: () => request<ExperimentOut[]>("/api/experiments"),
  createExperiment: (payload: {
    name: string;
    benchmark_version: string;
    mode: string;
    ablation_code?: string | null;
    execution_mode: string;
    provider?: string | null;
    model_id?: string | null;
  }) =>
    request<ExperimentOut>("/api/experiments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  runExperiment: (id: string, sync = false) =>
    request<ExperimentOut>(`/api/experiments/${encodeURIComponent(id)}/run?sync=${sync}`, { method: "POST" }),
  getExperimentStatus: (id: string) => request<Record<string, any>>(`/api/experiments/${encodeURIComponent(id)}/status`),
  getExperimentResults: (id: string) => request<Record<string, any>>(`/api/experiments/${encodeURIComponent(id)}/results`),
  supersedeExperiment: (id: string) =>
    request<ExperimentOut>(`/api/experiments/${encodeURIComponent(id)}/supersede`, { method: "POST" }),

  // Metrics, Errors, Stats, IAA
  getMetrics: (benchmarkVersion?: string) =>
    request<Record<string, any>>(
      `/api/metrics${benchmarkVersion ? `?benchmark_version=${encodeURIComponent(benchmarkVersion)}` : ""}`
    ),
  getCaseMetrics: (experimentId: string) => request<Array<Record<string, any>>>(`/api/metrics/cases/${encodeURIComponent(experimentId)}`),
  getErrors: (params?: { experiment_id?: string; method?: string; tier?: string; domain?: string; rule_type?: string }) => {
    const qs = new URLSearchParams();
    if (params?.experiment_id) qs.set("experiment_id", params.experiment_id);
    if (params?.method) qs.set("method", params.method);
    if (params?.tier) qs.set("tier", params.tier);
    if (params?.domain) qs.set("domain", params.domain);
    if (params?.rule_type) qs.set("rule_type", params.rule_type);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Record<string, any>>(`/api/metrics/errors${suffix}`);
  },
  comparePaired: (hybridId: string, baselineId: string) =>
    request<Record<string, any>>(
      `/api/metrics/statistics/paired?hybrid_experiment_id=${encodeURIComponent(hybridId)}&baseline_experiment_id=${encodeURIComponent(baselineId)}`
    ),
  listAnnotations: (experimentId?: string) =>
    request<Array<Record<string, any>>>(
      `/api/metrics/annotations${experimentId ? `?experiment_id=${encodeURIComponent(experimentId)}` : ""}`
    ),
  createAnnotation: (payload: Record<string, unknown>) =>
    request<Record<string, any>>("/api/metrics/annotations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getIaa: (experimentId?: string) =>
    request<Record<string, any>>(
      `/api/metrics/iaa${experimentId ? `?experiment_id=${encodeURIComponent(experimentId)}` : ""}`
    ),
  getManifest: (experimentId: string) =>
    request<Record<string, any>>(`/api/exports/manifest/${encodeURIComponent(experimentId)}`),
};
