import { useState } from "react";
import { CheckCircle2, Clock, FileCheck2, Mic, MicOff, ShieldAlert, Stethoscope, Wallet } from "lucide-react";
import { api } from "../api";
import { useVoiceSession } from "../audio/useVoiceSession";
import { VoiceModeBadge } from "../components/VoiceModeBadge";
import type { AccidentCase, CaseDetailResponse, RoleAgent } from "../types";

interface Props {
  caseDetail: CaseDetailResponse | null;
  onRefreshCase: (caseId: string) => Promise<void>;
  onCaseUpdated: (updated: AccidentCase) => void;
}

export function DeskCopilotScreen({ caseDetail, onRefreshCase, onCaseUpdated }: Props) {
  const caseId = caseDetail?.case.case_id ?? "CASE-TX-0098";
  const [activeRole, setActiveRole] = useState<RoleAgent>("desk_copilot");
  const [textInput, setTextInput] = useState("");
  const [busyMsg, setBusyMsg] = useState<string | null>(null);

  const {
    status,
    mode,
    modeDetail,
    micActive,
    lastLatencyMs,
    toggleMic,
    transcripts,
    pendingAction,
    lastHandoff,
    sendText,
    confirmPending,
  } = useVoiceSession(activeRole, caseId, onCaseUpdated);

  const c = caseDetail?.case;
  const polClock = caseDetail?.police_clock;
  const cov = caseDetail?.treatment_coverage;
  const claimElig = caseDetail?.claim_eligibility;
  const compRoutes = caseDetail?.compensation_routes ?? [];

  const handleConfirm = async (actionId?: string) => {
    // One confirmation path: the voice session executes it and tells the agent.
    confirmPending(actionId);
    window.setTimeout(() => void onRefreshCase(caseId), 800);
  };

  const handleAdvanceClock = async (payload: {
    police_hours_elapsed?: number;
    treatment_days_elapsed?: number;
    add_spend_inr?: number;
  }) => {
    setBusyMsg("Updating simulated clock...");
    await api.advanceClock(caseId, payload);
    await onRefreshCase(caseId);
    setBusyMsg(null);
  };

  return (
    <div className="grid-2">
      {/* Left: Hands-free Copilot + Case Live State */}
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="card">
          <div className="card-title">
            <div>
              <h2>Emergency-Desk, Police &amp; Claim Agents</h2>
              <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
                Case {caseId} · Read-back before every action · Session {status}
              </span>
              <div style={{ display: "flex", gap: 8, marginTop: 6, alignItems: "center" }}>
                <VoiceModeBadge mode={mode} detail={modeDetail} />
                <span className={`pill ${lastLatencyMs !== null && lastLatencyMs < 1000 ? "green" : "amber"}`}>
                  {lastLatencyMs !== null ? `Reply in ${(lastLatencyMs / 1000).toFixed(2)} s` : "Latency: speak to measure"}
                </span>
              </div>
            </div>
            <select
              className="select"
              value={activeRole}
              onChange={(e) => setActiveRole(e.target.value as RoleAgent)}
              aria-label="Active frontline agent"
            >
              <option value="desk_copilot">2. Emergency-Desk Copilot</option>
              <option value="police_caller">3. Police Caller (24/48h)</option>
              <option value="claim_family">4. Claim &amp; Family Agent</option>
            </select>
          </div>

          <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
            <button className={`btn ${micActive ? "danger" : "primary"}`} onClick={() => toggleMic()}>
              {micActive ? <MicOff size={16} /> : <Mic size={16} />}
              {micActive ? "Stop mic" : "Speak hands-free (live mic)"}
            </button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
            <button
              className="btn sm"
              onClick={() =>
                sendText("Patient Ramesh Kumar age 35 bike crash NH-44, family speaks Tamil", "hi-en")
              }
            >
              Speak: Open PM-RAHAT + eDAR
            </button>
            <button
              className="btn sm"
              onClick={() =>
                sendText("SI Vikram verified and confirmed this NH-44 crash", "hi-en")
              }
            >
              Police: Record Spoken Confirm
            </button>
            <button
              className="btn sm"
              onClick={() => sendText("Check and submit PM-RAHAT claim", "en")}
            >
              Claim: Package &amp; Submit
            </button>
            <button
              className="btn sm"
              onClick={() => sendText("Hand off to doctor", "en")}
            >
              Hand off to Doctor
            </button>
            <button
              className="btn sm"
              onClick={() => sendText("Tell family about hit-and-run or MACT compensation", "en")}
            >
              Family Compensation Guide
            </button>
          </div>

          <div className="transcript-box" style={{ height: 230 }}>
            {transcripts.length === 0 && (
              <div style={{ color: "var(--muted)", fontSize: "0.84rem", margin: "auto", textAlign: "center" }}>
                Speak hands-free or tap an action above. Every state change requires explicit read-back
                confirmation (&ldquo;Haan&rdquo; / Confirm button).
              </div>
            )}
            {transcripts.map((item) => (
              <div key={item.id} className={`bubble ${item.speaker}`}>
                <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginBottom: 2 }}>
                  {item.speaker} {item.latencyMs ? `· ${item.latencyMs} ms` : ""}
                </div>
                <div>{item.text}</div>
                {item.citations && item.citations.length > 0 && (
                  <div>
                    {item.citations.map((cit) => (
                      <span key={cit} className="citation-tag">
                        {cit}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {pendingAction && (
            <div className="confirm-banner">
              <div style={{ fontSize: "0.86rem", fontWeight: 600 }}>
                Read-Back Confirmation Required ({pendingAction.tool_name})
              </div>
              <div style={{ fontSize: "0.84rem" }}>{pendingAction.readback_text}</div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn success sm" onClick={() => handleConfirm(pendingAction.action_id)}>
                  <CheckCircle2 size={14} /> Confirm &amp; Execute (&ldquo;Haan&rdquo;)
                </button>
                <button className="btn sm" onClick={() => sendText("Haan, confirm kar do")}>
                  Confirm via Voice (&ldquo;Haan&rdquo;)
                </button>
              </div>
            </div>
          )}

          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Speak/type to desk copilot, police officer, or claim desk..."
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && textInput.trim()) {
                  sendText(textInput.trim());
                  setTextInput("");
                }
              }}
            />
            <button
              className="btn primary"
              onClick={() => {
                if (!textInput.trim()) return;
                sendText(textInput.trim());
                setTextInput("");
              }}
            >
              Send
            </button>
          </div>

          {lastHandoff && (
            <div style={{ marginTop: 10 }} className="pill blue">
              {lastHandoff}
            </div>
          )}
        </div>

        {/* Audit Log */}
        <div className="card">
          <div className="card-title">
            <h3>Immutable Action &amp; Citation Log</h3>
            <span className="pill">{c?.audit_log.length ?? 0} steps logged</span>
          </div>
          <div className="audit-list">
            {(c?.audit_log ?? []).slice().reverse().map((evt) => (
              <div key={evt.event_id} className="audit-item">
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 3 }}>
                  <strong>
                    [{evt.actor_role}] {evt.action}
                  </strong>
                  <span className={`pill ${evt.confirmed_by_human ? "green" : "amber"}`}>
                    {evt.confirmed_by_human ? "Confirmed ✓" : "Read-back"}
                  </span>
                </div>
                <div style={{ color: "var(--muted)" }}>{evt.detail}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Right: Slide-6 Emergency Desk Live Card */}
      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="card">
          <div className="card-title">
            <h3>Case Status Card — {c?.case_id}</h3>
            <span className={`pill ${c?.stage === "claim_settled" ? "green" : "amber"}`}>
              {c?.stage.replaceAll("_", " ")}
            </span>
          </div>

          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Patient</span>
            <strong>
              {c?.patient.name} · {c?.patient.gender ?? "Male"} ~{c?.patient.age ?? 35} ·{" "}
              {c?.patient.highway_or_road || "NH-44"}
            </strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>PM-RAHAT (TMS 2.0)</span>
            <strong>
              {c?.treatment.pm_rahat_tx_id
                ? `Case opened ✓ · ID ${c.treatment.pm_rahat_tx_id}`
                : "Not yet opened"}
            </strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>eDAR</span>
            <strong>
              {c?.police.edar_id
                ? `Sent to ${c.police.station_name} ✓ · ${c.police.confirmation_window_hours}h window`
                : "Pending"}
            </strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Police Clock</span>
            <span className={`pill ${polClock?.status_label === "completed" ? "green" : polClock?.status_label === "red" ? "red" : "amber"}`}>
              <Clock size={12} />{" "}
              {polClock?.status_label === "completed"
                ? "Confirmed ✓"
                : `${polClock?.remaining_hours ?? 48}h left`}
            </span>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Family Notice</span>
            <strong>
              {c?.treatment.no_deposit_notified_family
                ? `Told in ${c.treatment.family_notice_language ?? c.patient.family_language}: no deposit ✓`
                : "Pending"}
            </strong>
          </div>
          <div className="kv-row">
            <span style={{ color: "var(--muted)" }}>Doctor Handoff</span>
            <strong>
              <Stethoscope size={13} style={{ verticalAlign: "middle", marginRight: 4 }} />
              {c?.treatment.handed_off_to_doctor ? c.treatment.doctor_name ?? "Handed off ✓" : "Pending"}
            </strong>
          </div>
        </div>

        {/* Deterministic ₹1.5L / 7-day Limit Tracker */}
        <div className="card">
          <div className="card-title">
            <h3>
              <Wallet size={15} style={{ verticalAlign: "middle", marginRight: 6 }} />
              PM-RAHAT Limit &amp; Day-7 Tracker
            </h3>
            <span className="pill green">Code-computed</span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.86rem", marginBottom: 6 }}>
            <strong>
              ₹{(cov?.spend_inr ?? 0).toLocaleString("en-IN")} of ₹
              {(cov?.cap_inr ?? 150000).toLocaleString("en-IN")}
            </strong>
            <span>Day {cov?.day_of_treatment ?? 1} of 7</span>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${cov?.utilization_pct ?? 0}%` }} />
          </div>
          {cov?.handover_recommended && (
            <div className="confirm-banner" style={{ marginTop: 10 }}>
              <div style={{ fontSize: "0.82rem", fontWeight: 600 }}>
                <ShieldAlert size={14} style={{ verticalAlign: "middle", marginRight: 5 }} />
                Handover Recommended: {cov.handover_target}
              </div>
              {cov.alerts.map((al) => (
                <div key={al} style={{ fontSize: "0.78rem" }}>
                  {al}
                </div>
              ))}
            </div>
          )}

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 12 }}>
            <button
              className="btn sm"
              onClick={() => handleAdvanceClock({ police_hours_elapsed: 45 })}
            >
              Demo: Fast-forward Police 45h
            </button>
            <button
              className="btn sm"
              onClick={() => handleAdvanceClock({ treatment_days_elapsed: 5.5, add_spend_inr: 115000 })}
            >
              Demo: Day 6 + ₹1.15L Spend
            </button>
            {busyMsg && <span style={{ fontSize: "0.75rem", color: "var(--muted)" }}>{busyMsg}</span>}
          </div>
        </div>

        {/* Claim Pack & Family Compensation */}
        <div className="card">
          <div className="card-title">
            <h3>
              <FileCheck2 size={15} style={{ verticalAlign: "middle", marginRight: 6 }} />
              SHA Claim Pack &amp; Compensation
            </h3>
            <span className={`pill ${claimElig?.eligible ? "green" : "amber"}`}>
              {c?.claim.status === "settled"
                ? `Settled ₹${c.claim.approved_inr.toLocaleString("en-IN")}`
                : claimElig?.eligible
                  ? "Ready to Submit"
                  : "Checklist Pending"}
            </span>
          </div>
          {claimElig && !claimElig.eligible && (
            <ul style={{ margin: "0 0 10px", paddingLeft: 18, fontSize: "0.8rem", color: "#fcd34d" }}>
              {claimElig.missing_requirements.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          )}
          {compRoutes.map((r) => (
            <div key={r.route_type} style={{ fontSize: "0.8rem", color: "var(--muted)" }}>
              <strong>{r.route_type.toUpperCase()}:</strong> {r.description}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
