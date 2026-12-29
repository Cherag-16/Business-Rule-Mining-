import "@xyflow/react/dist/style.css";
import { Background, Controls, MiniMap, ReactFlow, type Edge, type Node } from "@xyflow/react";

interface FlowGraphViewProps {
  nodes: Node[];
  edges: Edge[];
  height?: string;
  onSelectSpan?: (startLine: number, endLine: number) => void;
}

export function FlowGraphView({ nodes, edges, height = "420px", onSelectSpan }: FlowGraphViewProps) {
  if (!nodes.length) {
    return (
      <div
        style={{ height }}
        className="flex items-center justify-center border border-graphite-700 rounded-md bg-graphite-900 text-xs text-slate-400"
      >
        No graph nodes generated for this selection yet.
      </div>
    );
  }

  return (
    <div style={{ height }} className="border border-graphite-700 rounded-md bg-graphite-950 overflow-hidden">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        onNodeClick={(_evt, node) => {
          const data = node.data as { startLine?: number; endLine?: number } | undefined;
          if (data?.startLine && onSelectSpan) {
            onSelectSpan(data.startLine, data.endLine || data.startLine);
          }
        }}
      >
        <Background color="#243242" gap={18} />
        <Controls />
        <MiniMap
          nodeColor={() => "#38bdf8"}
          maskColor="rgba(9, 13, 18, 0.75)"
          style={{ backgroundColor: "#0e141b" }}
        />
      </ReactFlow>
    </div>
  );
}
