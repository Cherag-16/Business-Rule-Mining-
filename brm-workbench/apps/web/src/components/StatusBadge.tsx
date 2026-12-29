interface StatusBadgeProps {
  status: string;
}

const STYLES: Record<string, string> = {
  VALID: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  PASSED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  COMPLETED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  TP: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
  UNANNOTATED_VERIFIED: "bg-cyan-500/15 text-cyan-300 border-cyan-500/40",
  INVALID: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  FAILED: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  FP: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  FN: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  UNANNOTATED_FAILED: "bg-rose-500/15 text-rose-300 border-rose-500/40",
  RUNNING: "bg-amber-500/15 text-amber-300 border-amber-500/40 animate-pulse",
  PREFLIGHT: "bg-amber-500/15 text-amber-300 border-amber-500/40",
  EVALUATED: "bg-blue-500/15 text-blue-300 border-blue-500/40",
  CREATED: "bg-slate-500/15 text-slate-300 border-slate-500/40",
  SUPERSEDED: "bg-slate-600/20 text-slate-400 border-slate-600/40 line-through",
};

export function StatusBadge({ status }: StatusBadgeProps) {
  const cls = STYLES[status] || "bg-slate-500/15 text-slate-300 border-slate-500/40";
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono font-medium border ${cls}`}
    >
      {status}
    </span>
  );
}
