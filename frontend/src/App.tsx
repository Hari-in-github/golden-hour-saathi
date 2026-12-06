import { useCallback, useEffect, useState } from "react";
import { LayoutDashboard, Route } from "lucide-react";
import { api } from "./api";
import { TranscriptCacheProvider, useTranscriptCache } from "./audio/useVoiceSession";
import { CaseJourney } from "./components/CaseJourney";
import { Logo } from "./components/Logo";
import { DetailsSwitch, useDetails } from "./components/details";
import { BystanderScreen } from "./screens/BystanderScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DeskCopilotScreen } from "./screens/DeskCopilotScreen";
import type { AccidentCase, CaseDetailResponse, DashboardOverviewResponse } from "./types";

type CaseTab = "bystander" | "desk" | "police" | "claim" | "family";
type TabId = CaseTab | "dashboard";

function AppContent() {
  const [tab, setTabState] = useState<TabId>("bystander");
  // The case screen last open, so "This case" returns to it.
  const [lastCaseTab, setLastCaseTab] = useState<CaseTab>("bystander");
  const setTab = useCallback((t: TabId) => {
    setTabState(t);
    if (t !== "dashboard") setLastCaseTab(t);
  }, []);
  const [activeCaseId, setActiveCaseId] = useState("CASE-TX-0098");
  const [caseDetail, setCaseDetail] = useState<CaseDetailResponse | null>(null);
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [aiMode, setAiMode] = useState<string | null>(null); // unknown until the server answers: show nothing, not a false alarm
  const { show: showDetails } = useDetails();
  const transcriptCache = useTranscriptCache();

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
      patient_name: "Unidentified patient",
    });
    setActiveCaseId(res.case.case_id);
    setCaseDetail(res);
    setTab("bystander");
    refreshOverview();
  };

  const handleResetDemo = async () => {
    await api.resetDemoCases();
    transcriptCache?.clearTranscripts();
    await refreshCase(activeCaseId);
    refreshOverview();
  };

  const funnel = overview?.funnel;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <Logo size={38} />
          </div>
          <div>
            <h1>Golden Hour Saathi</h1>
            <span>From the roadside to recovery</span>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Views">
          <button className={`nav-tab ${tab !== "dashboard" ? "active" : ""}`} onClick={() => setTab(lastCaseTab)}>
            <Route size={15} /> This case
          </button>
          <button className={`nav-tab ${tab === "dashboard" ? "active" : ""}`} onClick={() => setTab("dashboard")}>
            <LayoutDashboard size={15} /> District view
          </button>
        </nav>

        <div className="topbar-meta">
          {/* A missing connection is always shown; the platform name only with details on. */}
          {aiMode !== null && (aiMode === "mock" || showDetails) && (
            <span className={`pill ${aiMode === "mock" ? "red" : "green"}`}>
              {aiMode === "mock" ? "No Gemini credentials" : `Gemini on ${aiMode === "vertex" ? "Vertex AI" : "Gemini API"}`}
            </span>
          )}
          <DetailsSwitch />
        </div>
      </header>

      <main className="main-container">
        {tab !== "dashboard" && funnel && (
          <button className="impact-line" onClick={() => setTab("dashboard")} title="Open the district view">
            <span>{funnel.district} today</span>
            <span>
              <strong>{funnel.crashes_reported}</strong> crashes
            </span>
            <span>
              <strong>{funnel.in_hospital_60m}</strong> in hospital within the golden hour
            </span>
            <span>
              <strong>₹{funnel.total_secured_inr.toLocaleString("en-IN")}</strong> free treatment in use
            </span>
          </button>
        )}
        {tab !== "dashboard" && (
          <CaseJourney detail={caseDetail} active={tab} onSelect={(t) => setTab(t)} onNewCrash={handleCreateFreshDemoCase} />
        )}
        {tab === "bystander" && (
          <BystanderScreen
            caseDetail={caseDetail}
            onCaseUpdated={handleCaseUpdatedFromWs}
          />
        )}
        {(tab === "desk" || tab === "police" || tab === "claim" || tab === "family") && (
          <DeskCopilotScreen
            key={tab}
            role={
              tab === "desk"
                ? "desk_copilot"
                : tab === "police"
                  ? "police_caller"
                  : tab === "claim"
                    ? "claim_billing"
                    : "family_support"
            }
            caseDetail={caseDetail}
            onRefreshCase={refreshCase}
            onCaseUpdated={handleCaseUpdatedFromWs}
            onResetDemo={handleResetDemo}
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

export function App() {
  return (
    <TranscriptCacheProvider>
      <AppContent />
    </TranscriptCacheProvider>
  );
}

export default App;
