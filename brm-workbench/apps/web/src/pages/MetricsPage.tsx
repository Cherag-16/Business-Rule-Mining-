import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? "Unavailable" : `${(v * 100).toFixed(1)}%`;
}

export function MetricsPage() {
  const { selectedBenchmarkVersion } = useWorkbenchStore();
  const [selectedExpId, setSelectedExpId] = useState<string>("");
  const [pairA, setPairA] = useState("");
  const [pairB, setPairB] = useState("");
  const [errMethod, setErrMethod] = useState("");
  const [errTier, setErrTier] = useState("");
  const [errDomain, setErrDomain] = useState("");
  const [errType, setErrType] = useState("");

  const aggQ = useQuery({
    queryKey: ["valid-metrics", selectedBenchmarkVersion],
    queryFn: () => api.getMetrics(selectedBenchmarkVersion),
  });

  const validRuns: Array<Record<string, any>> = aggQ.data?.valid_runs || [];
  const activeRunId = selectedExpId || validRuns[0]?.experiment_id || "";

  const caseMetricsQ = useQuery({
    queryKey: ["case-metrics", activeRunId],
    queryFn: () => api.getCaseMetrics(activeRunId),
    enabled: Boolean(activeRunId),
  });

  const errorsQ = useQuery({
    queryKey: ["error-analysis", activeRunId, errMethod, errTier, errDomain, errType],
    queryFn: () =>
      api.getErrors({
        experiment_id: activeRunId || undefined,
        method: errMethod || undefined,
        tier: errTier || undefined,
        domain: errDomain || undefined,
        rule_type: errType || undefined,
      }),
  });

  const pairedQ = useQuery({
    queryKey: ["paired-stats", pairA, pairB],
    queryFn: () => api.comparePaired(pairA, pairB),
    enabled: Boolean(pairA && pairB && pairA !== pairB),
  });

  const activeRun = validRuns.find((r) => r.experiment_id === activeRunId);
  const tierMetrics = (activeRun?.metrics || []).filter((m: Record<string, any>) => m.scope_type === "tier");
  const tierChart = tierMetrics.map((m: Record<string, any>) => ({
    name: m.scope_value,
    Precision: m.precision !== null ? Number((m.precision * 100).toFixed(1)) : 0,
    Recall: m.recall !== null ? Number((m.recall * 100).toFixed(1)) : 0,
    F1: m.f1 !== null ? Number((m.f1 * 100).toFixed(1)) : 0,
  }));

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">Metrics, Paired Statistics &amp; Error Analysis</h1>
        <p className="text-xs text-slate-400">
          Stratified metrics computed strictly from VALID runs ({aggQ.data?.excluded_runs_count ?? 0} INVALID/SUPERSEDED
          excluded).
        </p>
      </div>

      {/* Valid Run Selector */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 flex flex-wrap items-center gap-3 text-xs">
        <span className="text-slate-400">Inspect VALID Run:</span>
        <select
          aria-label="Select VALID Experiment"
          value={activeRunId}
          onChange={(e) => setSelectedExpId(e.target.value)}
          className="px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono text-cyan-300"
        >
          {validRuns.map((r) => (
            <option key={r.experiment_id} value={r.experiment_id}>
              {r.name} ({r.mode} · {r.model_id})
            </option>
          ))}
        </select>
        {!validRuns.length ? (
          <span className="text-amber-300">No VALID runs recorded for {selectedBenchmarkVersion} yet.</span>
        ) : null}
      </div>

      {activeRun ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
            <h2 className="text-sm font-semibold text-slate-100 mb-3">Tier-Level Performance</h2>
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={tierChart}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#243242" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} unit="%" />
                  <Tooltip contentStyle={{ backgroundColor: "#0e141b", borderColor: "#243242", fontSize: "12px" }} />
                  <Legend wrapperStyle={{ fontSize: "11px" }} />
                  <Bar dataKey="Precision" fill="#38bdf8" />
                  <Bar dataKey="Recall" fill="#3b82f6" />
                  <Bar dataKey="F1" fill="#10b981" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
            <h2 className="text-sm font-semibold text-slate-100">Stratified Scope Breakdown</h2>
            <div className="max-h-56 overflow-y-auto">
              <table className="w-full text-left font-mono text-[11px]">
                <thead className="bg-graphite-850 text-slate-400">
                  <tr>
                    <th className="px-2 py-1.5">Scope</th>
                    <th className="px-2 py-1.5">TP/FP/FN</th>
                    <th className="px-2 py-1.5">P</th>
                    <th className="px-2 py-1.5">R</th>
                    <th className="px-2 py-1.5">F1</th>
                    <th className="px-2 py-1.5">TS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-graphite-700">
                  {(activeRun.metrics || []).map((m: Record<string, any>, idx: number) => (
                    <tr key={idx}>
                      <td className="px-2 py-1.5 text-cyan-300">
                        {m.scope_type}: {m.scope_value}
                      </td>
                      <td className="px-2 py-1.5">
                        {m.tp}/{m.fp}/{m.fn}
                      </td>
                      <td className="px-2 py-1.5">{pct(m.precision)}</td>
                      <td className="px-2 py-1.5">{pct(m.recall)}</td>
                      <td className="px-2 py-1.5">{pct(m.f1)}</td>
                      <td className="px-2 py-1.5">{pct(m.traceability)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}

      {/* Paired Statistical Analysis (Eq. 17) */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
        <h2 className="text-sm font-semibold text-slate-100">
          Paired Statistical Comparison (Wilcoxon &amp; McNemar — Eq. 17)
        </h2>
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="Hybrid Run"
            value={pairA}
            onChange={(e) => setPairA(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono"
          >
            <option value="">Select Run A (Hybrid)</option>
            {validRuns.map((r) => (
              <option key={r.experiment_id} value={r.experiment_id}>
                {r.name} ({r.mode})
              </option>
            ))}
          </select>
          <span className="text-slate-400">vs</span>
          <select
            aria-label="Baseline Run"
            value={pairB}
            onChange={(e) => setPairB(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono"
          >
            <option value="">Select Run B (Baseline)</option>
            {validRuns.map((r) => (
              <option key={r.experiment_id} value={r.experiment_id}>
                {r.name} ({r.mode})
              </option>
            ))}
          </select>
        </div>

        {pairedQ.data ? (
          pairedQ.data.available ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono text-[11px]">
              <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                <div className="text-slate-400">Mean Paired F1 Delta</div>
                <div className="text-cyan-300 text-sm mt-1">
                  {pairedQ.data.mean_f1_delta >= 0 ? "+" : ""}
                  {(pairedQ.data.mean_f1_delta * 100).toFixed(2)} pts (n={pairedQ.data.n_paired_cases})
                </div>
              </div>
              <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                <div className="text-slate-400">Wilcoxon Signed-Rank</div>
                <div className="text-slate-200 mt-1">
                  stat={pairedQ.data.wilcoxon?.statistic ?? "N/A"}, p={pairedQ.data.wilcoxon?.p_value ?? "N/A"}
                </div>
              </div>
              <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                <div className="text-slate-400">McNemar Exact Test</div>
                <div className="text-slate-200 mt-1">
                  b={pairedQ.data.mcnemar?.hybrid_only_correct}, c={pairedQ.data.mcnemar?.baseline_only_correct}, p=
                  {pairedQ.data.mcnemar?.exact_p_value}
                </div>
              </div>
            </div>
          ) : (
            <div className="text-amber-300">{pairedQ.data.reason}</div>
          )
        ) : (
          <div className="text-slate-400">
            Select two distinct VALID runs on the same benchmark to execute paired significance testing.
          </div>
        )}
      </div>

      {/* Case-Level Details */}
      {caseMetricsQ.data?.length ? (
        <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-2 text-xs">
          <h2 className="text-sm font-semibold text-slate-100">Case-Level Results</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="bg-graphite-850 text-slate-400">
                <tr>
                  <th className="px-2 py-1.5">Case</th>
                  <th className="px-2 py-1.5">Tier</th>
                  <th className="px-2 py-1.5">Domain</th>
                  <th className="px-2 py-1.5">TP/FP/FN</th>
                  <th className="px-2 py-1.5">P</th>
                  <th className="px-2 py-1.5">R</th>
                  <th className="px-2 py-1.5">F1</th>
                  <th className="px-2 py-1.5">TS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-graphite-700">
                {caseMetricsQ.data.map((c) => (
                  <tr key={c.case_id}>
                    <td className="px-2 py-1.5 text-cyan-300">{c.case_code}</td>
                    <td className="px-2 py-1.5">{c.tier}</td>
                    <td className="px-2 py-1.5">{c.domain}</td>
                    <td className="px-2 py-1.5">
                      {c.tp}/{c.fp}/{c.fn}
                    </td>
                    <td className="px-2 py-1.5">{pct(c.precision)}</td>
                    <td className="px-2 py-1.5">{pct(c.recall)}</td>
                    <td className="px-2 py-1.5">{pct(c.f1)}</td>
                    <td className="px-2 py-1.5">{pct(c.traceability)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* 9-Class Error Analysis (Module N) */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-100">Research Error Taxonomy Analysis (Section X)</h2>
          <div className="flex flex-wrap gap-2">
            <select
              value={errMethod}
              onChange={(e) => setErrMethod(e.target.value)}
              className="px-2 py-1 rounded bg-graphite-850 border border-graphite-700"
            >
              <option value="">All Methods</option>
              <option value="static_only">static_only</option>
              <option value="llm_only">llm_only</option>
              <option value="hybrid">hybrid</option>
            </select>
            <select
              value={errTier}
              onChange={(e) => setErrTier(e.target.value)}
              className="px-2 py-1 rounded bg-graphite-850 border border-graphite-700"
            >
              <option value="">All Tiers</option>
              {["Simple", "Compound", "Nested", "Data-Dependent", "Cross-Function"].map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
            <select
              value={errDomain}
              onChange={(e) => setErrDomain(e.target.value)}
              className="px-2 py-1 rounded bg-graphite-850 border border-graphite-700"
            >
              <option value="">All Domains</option>
              {["Banking", "Payroll", "Insurance", "Billing", "Inventory", "Fintech"].map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              value={errType}
              onChange={(e) => setErrType(e.target.value)}
              className="px-2 py-1 rounded bg-graphite-850 border border-graphite-700"
            >
              <option value="">All Rule Types</option>
              {["Behavioral", "Constraint", "Structural"].map((rt) => (
                <option key={rt} value={rt}>
                  {rt}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {(errorsQ.data?.taxonomy || []).map((t: Record<string, any>) => (
            <div key={t.category} className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
              <div className="flex items-center justify-between font-mono">
                <span className="text-amber-300">{t.category}</span>
                <span className="text-slate-200 font-semibold">{t.count}</span>
              </div>
              <div className="text-[11px] text-slate-400 mt-1">{t.definition}</div>
            </div>
          ))}
        </div>

        <div className="space-y-2 max-h-72 overflow-y-auto">
          {(errorsQ.data?.items || []).map((item: Record<string, any>) => (
            <div key={item.validation_id} className="p-3 rounded bg-graphite-850 border border-graphite-700 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-mono text-cyan-300">
                  {item.case_code || "Project"} · {item.error_category} ({item.classification})
                </span>
                <StatusBadge status={item.experiment_state} />
              </div>
              <div className="text-slate-300">{item.failure_explanation}</div>
              {item.predicted_rule ? (
                <div className="font-mono text-[11px] text-rose-300">
                  Pred: {item.predicted_rule.condition} → {item.predicted_rule.action}
                </div>
              ) : null}
              {item.ground_truth ? (
                <div className="font-mono text-[11px] text-emerald-300">
                  GT: {item.ground_truth.condition} → {item.ground_truth.action}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
