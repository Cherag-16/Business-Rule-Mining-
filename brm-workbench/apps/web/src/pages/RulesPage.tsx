import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, Play, ShieldCheck } from "lucide-react";
import { api, type PredictionOut } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

export function RulesPage() {
  const { selectedAnalysisRunId, selectedCandidateId } = useWorkbenchStore();
  const [mode, setMode] = useState("hybrid");
  const [executionMode, setExecutionMode] = useState("research");
  const [provider, setProvider] = useState("gemini");
  const [modelId, setModelId] = useState("gemini-2.5-flash");
  const [experimentId, setExperimentId] = useState<string | null>(null);
  const [selectedRule, setSelectedRule] = useState<PredictionOut | null>(null);
  const [extractInfo, setExtractInfo] = useState<string | null>(null);
  const [extractErr, setExtractErr] = useState<string | null>(null);

  const rulesQ = useQuery({
    queryKey: ["rules", experimentId],
    queryFn: () => api.listRules(experimentId || undefined),
  });

  const extractMut = useMutation({
    mutationFn: () =>
      api.extractRules({
        analysis_run_id: selectedAnalysisRunId!,
        candidate_id: selectedCandidateId || undefined,
        mode,
        execution_mode: executionMode,
        provider: mode === "static_only" ? null : provider,
        model_id: mode === "static_only" ? null : modelId,
      }),
    onSuccess: (res) => {
      setExtractErr(null);
      setExperimentId(res.experiment_id);
      if (res.rules[0]) setSelectedRule(res.rules[0]);
      setExtractInfo(
        `Run state: ${res.state} | Mode: ${res.mode} (${res.execution_mode}) | Rules: ${res.rules.length}${
          res.invalid_reason ? ` | Note: ${res.invalid_reason}` : ""
        }`
      );
      rulesQ.refetch();
    },
    onError: (err: Error) => setExtractErr(err.message),
  });

  const rules = rulesQ.data || [];
  const activeRule = selectedRule || rules[0] || null;
  const val = activeRule?.validation;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Structured Rules &amp; Deterministic Validator</h1>
          <p className="text-xs text-slate-400">
            Extract R_i = (ID, T, C, A, E, L, S), inspect raw vs normalized output, and verify independently.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            aria-label="Extraction Mode"
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
          >
            <option value="hybrid">Hybrid (Evidence Slice)</option>
            <option value="llm_only">LLM-only (Raw Source)</option>
            <option value="static_only">Static-only (No LLM)</option>
          </select>
          <select
            aria-label="Execution Mode"
            value={executionMode}
            onChange={(e) => setExecutionMode(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
          >
            <option value="research">Research (Live LLM Only)</option>
            <option value="development">Development (Simulator Allowed)</option>
          </select>
          {mode !== "static_only" ? (
            <>
              <select
                aria-label="Provider"
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
              >
                <option value="gemini">Gemini</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                {executionMode === "development" ? <option value="dev_simulator">Dev Simulator</option> : null}
              </select>
              <input
                type="text"
                value={modelId}
                onChange={(e) => setModelId(e.target.value)}
                className="w-40 px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700 font-mono"
              />
            </>
          ) : null}
          <button
            type="button"
            disabled={!selectedAnalysisRunId || extractMut.isPending}
            onClick={() => extractMut.mutate()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 disabled:opacity-40 text-white font-medium"
          >
            <Play className="w-3.5 h-3.5" />
            {extractMut.isPending ? "Extracting..." : "Extract Rules"}
          </button>
          {experimentId ? (
            <a
              href={`/api/rules/export?experiment_id=${encodeURIComponent(experimentId)}&fmt=csv`}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-graphite-700 bg-graphite-800 text-slate-200"
            >
              <Download className="w-3.5 h-3.5" /> CSV
            </a>
          ) : null}
        </div>
      </div>

      {extractInfo ? (
        <div className="p-2.5 rounded border border-cyan-500/30 bg-cyan-500/10 text-xs text-cyan-200">
          {extractInfo}
        </div>
      ) : null}
      {extractErr ? (
        <div className="p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-200">
          {extractErr}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 p-3 rounded-md border border-graphite-700 bg-graphite-900 space-y-2 max-h-[540px] overflow-y-auto">
          <div className="text-xs font-semibold text-slate-300">Extracted Rules ({rules.length})</div>
          {rules.map((r) => (
            <button
              key={r.id}
              type="button"
              onClick={() => setSelectedRule(r)}
              className={`w-full text-left p-2.5 rounded border text-xs space-y-1 ${
                activeRule?.id === r.id
                  ? "bg-cyan-500/15 border-cyan-500/40"
                  : "bg-graphite-850 border-graphite-700 hover:border-graphite-600"
              }`}
            >
              <div className="flex items-center justify-between font-mono">
                <span className="text-cyan-300 font-semibold">{r.rule_code}</span>
                <div className="flex items-center gap-1.5">
                  <span className="text-slate-400">{r.rule_type}</span>
                  {r.validation ? <StatusBadge status={r.validation.classification} /> : null}
                </div>
              </div>
              <div className="text-slate-200">{r.natural_language_rule}</div>
              <div className="font-mono text-[11px] text-emerald-300 truncate">
                {r.normalized_condition} → {r.normalized_action}
              </div>
            </button>
          ))}
          {!rules.length ? (
            <div className="text-xs text-slate-500">No extracted rules yet. Run extraction or an Experiment.</div>
          ) : null}
        </div>

        <div className="lg:col-span-7 space-y-4">
          {activeRule ? (
            <>
              <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-100">
                    Structured Model R_i — {activeRule.rule_code}
                  </span>
                  <span className="font-mono text-[11px] text-slate-400">
                    {activeRule.source_file} L{activeRule.start_line}–L{activeRule.end_line}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 font-mono text-[11px]">
                  <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                    <div className="text-slate-400 mb-1">Normalized Representation</div>
                    <pre className="text-cyan-200 overflow-x-auto">
                      {JSON.stringify(activeRule.normalized_repr_json, null, 2)}
                    </pre>
                  </div>
                  <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                    <div className="text-slate-400 mb-1">Original Raw Model Output</div>
                    <pre className="text-slate-300 overflow-x-auto">
                      {JSON.stringify(activeRule.raw_output_json, null, 2)}
                    </pre>
                  </div>
                </div>
              </div>

              {val ? (
                <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-cyan-400" />
                      <span className="font-semibold text-slate-100">Independent Deterministic Validator</span>
                    </div>
                    <StatusBadge status={val.classification} />
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 font-mono text-[11px]">
                    {(
                      [
                        ["Condition (cc)", val.cc_pass],
                        ["Action (ac)", val.ac_pass],
                        ["Constants (kc)", val.kc_pass],
                        ["Rule Type (tc)", val.tc_pass],
                        ["Semantic (sm)", val.sm_pass],
                        ["GT Assoc (ga)", val.ga_pass],
                        ["Evidence IDs", val.evidence_pass],
                        ["Source Span", val.span_pass],
                        ["No Unsup (us)", val.us_pass],
                        ["Non-Dup", val.duplicate_pass],
                      ] as Array<[string, boolean]>
                    ).map(([label, ok]) => (
                      <div
                        key={label}
                        className={`px-2 py-1.5 rounded border ${
                          ok
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                            : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                        }`}
                      >
                        <div>{label}</div>
                        <div className="font-semibold">{ok ? "PASS" : "FAIL"}</div>
                      </div>
                    ))}
                  </div>
                  <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700 text-slate-300">
                    <div>
                      <b>Explanation:</b> {val.failure_explanation}
                    </div>
                    {val.error_category ? (
                      <div className="mt-1 font-mono text-amber-300">Error Taxonomy: {val.error_category}</div>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <div className="h-72 flex items-center justify-center rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-400">
              Select a rule to inspect normalized representation and independent deterministic validation checks.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
