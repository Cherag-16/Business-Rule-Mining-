import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Lock, Upload } from "lucide-react";
import { api } from "../api/client";
import { CodeViewer } from "../components/CodeViewer";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

export function BenchmarksPage() {
  const qc = useQueryClient();
  const { selectedBenchmarkVersion, setBenchmarkVersion } = useWorkbenchStore();
  const [tier, setTier] = useState("");
  const [domain, setDomain] = useState("");
  const [ruleType, setRuleType] = useState("");
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [highlightSpan, setHighlightSpan] = useState<[number, number] | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const versionsQ = useQuery({ queryKey: ["benchmarks"], queryFn: api.listBenchmarks });
  const casesQ = useQuery({
    queryKey: ["benchmark-cases", selectedBenchmarkVersion, tier, domain, ruleType],
    queryFn: () =>
      api.listBenchmarkCases(selectedBenchmarkVersion, {
        tier: tier || undefined,
        domain: domain || undefined,
        rule_type: ruleType || undefined,
      }),
    enabled: Boolean(selectedBenchmarkVersion),
  });
  const caseDetailQ = useQuery({
    queryKey: ["benchmark-case-detail", selectedBenchmarkVersion, selectedCaseId],
    queryFn: () => api.getBenchmarkCaseDetail(selectedBenchmarkVersion, selectedCaseId!),
    enabled: Boolean(selectedBenchmarkVersion && selectedCaseId),
  });

  const validateMut = useMutation({
    mutationFn: () => api.validateBenchmark(selectedBenchmarkVersion),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["benchmarks"] }),
  });

  const activeVersion = (versionsQ.data || []).find((v) => v.version === selectedBenchmarkVersion);

  const handleImportJsonFile = async (file: File | null) => {
    if (!file) return;
    setImportError(null);
    try {
      const txt = await file.text();
      const parsed = JSON.parse(txt);
      const imported = await api.importBenchmarkJson(parsed);
      setBenchmarkVersion(imported.version);
      qc.invalidateQueries({ queryKey: ["benchmarks"] });
    } catch (err: any) {
      setImportError(err?.message || "Failed to import benchmark JSON.");
    }
  };

  const handleExport = async () => {
    const data = await api.exportBenchmark(selectedBenchmarkVersion);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${selectedBenchmarkVersion}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Benchmark Explorer</h1>
          <p className="text-xs text-slate-400">
            Inspect frozen benchmark corpora, ground-truth rules, source spans, SHA-256 hashes, and 5-point validation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-graphite-700 bg-graphite-800 hover:bg-graphite-700 cursor-pointer text-xs text-slate-200">
            <Upload className="w-3.5 h-3.5 text-cyan-400" />
            Import Benchmark JSON
            <input
              type="file"
              accept=".json"
              className="hidden"
              onChange={(e) => handleImportJsonFile(e.target.files?.[0] || null)}
            />
          </label>
          <button
            type="button"
            onClick={handleExport}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-graphite-700 bg-graphite-800 hover:bg-graphite-700 text-xs text-slate-200"
          >
            <Download className="w-3.5 h-3.5" />
            Export JSON
          </button>
          <button
            type="button"
            onClick={() => validateMut.mutate()}
            disabled={validateMut.isPending}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs font-medium text-white"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            {validateMut.isPending ? "Validating..." : "Run 5-Point Validation"}
          </button>
        </div>
      </div>

      {importError ? (
        <div className="p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-200">
          {importError}
        </div>
      ) : null}

      {/* Version Selector + Hashes */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
        <div>
          <label className="block text-[11px] text-slate-400 mb-1">Benchmark Version</label>
          <select
            aria-label="Benchmark Version"
            value={selectedBenchmarkVersion}
            onChange={(e) => {
              setBenchmarkVersion(e.target.value);
              setSelectedCaseId(null);
            }}
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono text-cyan-300"
          >
            {(versionsQ.data || []).map((v) => (
              <option key={v.id} value={v.version}>
                {v.version} ({v.total_cases}c / {v.total_rules}r)
              </option>
            ))}
          </select>
        </div>

        <div>
          <div className="text-[11px] text-slate-400 mb-1">Dataset Classification</div>
          <div className="flex items-center gap-2">
            <StatusBadge status={activeVersion?.validation_status || "UNVALIDATED"} />
            {activeVersion?.is_frozen ? (
              <span className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-300">
                <Lock className="w-3 h-3 text-cyan-400" /> Frozen
              </span>
            ) : null}
          </div>
          <div className="mt-1 text-[11px] text-amber-300">
            {activeVersion?.is_official_benchmark
              ? "Official BRM-v1.1.1 Corpus"
              : `${activeVersion?.dataset_kind || "fixture"} (Non-Official)`}
          </div>
        </div>

        <div className="md:col-span-2 font-mono text-[11px] space-y-1 text-slate-300 overflow-hidden">
          <div className="truncate">
            <span className="text-slate-500">source_hash:</span> {activeVersion?.source_hash}
          </div>
          <div className="truncate">
            <span className="text-slate-500">ground_truth_hash:</span> {activeVersion?.ground_truth_hash}
          </div>
        </div>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
        <select
          aria-label="Tier Filter"
          value={tier}
          onChange={(e) => setTier(e.target.value)}
          className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
        >
          <option value="">All Tiers (5)</option>
          {["Simple", "Compound", "Nested", "Data-Dependent", "Cross-Function"].map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <select
          aria-label="Domain Filter"
          value={domain}
          onChange={(e) => setDomain(e.target.value)}
          className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
        >
          <option value="">All Domains (6)</option>
          {["Banking", "Payroll", "Insurance", "Billing", "Inventory", "Fintech"].map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
        <select
          aria-label="Rule Type Filter"
          value={ruleType}
          onChange={(e) => setRuleType(e.target.value)}
          className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700"
        >
          <option value="">All Rule Classes</option>
          {["Behavioral", "Constraint", "Structural"].map((rt) => (
            <option key={rt} value={rt}>
              {rt}
            </option>
          ))}
        </select>
      </div>

      {/* Case List & Case Detail */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 rounded-md border border-graphite-700 bg-graphite-900 p-3 space-y-2 max-h-[540px] overflow-y-auto">
          <div className="text-xs font-semibold text-slate-300">
            Cases ({casesQ.data?.length ?? 0})
          </div>
          {(casesQ.data || []).map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => {
                setSelectedCaseId(c.id);
                setHighlightSpan(null);
              }}
              className={`w-full text-left p-2.5 rounded border text-xs ${
                selectedCaseId === c.id
                  ? "bg-cyan-500/10 border-cyan-500/40"
                  : "bg-graphite-850 border-graphite-700 hover:border-graphite-600"
              }`}
            >
              <div className="flex items-center justify-between font-mono">
                <span className="text-cyan-300 font-semibold">{c.case_code}</span>
                <span className="text-[11px] text-slate-400">
                  {c.tier} · {c.domain}
                </span>
              </div>
              <div className="text-slate-200 mt-0.5">{c.title}</div>
              <div className="text-[11px] text-slate-400 mt-1">
                {c.file_name} · {c.ground_truth_rules.length} ground-truth rule(s)
              </div>
            </button>
          ))}
        </div>

        <div className="lg:col-span-7 space-y-4">
          {caseDetailQ.data ? (
            <>
              <CodeViewer
                code={caseDetailQ.data.source_code || ""}
                fileName={caseDetailQ.data.file_name}
                height="280px"
                highlightRange={highlightSpan}
              />
              <div className="p-3 rounded-md border border-graphite-700 bg-graphite-900 space-y-2">
                <div className="text-xs font-semibold text-slate-200">
                  Ground-Truth Business Rules (Click to highlight span)
                </div>
                {caseDetailQ.data.ground_truth_rules.map((r) => (
                  <div
                    key={r.id}
                    onClick={() => setHighlightSpan([r.start_line, r.end_line])}
                    className="p-2.5 rounded bg-graphite-850 border border-graphite-700 cursor-pointer hover:border-cyan-500/40 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between font-mono">
                      <span className="text-cyan-300">{r.rule_code}</span>
                      <span className="text-slate-400">
                        {r.rule_type} · L{r.start_line}–L{r.end_line}
                      </span>
                    </div>
                    <div className="text-slate-100">{r.rule_statement}</div>
                    <div className="font-mono text-[11px] text-emerald-300">
                      C: {r.normalized_condition} → A: {r.normalized_action}
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="h-80 flex items-center justify-center rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-400">
              Select a benchmark case on the left to preview C++17 source and annotated ground-truth rules.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
