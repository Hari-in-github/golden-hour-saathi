import { useState } from "react";
import { AlertCircle, BarChart3, MessageSquareCode, Sparkles } from "lucide-react";
import { api } from "../api";
import type { DashboardOverviewResponse, StaffCopilotResponse } from "../types";

interface Props {
  overview: DashboardOverviewResponse | null;
  onSelectCase: (caseId: string) => void;
}

const PRESET_QUESTIONS = [
  "Which cases in my district may time out today?",
  "Which cases are near the ₹1.5L / Day-7 cap?",
  "Show district funnel summary and rupees secured",
];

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
    { label: "Crashes Reported", value: funnel?.crashes_reported ?? 0 },
    { label: "In Hospital ≤ 60 min", value: funnel?.in_hospital_60m ?? 0 },
    { label: "PM-RAHAT Registered", value: funnel?.case_registered ?? 0 },
    { label: "Police Confirmed", value: funnel?.police_confirmed ?? 0 },
    { label: "Claim Settled", value: funnel?.claim_settled ?? 0 },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* Top 5-Stage Golden Hour Funnel */}
      <div className="card">
        <div className="card-title">
          <div>
            <h2>
              <BarChart3 size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
              Golden-Hour District Funnel — {funnel?.district ?? "Lucknow"}
            </h2>
            <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
              Live crash-to-compensation conversion · BigQuery / Looker-ready schema
            </span>
          </div>
          <span className="pill green">
            Secured: ₹{(funnel?.total_secured_inr ?? 0).toLocaleString("en-IN")}
          </span>
        </div>

        <div className="grid-5">
          {stages.map((st) => (
            <div
              key={st.label}
              style={{
                background: "#0b1324",
                border: "1px solid var(--border)",
                borderRadius: 11,
                padding: 12,
              }}
            >
              <div style={{ fontSize: "0.75rem", color: "var(--muted)" }}>{st.label}</div>
              <div style={{ fontSize: "1.6rem", fontWeight: 800, marginTop: 4 }}>{st.value}</div>
            </div>
          ))}
        </div>

        {funnel && funnel.station_bottlenecks.length > 0 && (
          <div className="confirm-banner" style={{ borderColor: "var(--red)", background: "rgba(239,68,68,0.1)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: "0.86rem" }}>
              <AlertCircle size={16} color="#fca5a5" />
              Bottleneck Alert:{" "}
              {funnel.station_bottlenecks
                .map(
                  (b) =>
                    `${b.station_name} (${b.cases_near_timeout} near timeout, ${b.cases_expired} expired)`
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
              <Sparkles size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--amber)" }} />
              District Staff Copilot (answers from live case data)
            </h3>
            <span className="pill blue">Cited Guidelines</span>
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
            <div
              style={{
                marginTop: 12,
                padding: 12,
                borderRadius: 10,
                background: "#090f1d",
                border: "1px solid var(--border)",
                fontSize: "0.86rem",
              }}
            >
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

        {/* Live Telemetry & Unit Economics */}
        <div className="card">
          <div className="card-title">
            <h3>Prototype Telemetry &amp; Unit Economics</h3>
            <span className="pill green">ROI {telemetry?.roi_multiple ?? 0}x</span>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Response Latency (p50 / p95)</span>
            <strong>
              {telemetry?.p50_latency_ms ?? 0} ms / {telemetry?.p95_latency_ms ?? 0} ms (
              {telemetry?.under_1s_rate_pct ?? 100}% &lt; 1s)
            </strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Task Completion Rate</span>
            <strong>{telemetry?.task_completion_rate_pct ?? 100}%</strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Languages Covered</span>
            <strong>{(telemetry?.languages_covered ?? ["hi", "ta", "hi-en"]).join(", ")}</strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Avg AI Cost per Case</span>
            <strong>₹{telemetry?.avg_cost_per_case_inr ?? 0}</strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Total Cover / Claims Secured</span>
            <strong>₹{(telemetry?.total_secured_inr ?? 0).toLocaleString("en-IN")}</strong>
          </div>
        </div>
      </div>

      {/* Case Pipeline Table */}
      <div className="card">
        <div className="card-title">
          <h3>Active District Cases</h3>
          <span className="pill">{overview?.recent_cases.length ?? 0} cases</span>
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Patient</th>
                <th>TX ID</th>
                <th>Station</th>
                <th>Police Clock</th>
                <th>Spend</th>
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
                    <span className={`pill ${row.police_clock.status_label === "completed" ? "green" : row.police_clock.status_label === "red" ? "red" : "amber"}`}>
                      {row.police_clock.status_label === "completed"
                        ? "Confirmed"
                        : `${row.police_clock.remaining_hours}h left`}
                    </span>
                  </td>
                  <td>₹{row.spend_inr.toLocaleString("en-IN")}</td>
                  <td>{row.stage.replaceAll("_", " ")}</td>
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
