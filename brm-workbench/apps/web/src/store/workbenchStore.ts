import { create } from "zustand";

interface WorkbenchState {
  theme: "dark" | "light";
  selectedProjectId: string | null;
  selectedFileId: string | null;
  selectedAnalysisRunId: string | null;
  selectedFunctionId: string | null;
  selectedCandidateId: string | null;
  selectedExperimentId: string | null;
  selectedBenchmarkVersion: string;
  highlightLines: [number, number] | null;
  toggleTheme: () => void;
  setProjectId: (id: string | null) => void;
  setFileId: (id: string | null) => void;
  setAnalysisRunId: (id: string | null) => void;
  setFunctionId: (id: string | null) => void;
  setCandidateId: (id: string | null) => void;
  setExperimentId: (id: string | null) => void;
  setBenchmarkVersion: (version: string) => void;
  setHighlightLines: (range: [number, number] | null) => void;
}

export const useWorkbenchStore = create<WorkbenchState>((set) => ({
  theme: "dark",
  selectedProjectId: null,
  selectedFileId: null,
  selectedAnalysisRunId: null,
  selectedFunctionId: null,
  selectedCandidateId: null,
  selectedExperimentId: null,
  selectedBenchmarkVersion: "DEV-FIXTURES-v0.1",
  highlightLines: null,
  toggleTheme: () =>
    set((s) => {
      const next = s.theme === "dark" ? "light" : "dark";
      if (typeof document !== "undefined") {
        document.documentElement.classList.toggle("dark", next === "dark");
      }
      return { theme: next };
    }),
  setProjectId: (id) =>
    set({
      selectedProjectId: id,
      selectedFileId: null,
      selectedAnalysisRunId: null,
      selectedFunctionId: null,
      selectedCandidateId: null,
      highlightLines: null,
    }),
  setFileId: (id) => set({ selectedFileId: id }),
  setAnalysisRunId: (id) => set({ selectedAnalysisRunId: id, selectedFunctionId: null, selectedCandidateId: null }),
  setFunctionId: (id) => set({ selectedFunctionId: id }),
  setCandidateId: (id) => set({ selectedCandidateId: id }),
  setExperimentId: (id) => set({ selectedExperimentId: id }),
  setBenchmarkVersion: (version) => set({ selectedBenchmarkVersion: version }),
  setHighlightLines: (range) => set({ highlightLines: range }),
}));
