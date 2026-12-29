import { useEffect, useRef } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import { useWorkbenchStore } from "../store/workbenchStore";

type StandaloneEditor = Parameters<OnMount>[0];
type MonacoApi = Parameters<OnMount>[1];

interface DiagnosticMarker {
  severity: string;
  line: number;
  column: number;
  message: string;
}

interface CodeViewerProps {
  code: string;
  fileName?: string;
  height?: string;
  highlightRange?: [number, number] | null;
  diagnostics?: DiagnosticMarker[];
  onLineClick?: (line: number) => void;
}

export function CodeViewer({
  code,
  fileName = "source.cpp",
  height = "420px",
  highlightRange,
  diagnostics = [],
  onLineClick,
}: CodeViewerProps) {
  const theme = useWorkbenchStore((s) => s.theme);
  const editorRef = useRef<StandaloneEditor | null>(null);
  const monacoRef = useRef<MonacoApi | null>(null);
  const decorationsRef = useRef<string[]>([]);

  const handleMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
    if (onLineClick) {
      editor.onMouseDown((evt) => {
        const line = evt.target.position?.lineNumber;
        if (line) onLineClick(line);
      });
    }
  };

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;

    if (highlightRange && highlightRange[0] > 0) {
      const [startL, endL] = highlightRange;
      decorationsRef.current = editor.deltaDecorations(decorationsRef.current, [
        {
          range: new monaco.Range(startL, 1, Math.max(startL, endL), 1),
          options: {
            isWholeLine: true,
            className: "brm-highlight-line",
            inlineClassName: "bg-cyan-500/20",
            linesDecorationsClassName: "border-l-2 border-cyan-400",
          },
        },
      ]);
      editor.revealLineInCenter(startL);
    } else {
      decorationsRef.current = editor.deltaDecorations(decorationsRef.current, []);
    }
  }, [highlightRange, code]);

  useEffect(() => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    const model = editor?.getModel();
    if (!editor || !monaco || !model) return;
    const markers = diagnostics.map((d) => ({
      startLineNumber: Math.max(1, d.line),
      startColumn: Math.max(1, d.column),
      endLineNumber: Math.max(1, d.line),
      endColumn: Math.max(2, d.column + 4),
      message: d.message,
      severity:
        d.severity === "error" || d.severity === "fatal error"
          ? monaco.MarkerSeverity.Error
          : monaco.MarkerSeverity.Warning,
    }));
    monaco.editor.setModelMarkers(model, "clang-cpp17", markers);
  }, [diagnostics, code]);

  const lines = code.split("\n");

  return (
    <div className="border border-graphite-700 rounded-md overflow-hidden bg-graphite-900">
      <div className="flex items-center justify-between px-3 py-1.5 bg-graphite-850 border-b border-graphite-700 text-xs font-mono text-slate-300">
        <span>{fileName}</span>
        <div className="flex items-center gap-3 text-slate-400">
          {highlightRange ? (
            <span className="text-cyan-300">
              Span L{highlightRange[0]}–L{highlightRange[1]}
            </span>
          ) : null}
          <span>{lines.length} lines</span>
        </div>
      </div>
      <div style={{ height }}>
        <Editor
          height={height}
          defaultLanguage="cpp"
          value={code}
          theme={theme === "dark" ? "vs-dark" : "light"}
          onMount={handleMount}
          options={{
            readOnly: true,
            minimap: { enabled: false },
            fontSize: 12.5,
            lineNumbers: "on",
            scrollBeyondLastLine: false,
            automaticLayout: true,
            glyphMargin: true,
          }}
          loading={
            <pre className="p-3 text-xs font-mono text-slate-300 overflow-auto h-full">
              {lines.map((l, i) => {
                const ln = i + 1;
                const active = highlightRange && ln >= highlightRange[0] && ln <= highlightRange[1];
                return (
                  <div
                    key={ln}
                    onClick={() => onLineClick?.(ln)}
                    className={`px-2 py-0.5 cursor-pointer ${active ? "bg-cyan-500/20 border-l-2 border-cyan-400" : ""}`}
                  >
                    <span className="inline-block w-8 text-slate-500 select-none">{ln}</span>
                    <span>{l || " "}</span>
                  </div>
                );
              })}
            </pre>
          }
        />
      </div>
    </div>
  );
}
