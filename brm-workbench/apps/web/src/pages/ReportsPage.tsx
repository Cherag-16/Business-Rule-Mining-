import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText } from "lucide-react";
import { api } from "../api/client";
import { useWorkbenchStore } from "../store/workbenchStore";

export function ReportsPage() {
  const qc = useQueryClient();
  const { selectedBenchmarkVersion, selectedExperimentId } = useWorkbenchStore();

  const [annotatorId, setAnnotatorId] = useState("annotator_1");
  const [predictionId, setPredictionId] = useState("");
  const [semanticScore, setSemanticScore] = useState(3);
  const [supportScore, setSupportScore] = useState(3);
  const [typeAccScore, setTypeAccScore] = useState(3);
  const [locAccScore, setLocAccScore] = useState(3);
  const [readabilityScore, setReadabilityScore] = useState(3);
  const [assignedType, setAssignedType] = useState("Behavioral");
  const [notes, setNotes] = useState("");

  const expsQ = useQuery({ queryKey: ["experiments"], queryFn: api.listExperiments });
  const activeExpId = selectedExperimentId || expsQ.data?.[0]?.id || "";
  const rulesQ = useQuery({
    queryKey: ["rules-for-iaa", activeExpId],
    queryFn: () => api.listRules(activeExpId),
    enabled: Boolean(activeExpId),
  });
  const iaaQ = useQuery({
    queryKey: ["iaa", activeExpId],
    queryFn: () => api.getIaa(activeExpId || undefined),
  });
  const manifestQ = useQuery({
    queryKey: ["manifest", activeExpId],
    queryFn: () => api.getManifest(activeExpId),
    enabled: Boolean(activeExpId),
  });

  const addAnnMut = useMutation({
    mutationFn: () =>
      api.createAnnotation({
        experiment_id: activeExpId || null,
        prediction_id: predictionId || rulesQ.data?.[0]?.id || null,
        annotator_id: annotatorId,
        annotation_version: "iaa-v1",
        semantic_correctness: semanticScore,
        source_support: supportScore,
        rule_type_accuracy: typeAccScore,
        source_location_accuracy: locAccScore,
        readability: readabilityScore,
        assigned_rule_type: assignedType,
        notes,
      }),
    onSuccess: () => {
      setNotes("");
      qc.invalidateQueries({ queryKey: ["iaa"] });
    },
  });

  const iaa = iaaQ.data;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">
          Human Evaluation (IAA), Reproducibility Center &amp; Reports
        </h1>
        <p className="text-xs text-slate-400">
          1–3 scale multi-annotator scoring with Cohen&apos;s kappa (Eq. 18), cryptographic manifests, LaTeX, CSV, and PDF
          evidence reports.
        </p>
      </div>

      {/* Reproducibility & Reports Export Bar */}
      <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
        <h2 className="text-sm font-semibold text-slate-100">Reproducibility Exports &amp; Research Evidence Report</h2>
        <div className="flex flex-wrap items-center gap-2.5">
          <a
            href={`/api/reports/evidence.pdf?benchmark_version=${encodeURIComponent(selectedBenchmarkVersion)}`}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-medium"
          >
            <FileText className="w-3.5 h-3.5" /> Download PDF Evidence Report
          </a>
          <a
            href={`/api/exports/latex?benchmark_version=${encodeURIComponent(selectedBenchmarkVersion)}`}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-graphite-700 bg-graphite-800 text-slate-200 hover:bg-graphite-700"
          >
            <Download className="w-3.5 h-3.5" /> Export LaTeX Table (.tex)
          </a>
          {activeExpId ? (
            <>
              <a
                href={`/api/exports/cases/${encodeURIComponent(activeExpId)}.csv`}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-graphite-700 bg-graphite-800 text-slate-200 hover:bg-graphite-700"
              >
                <Download className="w-3.5 h-3.5" /> Export Case Results (.csv)
              </a>
              <a
                href={`/api/exports/manifest/${encodeURIComponent(activeExpId)}`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-graphite-700 bg-graphite-800 text-slate-200 hover:bg-graphite-700"
              >
                <Download className="w-3.5 h-3.5" /> View JSON Manifest
              </a>
            </>
          ) : null}
        </div>
      </div>

      {/* Human Evaluation & Cohen's Kappa (Module O) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6 p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-100">Human Annotation Form (1–3 Scale)</h2>
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Annotator Identity</label>
              <input
                type="text"
                value={annotatorId}
                onChange={(e) => setAnnotatorId(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Target Prediction</label>
              <select
                value={predictionId || rulesQ.data?.[0]?.id || ""}
                onChange={(e) => setPredictionId(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 font-mono"
              >
                {(rulesQ.data || []).map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.rule_code} ({r.source_file}:L{r.start_line})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {(
              [
                ["Semantic (1-3)", semanticScore, setSemanticScore],
                ["Source Support (1-3)", supportScore, setSupportScore],
                ["Rule Type Acc (1-3)", typeAccScore, setTypeAccScore],
                ["Location Acc (1-3)", locAccScore, setLocAccScore],
                ["Readability (1-3)", readabilityScore, setReadabilityScore],
              ] as Array<[string, number, (v: number) => void]>
            ).map(([label, val, setter]) => (
              <div key={label}>
                <label className="block text-[11px] text-slate-400 mb-1">{label}</label>
                <select
                  value={val}
                  onChange={(e) => setter(Number(e.target.value))}
                  className="w-full px-2 py-1 rounded bg-graphite-850 border border-graphite-700 font-mono"
                >
                  <option value={1}>1 (Poor)</option>
                  <option value={2}>2 (Partial)</option>
                  <option value={3}>3 (Exact)</option>
                </select>
              </div>
            ))}
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Rule Class</label>
              <select
                value={assignedType}
                onChange={(e) => setAssignedType(e.target.value)}
                className="w-full px-2 py-1 rounded bg-graphite-850 border border-graphite-700"
              >
                <option value="Behavioral">Behavioral</option>
                <option value="Constraint">Constraint</option>
                <option value="Structural">Structural</option>
              </select>
            </div>
          </div>

          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Reviewer notes..."
            className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700"
          />
          <button
            type="button"
            disabled={!rulesQ.data?.length || addAnnMut.isPending}
            onClick={() => addAnnMut.mutate()}
            className="px-3 py-1.5 rounded bg-blue-600 hover:bg-blue-500 disabled:opacity-40 text-white font-medium"
          >
            Submit Independent Annotation
          </button>
        </div>

        <div className="lg:col-span-6 p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-100">Inter-Annotator Agreement (Cohen&apos;s Kappa)</h2>
          {iaa?.available ? (
            <div className="space-y-2 font-mono">
              <div className="text-emerald-300">
                Computed between {iaa.annotators_compared.join(" & ")} ({iaa.overlapping_items} overlapping item(s))
              </div>
              <div className="grid grid-cols-2 gap-2">
                {Object.entries(iaa.kappa_by_dimension || {}).map(([dim, k]) => (
                  <div key={dim} className="p-2 rounded bg-graphite-850 border border-graphite-700">
                    <div className="text-slate-400 text-[10px]">{dim}</div>
                    <div className="text-cyan-300 text-sm">κ = {k === null ? "Unavailable" : String(k)}</div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="p-3 rounded bg-amber-500/10 border border-amber-500/30 text-amber-200">
              {iaa?.message ||
                "No inter-annotator agreement value claimed until >= 2 independent annotators score overlapping rules."}
            </div>
          )}

          {manifestQ.data ? (
            <div className="pt-2 border-t border-graphite-700">
              <div className="text-[11px] font-semibold text-slate-300 mb-1">Latest Provenance Manifest Preview</div>
              <pre className="p-2 rounded bg-graphite-950 border border-graphite-700 font-mono text-[10px] text-slate-300 max-h-44 overflow-auto">
                {JSON.stringify(
                  {
                    experiment: manifestQ.data.experiment,
                    benchmark: manifestQ.data.benchmark,
                    prompt: manifestQ.data.prompt,
                  },
                  null,
                  2
                )}
              </pre>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
