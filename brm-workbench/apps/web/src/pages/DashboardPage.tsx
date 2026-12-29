import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined) return "Unavailable";
  return `${(v * 100).toFixed(1)}%`;
}

function fmtNum(v: number | null | undefined, suffix = ""): string {
  if (v === null || v === undefined) return "Unavailable";
  return `${v}${suffix}`;
}

export function DashboardPage() {
  const { selectedBenchmarkVersion } = useWorkbenchStore();
  const dashQ = useQuery({
    queryKey: ["dashboard", selectedBenchmarkVersion],
    queryFn: () => api.dashboard(selectedBenchmarkVersion),
  });

  if (dashQ.isLoading) {
    return <div className="text-xs text-slate-400">Loading research dashboard from database...</div>;
  }
  if (dashQ.isError || !dashQ.data) {
    return (
      <div className="p-4 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-200">
        Failed to load dashboard: {String(dashQ.error)}
      </div>
    );
  }

  const d = dashQ.data;
  const bv = d.loaded_benchmark;
  const latest = d.latest_experiment;
  const validComps: Array<Record<string, any>> = d.valid_method_comparisons || [];
  const primaryValid = validComps[0];

  const chartData = validComps.map((c) => ({
    name: `${c.mode}${c.ablation_code ? ` (${c.ablation_code})` : ""}`,
    Precision: c.precision !== null ? Number((c.precision * 100).toFixed(1)) : 0,
    Recall: c.recall !== null ? Number((c.recall * 100).toFixed(1)) : 0,
    F1: c.f1 !== null ? Number((c.f1 * 100).toFixed(1)) : 0,
    Traceability: c.traceability !== null ? Number((c.traceability * 100).toFixed(1)) : 0,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Research Dashboard</h1>
          <p className="text-xs text-slate-400">
            Database-derived metrics across VALID benchmark runs (INVALID and SUPERSEDED runs excluded).
          </p>
        </div>
        <div className="px-3 py-1.5 rounded border border-cyan-500/30 bg-cyan-500/10 text-xs font-mono text-cyan-300">
          Author: Cherag Saxena
        </div>
      </div>

      {/* Top Benchmark & Latest Run Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Loaded Benchmark</div>
          <div className="mt-1 text-base font-mono font-semibold text-cyan-300">
            {bv ? bv.version : "None loaded"}
          </div>
          <div className="mt-2 flex items-center gap-2 text-xs text-slate-300">
            <span>{bv ? `${bv.total_cases} cases / ${bv.total_rules} GT rules` : "Unavailable"}</span>
            {bv ? <StatusBadge status={bv.validation_status} /> : null}
          </div>
          {bv && !bv.is_official_benchmark ? (
            <div className="mt-1.5 text-[11px] text-amber-300">
              Non-official fixture corpus (official BRM-v1.1.1 not yet imported)
            </div>
          ) : null}
        </div>

        <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Latest Experiment</div>
          <div className="mt-1 text-sm font-medium text-slate-100 truncate">
            {latest ? latest.name : "No experiments yet"}
          </div>
          <div className="mt-2 flex items-center gap-2">
            {latest ? <StatusBadge status={latest.state} /> : <span className="text-xs text-slate-500">Unavailable</span>}
            {latest ? <span className="text-xs font-mono text-slate-400">{latest.mode}</span> : null}
          </div>
        </div>

        <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">Latest VALID Precision / Recall / F1</div>
          <div className="mt-1 text-base font-mono font-semibold text-slate-100">
            {primaryValid
              ? `${fmtPct(primaryValid.precision)} / ${fmtPct(primaryValid.recall)} / ${fmtPct(primaryValid.f1)}`
              : "Unavailable"}
          </div>
          <div className="mt-2 text-xs text-slate-400">
            {primaryValid ? `Model: ${primaryValid.model_id}` : "Run a research experiment to populate"}
          </div>
        </div>

        <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">
            Traceability / URR / Context Reduction
          </div>
          <div className="mt-1 text-base font-mono font-semibold text-slate-100">
            {primaryValid
              ? `${fmtPct(primaryValid.traceability)} / ${fmtPct(primaryValid.unsupported_rate)} / ${fmtPct(
                  primaryValid.token_context_reduction
                )}`
              : "Unavailable"}
          </div>
          <div className="mt-2 text-xs text-slate-400">
            {primaryValid
              ? `Token Eff: ${fmtNum(primaryValid.token_efficiency)} | Avg Lat: ${fmtNum(
                  primaryValid.avg_latency_ms,
                  " ms"
                )}`
              : "Requires VALID run"}
          </div>
        </div>
      </div>

      {/* Method Comparison Chart */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-semibold text-slate-100">VALID Method Comparison (Database)</h2>
          <span className="text-[11px] font-mono text-slate-400">{validComps.length} VALID run(s)</span>
        </div>
        {chartData.length ? (
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#243242" />
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} unit="%" />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0e141b", borderColor: "#243242", fontSize: "12px" }}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="Precision" fill="#38bdf8" isAnimationActive={false} />
                <Bar dataKey="Recall" fill="#3b82f6" isAnimationActive={false} />
                <Bar dataKey="F1" fill="#10b981" isAnimationActive={false} />
                <Bar dataKey="Traceability" fill="#6366f1" isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="h-64 flex items-center justify-center text-xs text-slate-400 border border-dashed border-graphite-700 rounded">
            No VALID runs yet for {selectedBenchmarkVersion}. Run Static-only or Live Hybrid in Experiment Lab.
          </div>
        )}
      </div>

      {/* Recent Experiment Activity */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900">
        <h2 className="text-sm font-semibold text-slate-100 mb-3">Recent Experiment Activity &amp; Audit History</h2>
        {d.recent_activity?.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-graphite-850 text-slate-400 font-mono">
                <tr>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Mode</th>
                  <th className="px-3 py-2">Execution</th>
                  <th className="px-3 py-2">Model</th>
                  <th className="px-3 py-2">Live / Exp Calls</th>
                  <th className="px-3 py-2">Failed / Sim</th>
                  <th className="px-3 py-2">Validity</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-graphite-700">
                {d.recent_activity.map((e: Record<string, any>) => (
                  <tr key={e.id} className="hover:bg-graphite-850/60">
                    <td className="px-3 py-2 text-slate-200 font-medium">{e.name}</td>
                    <td className="px-3 py-2 font-mono text-cyan-300">
                      {e.mode}
                      {e.ablation_code ? ` (${e.ablation_code})` : ""}
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-300">{e.execution_mode}</td>
                    <td className="px-3 py-2 font-mono text-slate-300">{e.model_id}</td>
                    <td className="px-3 py-2 font-mono">
                      {e.successful_live_calls} / {e.expected_calls}
                    </td>
                    <td className="px-3 py-2 font-mono">
                      {e.failed_calls} / {e.simulated_calls}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge status={e.state} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-xs text-slate-400">No experiment runs recorded yet.</div>
        )}
      </div>
    </div>
  );
}
