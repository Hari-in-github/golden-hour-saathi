import { useCallback, useEffect, useState } from "react";
import { Activity, Headset, LayoutDashboard, Stethoscope } from "lucide-react";
import { api } from "./api";
import { BystanderScreen } from "./screens/BystanderScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DeskCopilotScreen } from "./screens/DeskCopilotScreen";
import type { AccidentCase, CaseDetailResponse, DashboardOverviewResponse } from "./types";

type TabId = "bystander" | "desk" | "dashboard";

export function App() {
  const [tab, setTab] = useState<TabId>("bystander");
  const [activeCaseId, setActiveCaseId] = useState("CASE-TX-0098");
  const [caseDetail, setCaseDetail] = useState<CaseDetailResponse | null>(null);
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [aiMode, setAiMode] = useState("mock");

  const refreshCase = useCallback(async (cid: string) => {
    try {
      const detail = await api.getCaseDetail(cid);
      setCaseDetail(detail);
    } catch {
      // ignore transient startup
    }
  }, []);

  const refreshOverview = useCallback(async () => {
    try {
      const ov = await api.getDashboardFunnel();
      setOverview(ov);
    } catch {
      // ignore transient startup
    }
  }, []);

  useEffect(() => {
    api.health().then((h) => setAiMode(h.ai_mode)).catch(() => {});
    refreshCase(activeCaseId);
    refreshOverview();
  }, [activeCaseId, refreshCase, refreshOverview]);

  // Real-time dashboard WebSocket
  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/dashboard`);
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data) as { type: string; overview?: DashboardOverviewResponse; updated_case_id?: string };
      if (msg.overview) {
        setOverview(msg.overview);
      }
      if (msg.updated_case_id && msg.updated_case_id === activeCaseId) {
        refreshCase(activeCaseId);
      }
    };
    return () => ws.close();
  }, [activeCaseId, refreshCase]);

  const handleCaseUpdatedFromWs = useCallback(
    (updated: AccidentCase) => {
      if (updated.case_id === activeCaseId) {
        refreshCase(updated.case_id);
      }
      refreshOverview();
    },
    [activeCaseId, refreshCase, refreshOverview]
  );

  const handleCreateFreshDemoCase = async () => {
    const res = await api.createCase({
      district: "Lucknow",
      caller_language: "hi-en",
      crash_location: "NH-44 Km 18",
      patient_name: "Unknown Accident Victim",
      family_language: "ta",
    });
    setActiveCaseId(res.case.case_id);
    setCaseDetail(res);
    refreshOverview();
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <Activity size={19} />
          </div>
          <div>
            <h1>Golden Hour Saathi</h1>
            <span>Gemini Live Voice Agents · Crash to Compensation</span>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary screens">
          <button
            className={`nav-tab ${tab === "bystander" ? "active" : ""}`}
            onClick={() => setTab("bystander")}
          >
            <Headset size={15} /> 1. Bystander Call
          </button>
          <button
            className={`nav-tab ${tab === "desk" ? "active" : ""}`}
            onClick={() => setTab("desk")}
          >
            <Stethoscope size={15} /> 2. Desk / Police / Claim
          </button>
          <button
            className={`nav-tab ${tab === "dashboard" ? "active" : ""}`}
            onClick={() => setTab("dashboard")}
          >
            <LayoutDashboard size={15} /> 3. District Dashboard
          </button>
        </nav>

        <div className="topbar-meta">
          <span className="pill amber">Case: {activeCaseId}</span>
          <span className={`pill ${aiMode === "mock" ? "red" : "green"}`}>
            AI: {aiMode === "mock" ? "No Gemini credentials" : `Gemini on ${aiMode === "vertex" ? "Vertex AI" : "Gemini API"}`}
          </span>
        </div>
      </header>

      <main className="main-container">
        {tab === "bystander" && (
          <BystanderScreen
            caseDetail={caseDetail}
            onCaseUpdated={handleCaseUpdatedFromWs}
            onNewCrashCall={handleCreateFreshDemoCase}
          />
        )}
        {tab === "desk" && (
          <DeskCopilotScreen
            caseDetail={caseDetail}
            onRefreshCase={refreshCase}
            onCaseUpdated={handleCaseUpdatedFromWs}
          />
        )}
        {tab === "dashboard" && (
          <DashboardScreen
            overview={overview}
            onSelectCase={(cid) => {
              setActiveCaseId(cid);
              setTab("desk");
            }}
          />
        )}
      </main>
    </div>
  );
}

export default App;
