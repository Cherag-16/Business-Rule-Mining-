import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileCode2, FolderUp, Play, Plus } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { CodeViewer } from "../components/CodeViewer";
import { StatusBadge } from "../components/StatusBadge";
import { useWorkbenchStore } from "../store/workbenchStore";

const CANONICAL_LOAN_CPP = `bool approveLoan(int creditScore, double annualIncome) {
    if (creditScore >= 700 && annualIncome > 50000) {
        return true;
    }
    return false;
}
`;

export function WorkspacePage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const {
    selectedProjectId,
    selectedFileId,
    selectedAnalysisRunId,
    highlightLines,
    setProjectId,
    setFileId,
    setAnalysisRunId,
    setFunctionId,
    setHighlightLines,
  } = useWorkbenchStore();

  const [projectName, setProjectName] = useState("Custom C++17 Project");
  const [fileName, setFileName] = useState("loan_approval.cpp");
  const [pastedCode, setPastedCode] = useState(CANONICAL_LOAN_CPP);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const projectsQ = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });
  const filesQ = useQuery({
    queryKey: ["project-files", selectedProjectId],
    queryFn: () => api.listProjectFiles(selectedProjectId!),
    enabled: Boolean(selectedProjectId),
  });
  const fileDetailQ = useQuery({
    queryKey: ["source-file", selectedFileId],
    queryFn: () => api.getSourceFile(selectedFileId!),
    enabled: Boolean(selectedFileId),
  });
  const analysisQ = useQuery({
    queryKey: ["analysis-run", selectedAnalysisRunId],
    queryFn: () => api.getAnalysisRun(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId),
  });

  const uploadJsonMut = useMutation({
    mutationFn: api.uploadSourceJson,
    onSuccess: (res) => {
      setErrorMsg(null);
      setProjectId(res.project.id);
      if (res.imported_files[0]) setFileId(res.imported_files[0].id);
      setStatusMsg(`Imported ${res.imported_files.length} C++17 file(s) into "${res.project.name}".`);
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["project-files", res.project.id] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const uploadFilesMut = useMutation({
    mutationFn: api.uploadMultipart,
    onSuccess: (res) => {
      setErrorMsg(null);
      setProjectId(res.project.id);
      if (res.imported_files[0]) setFileId(res.imported_files[0].id);
      setStatusMsg(
        `Uploaded ${res.imported_files.length} C++17 file(s)${
          res.skipped_files.length ? ` (skipped ${res.skipped_files.length} non-C++ entries)` : ""
        }.`
      );
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["project-files", res.project.id] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const parseMut = useMutation({
    mutationFn: () => api.parseAnalysis({ project_id: selectedProjectId! }),
    onSuccess: (run) => {
      setErrorMsg(null);
      setAnalysisRunId(run.id);
      if (run.functions[0]) setFunctionId(run.functions[0].id);
      setStatusMsg(`Clang analysis ${run.status}: extracted ${run.functions.length} function(s).`);
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const handleFileInput = (files: FileList | null) => {
    if (!files || !files.length) return;
    const fd = new FormData();
    if (selectedProjectId) fd.append("project_id", selectedProjectId);
    else fd.append("project_name", projectName);
    Array.from(files).forEach((f) => fd.append("files", f));
    uploadFilesMut.mutate(fd);
  };

  const activeFile = fileDetailQ.data;
  const diags = (analysisQ.data?.diagnostics_json || []).filter(
    (d) => !activeFile || d.file_path === activeFile.relative_path
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Source Code Workspace</h1>
          <p className="text-xs text-slate-400">
            Ingest C++17 files or ZIP repositories safely (no auto-execution) and run Clang AST/CFG/DDG/CG analysis.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={!selectedProjectId || parseMut.isPending}
            onClick={() => parseMut.mutate()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 disabled:opacity-40 text-xs font-medium text-white"
          >
            <Play className="w-3.5 h-3.5" />
            {parseMut.isPending ? "Running Clang C++17..." : "Start Structural Analysis"}
          </button>
          {selectedAnalysisRunId ? (
            <button
              type="button"
              onClick={() => navigate("/static-studio")}
              className="px-3 py-1.5 rounded border border-cyan-500/40 text-cyan-300 hover:bg-cyan-500/10 text-xs font-medium"
            >
              Open Static Studio →
            </button>
          ) : null}
        </div>
      </div>

      {statusMsg ? (
        <div className="p-2.5 rounded border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-200">
          {statusMsg}
        </div>
      ) : null}
      {errorMsg ? (
        <div className="p-2.5 rounded border border-rose-500/40 bg-rose-500/10 text-xs text-rose-200">
          {errorMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left: Upload & Project File Tree */}
        <div className="lg:col-span-4 space-y-4">
          <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              1. Upload C++17 Source or ZIP Repository
            </h2>
            <input
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              placeholder="Project Name"
              className="w-full px-2.5 py-1.5 rounded bg-graphite-850 border border-graphite-700 text-xs text-slate-100"
            />
            <label className="flex items-center justify-center gap-2 px-3 py-2.5 rounded border border-dashed border-graphite-700 hover:border-cyan-500/50 cursor-pointer text-xs text-slate-300 bg-graphite-850">
              <FolderUp className="w-4 h-4 text-cyan-400" />
              <span>Select .cpp/.hpp files or .zip archive</span>
              <input
                type="file"
                multiple
                accept=".cpp,.cc,.cxx,.h,.hpp,.hh,.hxx,.zip"
                className="hidden"
                onChange={(e) => handleFileInput(e.target.files)}
              />
            </label>

            <div className="border-t border-graphite-700 pt-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-slate-400">Or create from C++17 editor buffer:</span>
                <button
                  type="button"
                  onClick={() => {
                    setProjectName("Loan Demo (Paper Canonical)");
                    setFileName("loan.cpp");
                    setPastedCode(CANONICAL_LOAN_CPP);
                  }}
                  className="text-[11px] text-cyan-400 hover:underline"
                >
                  Load Canonical approveLoan
                </button>
              </div>
              <input
                type="text"
                value={fileName}
                onChange={(e) => setFileName(e.target.value)}
                className="w-full px-2.5 py-1 rounded bg-graphite-850 border border-graphite-700 text-xs font-mono text-slate-200"
              />
              <textarea
                value={pastedCode}
                onChange={(e) => setPastedCode(e.target.value)}
                rows={6}
                className="w-full p-2 rounded bg-graphite-850 border border-graphite-700 text-xs font-mono text-slate-200"
              />
              <button
                type="button"
                disabled={uploadJsonMut.isPending}
                onClick={() =>
                  uploadJsonMut.mutate({
                    project_name: projectName,
                    files: [{ relative_path: fileName, content: pastedCode }],
                  })
                }
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-xs font-medium text-white"
              >
                <Plus className="w-3.5 h-3.5" />
                Save C++17 Source into Project
              </button>
            </div>
          </div>

          {/* Projects & File Tree */}
          <div className="p-4 rounded-md border border-graphite-700 bg-graphite-900 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              2. Projects &amp; Repository Files
            </h2>
            <div className="space-y-1 max-h-40 overflow-y-auto">
              {(projectsQ.data || []).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={async () => {
                    setProjectId(p.id);
                    const latest = await api.getLatestProjectAnalysis(p.id);
                    if (latest) {
                      setAnalysisRunId(latest.id);
                      if (latest.functions[0]) setFunctionId(latest.functions[0].id);
                    }
                  }}
                  className={`w-full text-left px-2.5 py-1.5 rounded text-xs flex items-center justify-between ${
                    selectedProjectId === p.id
                      ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                      : "hover:bg-graphite-800 text-slate-300"
                  }`}
                >
                  <span className="truncate">{p.name}</span>
                  <span className="font-mono text-[11px] text-slate-400">{p.file_count}f</span>
                </button>
              ))}
              {!projectsQ.data?.length ? <div className="text-xs text-slate-500">No projects uploaded yet.</div> : null}
            </div>

            {selectedProjectId ? (
              <div className="border-t border-graphite-700 pt-2 space-y-1">
                <div className="text-[11px] text-slate-400 font-mono">Files</div>
                {(filesQ.data || []).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => {
                      setFileId(f.id);
                      setHighlightLines(null);
                    }}
                    className={`w-full text-left px-2 py-1 rounded text-xs font-mono flex items-center gap-1.5 ${
                      selectedFileId === f.id ? "bg-graphite-800 text-cyan-300" : "text-slate-300 hover:bg-graphite-850"
                    }`}
                  >
                    <FileCode2 className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{f.relative_path}</span>
                    <span className="ml-auto text-[10px] text-slate-500">{f.line_count}L</span>
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        </div>

        {/* Right: Monaco Source Inspector + Functions + Compiler Diagnostics */}
        <div className="lg:col-span-8 space-y-4">
          {activeFile ? (
            <CodeViewer
              code={activeFile.content || ""}
              fileName={activeFile.relative_path}
              height="430px"
              highlightRange={highlightLines}
              diagnostics={diags}
            />
          ) : (
            <div className="h-96 flex items-center justify-center rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-400">
              Select or upload a C++17 file to inspect source lines, functions, and Clang compiler diagnostics.
            </div>
          )}

          {analysisQ.data ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="p-3 rounded-md border border-graphite-700 bg-graphite-900">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-semibold text-slate-200">Extracted Functions</span>
                  <StatusBadge status={analysisQ.data.status} />
                </div>
                <div className="space-y-1 max-h-44 overflow-y-auto">
                  {analysisQ.data.functions.map((fn) => (
                    <button
                      key={fn.id}
                      type="button"
                      onClick={() => {
                        setFunctionId(fn.id);
                        setHighlightLines([fn.start_line, fn.end_line]);
                      }}
                      className="w-full text-left px-2.5 py-1.5 rounded bg-graphite-850 hover:bg-graphite-800 text-xs font-mono flex items-center justify-between"
                    >
                      <span className="text-cyan-300 truncate">{fn.qualified_name}</span>
                      <span className="text-slate-400">
                        L{fn.start_line}–L{fn.end_line}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="p-3 rounded-md border border-graphite-700 bg-graphite-900">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-semibold text-slate-200">Clang Compiler Diagnostics</span>
                  <span className="text-[11px] font-mono text-slate-400">
                    {analysisQ.data.diagnostics_json.length} item(s)
                  </span>
                </div>
                <div className="space-y-1 max-h-44 overflow-y-auto text-xs font-mono">
                  {analysisQ.data.diagnostics_json.length ? (
                    analysisQ.data.diagnostics_json.map((d, idx) => (
                      <div
                        key={idx}
                        onClick={() => setHighlightLines([d.line, d.line])}
                        className="p-2 rounded bg-graphite-850 border border-graphite-700 cursor-pointer hover:border-cyan-500/40"
                      >
                        <span className={d.severity.includes("error") ? "text-rose-400" : "text-amber-300"}>
                          [{d.severity}] {d.file_path}:{d.line}:{d.column}
                        </span>
                        <div className="text-slate-300 mt-0.5">{d.message}</div>
                      </div>
                    ))
                  ) : (
                    <div className="text-emerald-400">0 compiler errors or warnings (C++17 clean).</div>
                  )}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
