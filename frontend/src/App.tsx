import { useCallback, useEffect, useState } from "react";
import { Headset, LayoutDashboard, PhoneOutgoing, Stethoscope, Wallet } from "lucide-react";
import { api } from "./api";
import { CaseJourney } from "./components/CaseJourney";
import { Logo } from "./components/Logo";
import { DetailsSwitch, useDetails } from "./components/details";
import { BystanderScreen } from "./screens/BystanderScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DeskCopilotScreen } from "./screens/DeskCopilotScreen";
import type { AccidentCase, CaseDetailResponse, DashboardOverviewResponse } from "./types";

type TabId = "bystander" | "desk" | "police" | "claim" | "dashboard";

export function App() {
  const [tab, setTab] = useState<TabId>("bystander");
  const [activeCaseId, setActiveCaseId] = useState("CASE-TX-0098");
  const [caseDetail, setCaseDetail] = useState<CaseDetailResponse | null>(null);
  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [aiMode, setAiMode] = useState<string | null>(null); // unknown until the server answers: show nothing, not a false alarm
  const { show: showDetails } = useDetails();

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
      patient_name: "Unidentified patient",
      family_language: "ta",
    });
    setActiveCaseId(res.case.case_id);
    setCaseDetail(res);
    setTab("bystander");
    refreshOverview();
  };

  const handleResetDemo = async () => {
    await api.resetDemoCases();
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

        <nav className="nav-tabs" aria-label="Screens">
          {(
            [
              ["bystander", <Headset size={15} key="i" />, "Roadside call"],
              ["desk", <Stethoscope size={15} key="i" />, "Hospital desk"],
              ["police", <PhoneOutgoing size={15} key="i" />, "Police call"],
              ["claim", <Wallet size={15} key="i" />, "Claim & family"],
              ["dashboard", <LayoutDashboard size={15} key="i" />, "District view"],
            ] as [TabId, React.ReactNode, string][]
          ).map(([id, icon, label]) => (
            <button key={id} className={`nav-tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
              {icon} {label}
            </button>
          ))}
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
        {(tab === "desk" || tab === "police" || tab === "claim") && (
          <DeskCopilotScreen
            key={tab}
            role={tab === "desk" ? "desk_copilot" : tab === "police" ? "police_caller" : "claim_family"}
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

export default App;
