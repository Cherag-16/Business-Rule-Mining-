import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Scissors } from "lucide-react";
import { api } from "../api/client";
import { CodeViewer } from "../components/CodeViewer";
import { useWorkbenchStore } from "../store/workbenchStore";

export function SlicingPage() {
  const qc = useQueryClient();
  const {
    selectedAnalysisRunId,
    selectedFunctionId,
    selectedCandidateId,
    selectedFileId,
    highlightLines,
    setCandidateId,
    setHighlightLines,
  } = useWorkbenchStore();

  const [criterionLine, setCriterionLine] = useState("");
  const [criterionVar, setCriterionVar] = useState("");

  const candsQ = useQuery({
    queryKey: ["candidates", selectedAnalysisRunId],
    queryFn: () => api.getCandidates(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId),
  });
  const slicesQ = useQuery({
    queryKey: ["slices", selectedAnalysisRunId],
    queryFn: () => api.listSlices(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId),
  });
  const evsQ = useQuery({
    queryKey: ["evidence", selectedAnalysisRunId],
    queryFn: () => api.listEvidence(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId),
  });
  const fileQ = useQuery({
    queryKey: ["source-file", selectedFileId],
    queryFn: () => api.getSourceFile(selectedFileId!),
    enabled: Boolean(selectedFileId),
  });

  const computeMut = useMutation({
    mutationFn: () =>
      api.computeSlice({
        analysis_run_id: selectedAnalysisRunId!,
        function_id: selectedFunctionId || undefined,
        candidate_id: selectedCandidateId || undefined,
        criterion_line: criterionLine ? Number(criterionLine) : undefined,
        criterion_variable: criterionVar.trim() || undefined,
        direction: "backward",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["slices", selectedAnalysisRunId] });
    },
  });

  if (!selectedAnalysisRunId) {
    return (
      <div className="p-6 rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-300">
        Select and parse a C++17 project in <b>Source Workspace</b> first to detect decision candidates, compute
        backward slices, and inspect S1..Sn evidence packages.
      </div>
    );
  }

  const cands = candsQ.data || [];
  const activeCand = cands.find((c) => c.id === selectedCandidateId) || cands[0] || null;
  const activeSlice =
    (slicesQ.data || []).find((s) => activeCand && s.candidate_id === activeCand.id) ||
    (slicesQ.data || [])[slicesQ.data ? slicesQ.data.length - 1 : 0] ||
    null;
  const activeEv = (evsQ.data || []).find((e) => activeCand && e.candidate_id === activeCand.id) || null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Decision Detection, Program Slicing &amp; Evidence</h1>
          <p className="text-xs text-slate-400">
            Candidates D_i = (C_i, A_i, L_i), backward slice approximation Slice(P, K), C_path, and S1..Sn spans.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="number"
            min={1}
            value={criterionLine}
            onChange={(e) => setCriterionLine(e.target.value)}
            placeholder="Line #"
            className="w-20 px-2 py-1.5 rounded bg-graphite-900 border border-graphite-700 font-mono"
          />
          <input
            type="text"
            value={criterionVar}
            onChange={(e) => setCriterionVar(e.target.value)}
            placeholder="Target var (optional)"
            className="w-36 px-2 py-1.5 rounded bg-graphite-900 border border-graphite-700 font-mono"
          />
          <button
            type="button"
            disabled={computeMut.isPending}
            onClick={() => computeMut.mutate()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-medium"
          >
            <Scissors className="w-3.5 h-3.5" />
            {computeMut.isPending ? "Slicing..." : "Compute Backward Slice"}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Candidate List */}
        <div className="lg:col-span-4 space-y-3">
          <div className="p-3 rounded-md border border-graphite-700 bg-graphite-900 space-y-2 max-h-72 overflow-y-auto">
            <div className="text-xs font-semibold text-slate-300">
              Decision Candidates ({cands.length})
            </div>
            {cands.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setCandidateId(c.id);
                  setHighlightLines([c.start_line, c.end_line]);
                }}
                className={`w-full text-left p-2.5 rounded border text-xs space-y-1 ${
                  activeCand?.id === c.id
                    ? "bg-cyan-500/15 border-cyan-500/40"
                    : "bg-graphite-850 border-graphite-700 hover:border-graphite-600"
                }`}
              >
                <div className="flex items-center justify-between font-mono">
                  <span className="text-cyan-300 font-semibold">{c.candidate_code}</span>
                  <span className="text-[11px] text-slate-400">
                    {c.detection_kind} · L{c.start_line}–L{c.end_line}
                  </span>
                </div>
                <div className="font-mono text-[11px] text-emerald-300 truncate">if ({c.condition_text})</div>
                <div className="font-mono text-[11px] text-slate-300 truncate">→ {c.action_text}</div>
                <div className="text-[10px] text-slate-400">
                  Diagnostic conf: {(c.structural_confidence * 100).toFixed(0)}% (not proof of correctness)
                </div>
              </button>
            ))}
          </div>

          {/* Evidence Package S1..Sn */}
          {activeEv ? (
            <div className="p-3 rounded-md border border-graphite-700 bg-graphite-900 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-200">
                  Evidence Package {activeEv.package_code}
                </span>
                <span className="font-mono text-[10px] text-slate-400">
                  sha256:{activeEv.source_hash.slice(0, 10)}
                </span>
              </div>
              <div className="space-y-1 max-h-56 overflow-y-auto">
                {activeEv.items.map((it) => (
                  <button
                    key={it.id}
                    type="button"
                    onClick={() => setHighlightLines([it.start_line, it.end_line])}
                    className="w-full text-left p-2 rounded bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-xs font-mono"
                  >
                    <div className="flex items-center justify-between">
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300">{it.evidence_id}</span>
                      <span className="text-[10px] text-slate-400">
                        {it.source_file}:{it.start_line} ({it.role})
                      </span>
                    </div>
                    <div className="mt-1 text-slate-200 truncate">{it.content}</div>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </div>

        {/* Center/Right: Slice Details + Source Span */}
        <div className="lg:col-span-8 space-y-4">
          {activeSlice ? (
            <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                  <div className="text-[10px] uppercase text-slate-400">Effective Path Condition (C_path)</div>
                  <div className="mt-1 font-mono text-cyan-300 break-words">
                    {activeSlice.effective_path_condition || "None"}
                  </div>
                </div>
                <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                  <div className="text-[10px] uppercase text-slate-400">Context Reduction (Lines)</div>
                  <div className="mt-1 font-mono text-emerald-300">
                    {(activeSlice.line_context_reduction * 100).toFixed(1)}% ({activeSlice.sliced_line_count}/
                    {activeSlice.original_line_count} L)
                  </div>
                </div>
                <div className="p-2.5 rounded bg-graphite-850 border border-graphite-700">
                  <div className="text-[10px] uppercase text-slate-400">Context Reduction (Tokens)</div>
                  <div className="mt-1 font-mono text-emerald-300">
                    {(activeSlice.token_context_reduction * 100).toFixed(1)}% ({activeSlice.sliced_token_count}/
                    {activeSlice.original_token_count} tok)
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <div className="text-[11px] font-semibold text-emerald-300 mb-1">
                    Included Slice Lines ({activeSlice.included_lines_json.length})
                  </div>
                  <pre className="p-2.5 rounded bg-graphite-950 border border-graphite-700 font-mono text-[11px] text-slate-200 max-h-40 overflow-auto">
                    {activeSlice.slice_code || "Empty slice"}
                  </pre>
                </div>
                <div>
                  <div className="text-[11px] font-semibold text-slate-400 mb-1">
                    Excluded Lines ({activeSlice.excluded_lines_json.length})
                  </div>
                  <pre className="p-2.5 rounded bg-graphite-950 border border-graphite-700 font-mono text-[11px] text-slate-500 max-h-40 overflow-auto">
                    {activeSlice.excluded_lines_json.length
                      ? activeSlice.excluded_lines_json.map((x) => `${x.file}:${x.line}: ${x.content}`).join("\n")
                      : "(No excluded lines in function scope)"}
                  </pre>
                </div>
              </div>

              <div className="p-2 rounded bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200">
                {activeSlice.approximation_note}
              </div>
            </div>
          ) : null}

          <CodeViewer
            code={fileQ.data?.content || "// Select a source file"}
            fileName={fileQ.data?.relative_path || "source.cpp"}
            height="280px"
            highlightRange={highlightLines}
          />
        </div>
      </div>
    </div>
  );
}
