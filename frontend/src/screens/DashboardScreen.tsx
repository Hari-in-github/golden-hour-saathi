import { useState } from "react";
import { AlertCircle, BarChart3, MessageSquareCode, Sparkles } from "lucide-react";
import { api } from "../api";
import { STAGE_LABEL, languageName } from "../components/caseStatus";
import type { DashboardOverviewResponse, StaffCopilotResponse } from "../types";

interface Props {
  overview: DashboardOverviewResponse | null;
  onSelectCase: (caseId: string) => void;
}

const PRESET_QUESTIONS = [
  "Which cases in my district may time out today?",
  "Which cases are close to the ₹1.5 lakh or 7-day limit?",
  "Give me a summary of the district today",
];

const seconds = (ms: number | null | undefined) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);

export function DashboardScreen({ overview, onSelectCase }: Props) {
  const [question, setQuestion] = useState(PRESET_QUESTIONS[0]);
  const [copilotResp, setCopilotResp] = useState<StaffCopilotResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const funnel = overview?.funnel;
  const telemetry = overview?.telemetry;

  const askCopilot = async (q: string) => {
    setQuestion(q);
    setLoading(true);
    try {
      const res = await api.askCopilot(q, funnel?.district ?? "Lucknow");
      setCopilotResp(res);
    } finally {
      setLoading(false);
    }
  };

  const stages = [
    { label: "Crashes reported", value: funnel?.crashes_reported ?? 0 },
    { label: "In hospital within the golden hour", value: funnel?.in_hospital_60m ?? 0 },
    { label: "Free treatment started (PM-RAHAT)", value: funnel?.case_registered ?? 0 },
    { label: "Police confirmed", value: funnel?.police_confirmed ?? 0 },
    { label: "Hospital paid", value: funnel?.claim_settled ?? 0 },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* Top 5-Stage Golden Hour Funnel */}
      <div className="card">
        <div className="card-title">
          <div>
            <h2>
              <BarChart3 size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
              {funnel?.district ?? "Lucknow"} district: from crash to recovery
            </h2>
            <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
              Every case, stage by stage · sample district data for the demo
            </span>
          </div>
          <span className="pill green" title="Treatment cover in use across the district's cases (sample data)">
            Cover in use: ₹{(funnel?.total_secured_inr ?? 0).toLocaleString("en-IN")}
          </span>
        </div>

        <div className="grid-5">
          {stages.map((st) => (
            <div key={st.label} className="stat">
              <div className="stat-label">{st.label}</div>
              <div className="stat-value">{st.value}</div>
            </div>
          ))}
        </div>

        {funnel && funnel.station_bottlenecks.length > 0 && (
          <div className="alert-banner">
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AlertCircle size={16} />
              Needs attention:{" "}
              {funnel.station_bottlenecks
                .map(
                  (b) =>
                    `${b.station_name} has ${b.cases_near_timeout} ${b.cases_near_timeout === 1 ? "case" : "cases"} close to the police deadline` +
                    (b.cases_expired ? ` and ${b.cases_expired} past it` : "")
                )
                .join(" · ")}
            </div>
          </div>
        )}
      </div>

      <div className="grid-2">
        {/* District staff copilot: answers computed from live case data */}
        <div className="card">
          <div className="card-title">
            <h3>
              <Sparkles size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--green)" }} />
              Ask about the district (answers from the live cases)
            </h3>
            <span className="pill blue">Cites the scheme rules</span>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
            {PRESET_QUESTIONS.map((q) => (
              <button key={q} className="btn sm" onClick={() => askCopilot(q)}>
                {q}
              </button>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && askCopilot(question)}
            />
            <button className="btn primary" onClick={() => askCopilot(question)} disabled={loading}>
              <MessageSquareCode size={15} /> {loading ? "Asking..." : "Ask"}
            </button>
          </div>
          {copilotResp && (
            <div className="answer-box">
              <div>{copilotResp.answer}</div>
              {copilotResp.at_risk_case_ids.length > 0 && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                  {copilotResp.at_risk_case_ids.map((cid) => (
                    <button key={cid} className="btn sm danger" onClick={() => onSelectCase(cid)}>
                      Open {cid}
                    </button>
                  ))}
                </div>
              )}
              <div style={{ marginTop: 6 }}>
                {copilotResp.citations.map((cit) => (
                  <span key={cit} className="citation-tag">
                    {cit}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Measured on real Gemini Live turns only */}
        <div className="card">
          <div className="card-title">
            <h3>Live voice performance</h3>
            <span className={`pill ${telemetry && telemetry.live_turns > 0 ? "green" : ""}`}>
              {telemetry && telemetry.live_turns > 0 ? `${telemetry.live_turns} live ${telemetry.live_turns === 1 ? "turn" : "turns"}` : "No live calls yet"}
            </span>
          </div>
          {telemetry && telemetry.timed_turns > 0 ? (
            <>
              <div className="kv-row">
                <span className="kv-label">Reply time, median / slowest 5%</span>
                <strong>
                  {seconds(telemetry.p50_latency_ms)} / {seconds(telemetry.p95_latency_ms)}
                </strong>
              </div>
              <div className="kv-row">
                <span className="kv-label">Measured replies</span>
                <strong>{telemetry.timed_turns}</strong>
              </div>
            </>
          ) : (
            <p className="hint">
              Reply time appears here after the first real Gemini Live turn. Sample data and the offline simulator are
              never counted.
            </p>
          )}
          <div className="kv-row">
            <span className="kv-label">Languages heard</span>
            <strong>{telemetry && telemetry.languages_heard.length > 0 ? telemetry.languages_heard.map(languageName).join(", ") : "—"}</strong>
          </div>
          <div className="kv-row">
            <span className="kv-label">Gemini audio cost per case</span>
            <strong>
              {telemetry?.avg_cost_per_live_case_inr != null ? `₹${telemetry.avg_cost_per_live_case_inr.toFixed(2)}` : "—"}
            </strong>
          </div>
          <p className="hint">
            Reply time runs from when the speaker stops (or a typed line is sent) to the agent's first sound, including
            tool calls. Cost is an
            estimate: audio minutes × ₹{telemetry?.cost_rate_inr_per_min ?? 0}/min (set in config).
          </p>
        </div>
      </div>

      {/* Case Pipeline Table */}
      <div className="card">
        <div className="card-title">
          <h3>Cases in the district</h3>
          <span className="pill">{overview?.recent_cases.length ?? 0} cases</span>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Case</th>
                <th>Patient</th>
                <th>PM-RAHAT case</th>
                <th>Station</th>
                <th>Police deadline</th>
                <th>Cover used</th>
                <th>Stage</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {(overview?.recent_cases ?? []).map((row) => (
                <tr key={row.case_id}>
                  <td>
                    <strong>{row.case_id}</strong>
                  </td>
                  <td>{row.patient_name}</td>
                  <td>{row.tx_id ?? "—"}</td>
                  <td>{row.station}</td>
                  <td>
                    {!row.tx_id ? (
                      <span className="pill">Not started</span>
                    ) : (
                      <span className={`pill ${row.police_clock.status_label === "completed" ? "green" : row.police_clock.status_label === "red" ? "red" : "amber"}`}>
                        {row.police_clock.status_label === "completed"
                          ? "Confirmed"
                          : row.police_clock.remaining_hours <= 0
                            ? "Deadline passed"
                            : `${row.police_clock.remaining_hours.toFixed(1)} h left`}
                      </span>
                    )}
                  </td>
                  <td>₹{row.spend_inr.toLocaleString("en-IN")}</td>
                  <td>{STAGE_LABEL[row.stage] ?? row.stage.replaceAll("_", " ")}</td>
                  <td>
                    <button className="btn sm" onClick={() => onSelectCase(row.case_id)}>
                      Open
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
