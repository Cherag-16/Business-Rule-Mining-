import { NavLink } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  BookOpen,
  Code2,
  Cpu,
  Database,
  FileCheck2,
  FlaskConical,
  GitBranch,
  Moon,
  Scissors,
  Sun,
} from "lucide-react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { useWorkbenchStore } from "../store/workbenchStore";

const NAV_ITEMS = [
  { to: "/", label: "Research Dashboard", icon: Activity },
  { to: "/workspace", label: "Source Workspace", icon: Code2 },
  { to: "/benchmarks", label: "Benchmark Explorer", icon: Database },
  { to: "/static-studio", label: "Static Analysis Studio", icon: GitBranch },
  { to: "/slicing", label: "Slicing & Evidence", icon: Scissors },
  { to: "/rules", label: "Rules & Validator", icon: FileCheck2 },
  { to: "/experiments", label: "Experiment Lab", icon: FlaskConical },
  { to: "/metrics", label: "Metrics & Errors", icon: BarChart3 },
  { to: "/reports", label: "Human IAA & Reports", icon: BookOpen },
];

export function Layout({ children }: { children: ReactNode }) {
  const { theme, toggleTheme, selectedBenchmarkVersion, selectedProjectId } = useWorkbenchStore();
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 30_000 });
  const dashQ = useQuery({
    queryKey: ["dashboard", selectedBenchmarkVersion],
    queryFn: () => api.dashboard(selectedBenchmarkVersion),
    staleTime: 15_000,
  });

  const health = healthQ.data;
  const dash = dashQ.data;
  const providers = health?.configured_llm_providers || {};
  const anyLiveKey = Object.values(providers).some(Boolean);
  const officialLoaded = Boolean(dash?.official_benchmark_loaded);

  return (
    <div className="min-h-screen flex bg-graphite-950 text-slate-100">
      {/* Persistent Research Navigation Sidebar */}
      <aside className="w-60 shrink-0 border-r border-graphite-700 bg-graphite-900 flex flex-col">
        <div className="px-4 py-4 border-b border-graphite-700">
          <div className="flex items-center gap-2">
            <Cpu className="w-5 h-5 text-cyan-400" />
            <div>
              <div className="text-sm font-semibold tracking-tight text-slate-100">BRM Workbench</div>
              <div className="text-[11px] text-slate-400">Hybrid LLM + Static Analysis</div>
            </div>
          </div>
        </div>

        <nav className="flex-1 py-3 px-2 space-y-1 overflow-y-auto" aria-label="Primary">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-300 hover:bg-graphite-800 hover:text-slate-100 border border-transparent"
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="p-3 border-t border-graphite-700 text-[11px] text-slate-400 space-y-1">
          <div className="flex items-center justify-between">
            <span>Author</span>
            <span className="text-cyan-300 font-medium">Cherag Saxena</span>
          </div>
          <div className="flex items-center justify-between">
            <span>Clang C++17</span>
            <span className={health?.clang_available ? "text-emerald-400 font-mono" : "text-rose-400 font-mono"}>
              {health?.clang_available ? "READY" : "MISSING"}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span>Live LLM Key</span>
            <span className={anyLiveKey ? "text-emerald-400 font-mono" : "text-amber-400 font-mono"}>
              {anyLiveKey ? health?.default_llm_provider?.toUpperCase() : "UNSET"}
            </span>
          </div>
          <div className="truncate text-[10px] text-slate-500" title={health?.analyzer_version}>
            {health?.analyzer_version || "analyzer loading..."}
          </div>
        </div>
      </aside>

      {/* Main Content Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-12 shrink-0 border-b border-graphite-700 bg-graphite-900/80 px-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 text-xs overflow-x-auto">
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-graphite-800 border border-graphite-700">
              <span className="text-slate-400">Corpus:</span>
              <span className="font-mono text-cyan-300">{selectedBenchmarkVersion}</span>
              {!officialLoaded ? (
                <span className="ml-1 px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 text-[10px]">
                  Official BRM-v1.1.1 Not Loaded
                </span>
              ) : null}
            </div>
            {selectedProjectId ? (
              <div className="px-2.5 py-1 rounded bg-graphite-800 border border-graphite-700 font-mono text-slate-300">
                Project: {selectedProjectId.slice(0, 8)}
              </div>
            ) : null}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              className="p-1.5 rounded border border-graphite-700 bg-graphite-800 text-slate-300 hover:text-cyan-300"
            >
              {theme === "dark" ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
