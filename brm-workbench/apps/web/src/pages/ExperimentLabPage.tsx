import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, RotateCcw } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

export function ExperimentLabPage() {
  const qc = useQueryClient();
  const { selectedBenchmarkVersion, selectedExperimentId, setExperimentId } = useWorkbenchStore();

  const [name, setName] = useState("Static Baseline Run");
  const [mode, setMode] = useState("static_only");
  const [ablation, setAblation] = useState<string>("");
  const [executionMode, setExecutionMode] = useState("research");
  const [provider, setProvider] = useState("gemini");
  const [modelId, setModelId] = useState("gemini-2.5-flash");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const benchmarksQ = useQuery({ queryKey: ["benchmarks"], queryFn: api.listBenchmarks });
  const expsQ = useQuery({
    queryKey: ["experiments"],
    queryFn: api.listExperiments,
    refetchInterval: (q) => {
      const hasActive = (q.state.data || []).some((e) => e.state === "RUNNING" || e.state === "PREFLIGHT");
      return hasActive ? 1500 : false;
    },
  });
  const resultsQ = useQuery({
    queryKey: ["experiment-results", selectedExperimentId],
    queryFn: () => api.getExperimentResults(selectedExperimentId!),
    enabled: Boolean(selectedExperimentId),
  });

  const launchMut = useMutation({
    mutationFn: async () => {
      const created = await api.createExperiment({
        name,
        benchmark_version: selectedBenchmarkVersion,
        mode,
        ablation_code: ablation || null,
        execution_mode: executionMode,
        provider: mode === "static_only" ? null : provider,
        model_id: mode === "static_only" ? null : modelId,
      });
      setExperimentId(created.id);
      return api.runExperiment(created.id, false);
    },
    onSuccess: (exp) => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["experiments"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["metrics"] });
      if (exp?.id) {
        qc.invalidateQueries({ queryKey: ["experiment-results", exp.id] });
      }
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const supersedeMut = useMutation({
    mutationFn: (id: string) => api.supersedeExperiment(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["experiments"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      qc.invalidateQueries({ queryKey: ["experiment-results", selectedExperimentId] });
    },
  });

  const exps = expsQ.data || [];
  const activeExp = exps.find((e) => e.id === selectedExperimentId) || exps[0] || null;
  const activeBv = (benchmarksQ.data || []).find((b) => b.version === selectedBenchmarkVersion);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">Experiment Lab &amp; Execution Integrity</h1>
        <p className="text-xs text-slate-400">
          Run controlled Static-only, LLM-only, Hybrid, and Ablation (A1–A4) configurations under strict state-machine
          gating (CREATED → PREFLIGHT → RUNNING → EVALUATED → VALID | INVALID).
        </p>
      </div>

      {errorMsg ? (
        <div className="p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      {/* Configuration Panel */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 grid grid-cols-1 md:grid-cols-6 gap-3 text-xs">
        <div className="md:col-span-2">
          <label className="block text-[11px] text-slate-400 mb-1">Experiment Name</label>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700"
          />
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Method</label>
          <select
            aria-label="Experiment Method"
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700"
          >
            <option value="static_only">Static-only</option>
            <option value="llm_only">LLM-only</option>
            <option value="hybrid">Hybrid (S2R)</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Ablation</label>
          <select
            aria-label="Ablation"
            value={ablation}
            disabled={mode !== "hybrid"}
            onChange={(e) => setAblation(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 disabled:opacity-40"
          >
            <option value="">None (Full Hybrid)</option>
            <option value="A1">A1: No Slicing</option>
            <option value="A2">A2: No DDG / CG</option>
            <option value="A3">A3: No Evidence IDs</option>
            <option value="A4">A4: Calibration</option>
          </select>
        </div>

        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Execution Mode</label>
          <select
            aria-label="Execution Mode"
            value={executionMode}
            onChange={(e) => setExecutionMode(e.target.value)}
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700"
          >
            <option value="research">research (Live Only)</option>
            <option value="development">development (Test Only)</option>
          </select>
        </div>

        <div className="flex items-end">
          <button
            type="button"
            disabled={launchMut.isPending}
            onClick={() => launchMut.mutate()}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-medium disabled:opacity-60"
          >
            <Play className="w-3.5 h-3.5" />
            {launchMut.isPending ? "Starting..." : "Run Experiment"}
          </button>
        </div>

        {mode !== "static_only" ? (
          <div className="md:col-span-6 grid grid-cols-1 md:grid-cols-4 gap-3 pt-2 border-t border-graphite-700">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Provider</label>
              <select
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700"
              >
                <option value="gemini">gemini</option>
                <option value="openai">openai</option>
                <option value="anthropic">anthropic</option>
                {executionMode === "development" ? <option value="dev_simulator">dev_simulator</option> : null}
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Exact Model ID</label>
              <input
                type="text"
                value={modelId}
                onChange={(e) => setModelId(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono"
              />
            </div>
            <div className="md:col-span-2 flex items-end text-[11px] text-slate-400 font-mono">
              Corpus: {selectedBenchmarkVersion} ({activeBv?.total_cases ?? 0} cases / {activeBv?.total_rules ?? 0} GT rules) · Temp: 0.0
            </div>
          </div>
        ) : null}
      </div>

      {/* Experiment History + Call Telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 p-3 rounded-md border border-graphite-700 bg-graphite-900 space-y-2 max-h-[500px] overflow-y-auto">
          <div className="text-xs font-semibold text-slate-300">Experiment Runs ({exps.length})</div>
          {exps.map((e) => (
            <button
              key={e.id}
              type="button"
              onClick={() => setExperimentId(e.id)}
              className={`w-full text-left p-2.5 rounded border text-xs space-y-1 ${
                activeExp?.id === e.id
                  ? "bg-cyan-500/15 border-cyan-500/40"
                  : "bg-graphite-850 border-graphite-700 hover:border-graphite-600"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-100 truncate">{e.name}</span>
                <StatusBadge status={e.state} />
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                {e.mode}
                {e.ablation_code ? ` (${e.ablation_code})` : ""} · {e.execution_mode} · {e.model_id}
              </div>
              <div className="font-mono text-[10px] text-slate-500">
                Calls: {e.successful_live_calls}/{e.expected_calls} live · {e.failed_calls} failed ·{" "}
                {e.simulated_calls} sim
              </div>
              {e.invalid_reason ? (
                <div className="text-[11px] text-rose-300 truncate">{e.invalid_reason}</div>
              ) : null}
            </button>
          ))}
        </div>

        <div className="lg:col-span-7 space-y-4">
          {activeExp ? (
            <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-slate-100">{activeExp.name}</h2>
                  <div className="font-mono text-[11px] text-slate-400">
                    Prompt: {activeExp.prompt_version || "N/A (static)"} · Temp: {activeExp.temperature}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={activeExp.state} />
                  {activeExp.state === "VALID" ? (
                    <button
                      type="button"
                      onClick={() => supersedeMut.mutate(activeExp.id)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-600 text-[11px] text-slate-300 hover:text-white"
                    >
                      <RotateCcw className="w-3 h-3" /> Supersede
                    </button>
                  ) : null}
                </div>
              </div>

              {activeExp.invalid_reason ? (
                <div className="p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-rose-200">
                  <b>Invalidity Reason:</b> {activeExp.invalid_reason}
                </div>
              ) : null}

              <div>
                <div className="text-xs font-semibold text-slate-300 mb-1.5">
                  Model Call Provenance &amp; Telemetry ({resultsQ.data?.model_calls?.length ?? 0})
                </div>
                <div className="max-h-72 overflow-y-auto border border-graphite-700 rounded">
                  <table className="w-full text-left font-mono text-[11px]">
                    <thead className="bg-graphite-850 text-slate-400">
                      <tr>
                        <th className="px-2 py-1.5">#</th>
                        <th className="px-2 py-1.5">Status</th>
                        <th className="px-2 py-1.5">Tokens (I/O)</th>
                        <th className="px-2 py-1.5">Latency</th>
                        <th className="px-2 py-1.5">Sim?</th>
                        <th className="px-2 py-1.5">Req Hash</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-graphite-700">
                      {(resultsQ.data?.model_calls || []).map((mc: Record<string, any>) => (
                        <tr key={mc.id}>
                          <td className="px-2 py-1.5">{mc.call_index + 1}</td>
                          <td className="px-2 py-1.5 text-cyan-300">{mc.call_status}</td>
                          <td className="px-2 py-1.5">
                            {mc.input_tokens ?? "-"} / {mc.output_tokens ?? "-"}
                          </td>
                          <td className="px-2 py-1.5">{mc.latency_ms} ms</td>
                          <td className="px-2 py-1.5">{mc.is_simulated ? "YES" : "NO"}</td>
                          <td className="px-2 py-1.5 text-slate-400">{String(mc.request_hash).slice(0, 10)}</td>
                        </tr>
                      ))}
                      {!resultsQ.data?.model_calls?.length ? (
                        <tr>
                          <td colSpan={6} className="px-2 py-3 text-center text-slate-500">
                            No LLM model calls recorded for this run.
                          </td>
                        </tr>
                      ) : null}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            <div className="h-64 flex items-center justify-center rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-400">
              Select or run an experiment to inspect state transitions, call logs, and evaluation records.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
