import type {
  AccidentCase,
  AgentCard,
  CaseDetailResponse,
  DashboardOverviewResponse,
  LanguageCode,
  RoleAgent,
  StaffCopilotResponse,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`API ${resp.status}: ${detail}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () =>
    requestJson<{ status: string; app: string; ai_mode: string; live_model: string }>("/api/health"),

  listAgents: () => requestJson<{ agents: AgentCard[] }>("/api/agents"),

  listCases: (district?: string) =>
    requestJson<AccidentCase[]>(district ? `/api/cases?district=${encodeURIComponent(district)}` : "/api/cases"),

  createCase: (payload: {
    case_id?: string;
    district?: string;
    caller_language?: LanguageCode;
    crash_location?: string;
    patient_name?: string;
    is_hit_and_run?: boolean;
    family_language?: LanguageCode;
  }) =>
    requestJson<CaseDetailResponse>("/api/cases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCaseDetail: (caseId: string) => requestJson<CaseDetailResponse>(`/api/cases/${encodeURIComponent(caseId)}`),

  runTurn: (caseId: string, role: RoleAgent, text: string, language?: LanguageCode) =>
    requestJson<{
      case_id: string;
      role: RoleAgent;
      language: LanguageCode;
      reply_text: string;
      citations: string[];
      pending_action: unknown;
      latency_ms: number;
    }>(`/api/cases/${encodeURIComponent(caseId)}/turn`, {
      method: "POST",
      body: JSON.stringify({ role, text, language }),
    }),

  confirmAction: (caseId: string, actionId?: string) =>
    requestJson<Record<string, unknown>>(`/api/cases/${encodeURIComponent(caseId)}/confirm`, {
      method: "POST",
      body: JSON.stringify({ action_id: actionId ?? null }),
    }),

  markAdmitted: (caseId: string) =>
    requestJson<CaseDetailResponse>(`/api/cases/${encodeURIComponent(caseId)}/admit`, {
      method: "POST",
    }),

  advanceClock: (
    caseId: string,
    payload: { police_hours_elapsed?: number; treatment_days_elapsed?: number; add_spend_inr?: number }
  ) =>
    requestJson<CaseDetailResponse>(`/api/cases/${encodeURIComponent(caseId)}/advance-clock`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDashboardFunnel: (district?: string) =>
    requestJson<DashboardOverviewResponse>(
      district ? `/api/dashboard/funnel?district=${encodeURIComponent(district)}` : "/api/dashboard/funnel"
    ),

  askCopilot: (question: string, district = "Lucknow") =>
    requestJson<StaffCopilotResponse>("/api/copilot/ask", {
      method: "POST",
      body: JSON.stringify({ question, district }),
    }),
  generateDummyDischarge: (caseId: string) =>
    requestJson<CaseDetailResponse>(`/api/cases/${encodeURIComponent(caseId)}/demo/dummy-discharge`, {
      method: "POST",
    }),
  settleClaim: (caseId: string) =>
    requestJson<CaseDetailResponse>(`/api/cases/${encodeURIComponent(caseId)}/demo/settle-claim`, { method: "POST" }),
  resetDemoCases: () => requestJson<{ reset: number }>("/api/demo/reset-cases", { method: "POST" }),
};
