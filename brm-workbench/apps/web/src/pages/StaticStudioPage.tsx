import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Edge, Node } from "@xyflow/react";
import { api } from "../api/client";
import { CodeViewer } from "../components/CodeViewer";
import { FlowGraphView } from "../components/FlowGraphView";
import { useWorkbenchStore } from "../store/workbenchStore";

type TabKind = "cfg" | "ddg" | "call_graph" | "ast";

export function StaticStudioPage() {
  const {
    selectedAnalysisRunId,
    selectedFunctionId,
    selectedFileId,
    highlightLines,
    setFunctionId,
    setHighlightLines,
  } = useWorkbenchStore();
  const [tab, setTab] = useState<TabKind>("cfg");

  const runQ = useQuery({
    queryKey: ["analysis-run", selectedAnalysisRunId],
    queryFn: () => api.getAnalysisRun(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId),
  });
  const fileQ = useQuery({
    queryKey: ["source-file", selectedFileId],
    queryFn: () => api.getSourceFile(selectedFileId!),
    enabled: Boolean(selectedFileId),
  });
  const cfgQ = useQuery({
    queryKey: ["cfg", selectedAnalysisRunId, selectedFunctionId],
    queryFn: () => api.getCfg(selectedAnalysisRunId!, selectedFunctionId!),
    enabled: Boolean(selectedAnalysisRunId && selectedFunctionId && tab === "cfg"),
  });
  const ddgQ = useQuery({
    queryKey: ["ddg", selectedAnalysisRunId, selectedFunctionId],
    queryFn: () => api.getDdg(selectedAnalysisRunId!, selectedFunctionId || undefined),
    enabled: Boolean(selectedAnalysisRunId && tab === "ddg"),
  });
  const cgQ = useQuery({
    queryKey: ["call-graph", selectedAnalysisRunId],
    queryFn: () => api.getCallGraph(selectedAnalysisRunId!),
    enabled: Boolean(selectedAnalysisRunId && tab === "call_graph"),
  });
  const astQ = useQuery({
    queryKey: ["ast", selectedAnalysisRunId, selectedFunctionId],
    queryFn: () => api.getAstNodes(selectedAnalysisRunId!, selectedFunctionId || undefined),
    enabled: Boolean(selectedAnalysisRunId && tab === "ast"),
  });

  const { flowNodes, flowEdges } = useMemo(() => {
    if (tab === "cfg" && cfgQ.data) {
      const nodes: Node[] = cfgQ.data.nodes.map((n, idx) => ({
        id: n.id,
        position: { x: (idx % 2) * 290, y: Math.floor(idx / 2) * 125 },
        data: {
          label: `${n.block_label} (${n.node_type.toUpperCase()}) L${n.start_line}–${n.end_line}${
            n.terminator_text ? `\n${n.terminator_text}` : ""
          }`,
          startLine: n.start_line,
          endLine: n.end_line,
        },
        style: {
          background: n.node_type === "branch" || n.node_type === "switch" ? "#0f2738" : "#131b24",
          color: "#e2e8f0",
          border: n.node_type === "entry" || n.node_type === "exit" ? "1px solid #38bdf8" : "1px solid #243242",
          fontSize: "11px",
          fontFamily: "monospace",
          width: 250,
          whiteSpace: "pre-wrap",
        },
      }));
      const edges: Edge[] = cfgQ.data.edges.map((e) => ({
        id: e.id,
        source: e.source_node_id,
        target: e.target_node_id,
        label: e.edge_kind !== "unconditional" ? `${e.edge_kind}` : "",
        animated: e.edge_kind === "true",
        style: { stroke: e.edge_kind === "true" ? "#10b981" : e.edge_kind === "false" ? "#f43f5e" : "#64748b" },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    if (tab === "ddg" && ddgQ.data) {
      const nodes: Node[] = ddgQ.data.nodes.map((n, idx) => ({
        id: n.id,
        position: { x: (idx % 3) * 240, y: Math.floor(idx / 3) * 105 },
        data: {
          label: `[${n.kind}] ${n.var_name} (L${n.line})`,
          startLine: n.line,
          endLine: n.line,
        },
        style: {
          background: n.kind === "def" || n.kind === "param" ? "#0f2738" : "#18222d",
          color: "#e2e8f0",
          border: "1px solid #38bdf8",
          fontSize: "11px",
          fontFamily: "monospace",
          width: 210,
        },
      }));
      const edges: Edge[] = ddgQ.data.edges.map((e) => ({
        id: e.id,
        source: e.from_node_id,
        target: e.to_node_id,
        label: e.variable_name,
        style: { stroke: "#38bdf8" },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    if (tab === "call_graph" && cgQ.data) {
      const nodes: Node[] = cgQ.data.nodes.map((n, idx) => ({
        id: n.id,
        position: { x: (idx % 3) * 250, y: Math.floor(idx / 3) * 115 },
        data: {
          label: `${n.qualified_name}\n(${n.is_external ? `external: ${n.resolution_status}` : `L${n.start_line}`})`,
          startLine: n.start_line || 1,
          endLine: n.start_line || 1,
        },
        style: {
          background: n.is_external ? "#2b1620" : "#131b24",
          color: "#e2e8f0",
          border: n.is_external ? "1px dashed #fb7185" : "1px solid #38bdf8",
          fontSize: "11px",
          fontFamily: "monospace",
          width: 220,
          whiteSpace: "pre-wrap",
        },
      }));
      const edges: Edge[] = cgQ.data.edges.map((e) => ({
        id: e.id,
        source: e.caller_node_id,
        target: e.callee_node_id,
        label: `L${e.call_line}`,
        style: { stroke: "#3b82f6" },
      }));
      return { flowNodes: nodes, flowEdges: edges };
    }

    return { flowNodes: [], flowEdges: [] };
  }, [tab, cfgQ.data, ddgQ.data, cgQ.data]);

  if (!selectedAnalysisRunId) {
    return (
      <div className="p-6 rounded-md border border-graphite-700 bg-graphite-900 text-xs text-slate-300">
        No active static analysis run selected. Upload a C++17 file and click <b>Start Structural Analysis</b> in the
        Source Workspace first.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Static Analysis Studio</h1>
          <p className="text-xs text-slate-400">
            Compiler-backed Clang AST, CFG, reaching-definitions DDG, and Call Graph. Click any node to highlight source.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            aria-label="Select Function"
            value={selectedFunctionId || ""}
            onChange={(e) => setFunctionId(e.target.value)}
            className="px-2.5 py-1.5 rounded bg-graphite-900 border border-graphite-700 text-xs font-mono text-cyan-300"
          >
            {(runQ.data?.functions || []).map((fn) => (
              <option key={fn.id} value={fn.id}>
                {fn.qualified_name} (L{fn.start_line}–L{fn.end_line})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Graph Mode Tabs */}
      <div className="flex items-center gap-2 border-b border-graphite-700 pb-2 text-xs">
        {(
          [
            ["cfg", "Control Flow Graph (CFG)"],
            ["ddg", "Data Dependency Graph (DDG)"],
            ["call_graph", "Call Graph (CG)"],
            ["ast", "Abstract Syntax Tree (AST)"],
          ] as Array<[TabKind, string]>
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`px-3 py-1.5 rounded font-medium ${
              tab === key ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7">
          {tab === "ast" ? (
            <div className="h-[460px] overflow-y-auto rounded-md border border-graphite-700 bg-graphite-900 p-3 space-y-1 text-xs font-mono">
              {(astQ.data || []).map((n) => (
                <div
                  key={n.id}
                  onClick={() => setHighlightLines([n.start_line, n.end_line])}
                  className="px-2 py-1 rounded hover:bg-graphite-800 cursor-pointer flex items-center justify-between gap-2"
                >
                  <div className="truncate">
                    <span className="text-cyan-300">{n.kind}</span>
                    {n.name ? <span className="text-emerald-300 ml-1.5">{n.name}</span> : null}
                    {n.operator_code ? <span className="text-amber-300 ml-1.5">op:{n.operator_code}</span> : null}
                    {n.value_literal ? <span className="text-blue-300 ml-1.5">val:{n.value_literal}</span> : null}
                    <span className="text-slate-400 ml-2">{n.source_snippet}</span>
                  </div>
                  <span className="text-slate-500 shrink-0">
                    L{n.start_line}:{n.start_col}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <FlowGraphView
              nodes={flowNodes}
              edges={flowEdges}
              height="460px"
              onSelectSpan={(s, e) => setHighlightLines([s, e])}
            />
          )}
        </div>

        <div className="lg:col-span-5">
          <CodeViewer
            code={fileQ.data?.content || "// Select a source file in Workspace"}
            fileName={fileQ.data?.relative_path || "source.cpp"}
            height="460px"
            highlightRange={highlightLines}
          />
        </div>
      </div>
    </div>
  );
}
