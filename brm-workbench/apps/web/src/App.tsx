import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { BenchmarksPage } from "./pages/BenchmarksPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExperimentLabPage } from "./pages/ExperimentLabPage";
import { MetricsPage } from "./pages/MetricsPage";
import { ReportsPage } from "./pages/ReportsPage";
import { RulesPage } from "./pages/RulesPage";
import { SlicingPage } from "./pages/SlicingPage";
import { StaticStudioPage } from "./pages/StaticStudioPage";
import { WorkspacePage } from "./pages/WorkspacePage";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/workspace" element={<WorkspacePage />} />
        <Route path="/benchmarks" element={<BenchmarksPage />} />
        <Route path="/static-studio" element={<StaticStudioPage />} />
        <Route path="/slicing" element={<SlicingPage />} />
        <Route path="/rules" element={<RulesPage />} />
        <Route path="/experiments" element={<ExperimentLabPage />} />
        <Route path="/metrics" element={<MetricsPage />} />
        <Route path="/reports" element={<ReportsPage />} />
      </Routes>
    </Layout>
  );
}
