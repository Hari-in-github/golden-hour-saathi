import { useEffect, useRef, useState } from "react";
import { ArrowRightLeft, CheckCircle2, HeartHandshake, Mic, MicOff, PhoneOutgoing, Send, Stethoscope, Wallet } from "lucide-react";
import { api } from "../api";
import { useVoiceSession } from "../audio/useVoiceSession";
import { CallStrip } from "../components/CallStrip";
import { CaseStatusPanel } from "../components/CaseStatusPanel";
import { actionLabel, languageName } from "../components/caseStatus";
import { ReplySource } from "../components/ReplySource";
import { SystemLine } from "../components/SystemLine";
import { VoiceModeBadge } from "../components/VoiceModeBadge";
import type { AccidentCase, CaseDetailResponse, RoleAgent } from "../types";

type StaffRole = Extract<RoleAgent, "desk_copilot" | "police_caller" | "claim_billing" | "family_support">;

// Who is speaking to the agent on each staff screen.
const SPEAKER: Record<StaffRole, string> = {
  desk_copilot: "Staff",
  police_caller: "Officer",
  claim_billing: "Billing",
  family_support: "Family",
};

function calleeFor(role: StaffRole, detail: CaseDetailResponse | null): string {
  const c = detail?.case;
  if (role === "police_caller") {
    const who = [c?.police.officer_name ?? c?.police.assigned_officer, c?.police.station_name].filter(Boolean).join(" · ");
    return who ? `Signed in to eDAR: ${who}` : "The station officer, signed in to eDAR";
  }
  if (role === "claim_billing") {
    return "Hospital billing desk (TMS 2.0)";
  }
  if (role === "family_support") {
    const fam = c?.treatment.family_notice_language ?? c?.patient.family_language;
    return fam ? `The family in ${languageName(fam)}, and the helper` : "The patient's family, and the helper";
  }
  return "Emergency desk, hands-free";
}

const ROLE_COPY: Record<StaffRole, { title: string; who: string; intro: string; icon: React.ReactNode; prompts: { label: string; text: string }[] }> = {
  desk_copilot: {
    title: "Hospital emergency desk",
    who: "Used by: emergency staff, while the patient is being treated",
    intro:
      "Speak the patient's details hands-free. The agent opens the PM-RAHAT case, sends the police request and tells the family about free treatment, each only after you say “haan”.",
    icon: <Stethoscope size={18} />,
    prompts: [
      {
        label: "Unidentified patient, life-threatening",
        text: "Ek anjaan patient aaya hai, behosh, koi ID nahi. Lagbhag 30 saal ka aadmi, NH-44 bike accident, sir mein chot. Dr. Rao ne life-threatening declare kiya hai. PM-RAHAT case khol do. Family Tamil bolti hai.",
      },
      { label: "Check cover left", text: "Kitna cover bacha hai aur kitne din?" },
      { label: "Record ICU spend", text: "Add ₹45,000 ICU and surgery spend." },
      { label: "Discharge & final bill", text: "Patient is ready for discharge. Finalize discharge and bill for ₹68,400." },
      { label: "Hand off to doctor", text: "Patient ko Dr. Ananya Rao ko hand off kar do." },
    ],
  },
  police_caller: {
    title: "Officer's eDAR assistant",
    who: "Used by: the station officer, signed in to eDAR",
    intro:
      "TMS 2.0 sent the hospital's request to the station on eDAR. The officer asks anything about the case and decides: accept, reject, or send it to another district. The assistant reads the decision back and records it only after the officer's “haan”. It never suggests a decision.",
    icon: <PhoneOutgoing size={18} />,
    prompts: [
      { label: "Case details?", text: "Is case mein accident kab aur kahan hua, aur patient ko kya chot hai?" },
      { label: "Time left?", text: "Is case par decision ke liye kitna time bacha hai?" },
      { label: "Accept", text: "Maine verify kar liya, yeh road accident hi hai. Accept kar do." },
      {
        label: "Accept + identify & hit-and-run",
        text: "Verify kar liya: patient ka naam Ramesh Kumar hai, hit-and-run case hai, aur helper ko police certificate de do. Accept kar do.",
      },
      { label: "Another district", text: "Yeh jagah hamare district mein nahi aati, Barabanki ki hai. Wahan bhej do." },
      { label: "Reject", text: "Yeh road accident nahi tha, ghar par girne se chot lagi hai. Reject kar do." },
    ],
  },
  claim_billing: {
    title: "Hospital claim & billing",
    who: "Used by: hospital billing, after discharge",
    intro:
      "Checks the discharge summary, itemized bill, and scheme rules before hospital billing submits the PM-RAHAT claim on TMS 2.0 (only after billing says “haan”).",
    icon: <Wallet size={18} />,
    prompts: [
      { label: "Generate dummy discharge", text: "Generate a dummy discharge and final summary for this case." },
      { label: "Is the claim ready?", text: "Is the PM-RAHAT claim pack ready to submit?" },
      { label: "Submit the claim", text: "Claim pack check karke TMS par submit kar do." },
      { label: "Check treatment cap", text: "How much of the ₹1.5 lakh limit is used?" },
    ],
  },
  family_support: {
    title: "Family status & Rah-Veer",
    who: "Used by: the patient's family (in their language) & Good Samaritan helper",
    intro:
      "Shares the current status of all case details (hospital, treatment cover, police eDAR, claim) in the family's language, updates the patient's name and personal details after “haan”, explains separate compensation (Hit-and-Run ₹2L/₹50k or MACT), and records a consented helper for the ₹25,000 Rah-Veer award.",
    icon: <HeartHandshake size={18} />,
    prompts: [
      { label: "Current case status", text: "Please give the family the current status of all details in this case." },
      { label: "Update patient details", text: "Patient ka naam Ramesh Kumar hai, age 34, male, family phone +91-9876543210 — update kar do." },
      { label: "Family compensation", text: "Family ko kya compensation mil sakta hai?" },
      { label: "Is ₹1.5 lakh paid to us?", text: "Kya 1.5 lakh rupaye family ke account mein aayenge?" },
      { label: "Hit-and-run documents", text: "Hit-and-run compensation ke liye kaunse documents chahiye?" },
      { label: "Nominate Rah-Veer", text: "Helper agrees to share details for the Rah-Veer 25,000 reward." },
    ],
  },
};

export function DeskCopilotScreen({
  role,
  caseDetail,
  onRefreshCase,
  onCaseUpdated,
  onResetDemo,
}: {
  role: StaffRole;
  caseDetail: CaseDetailResponse | null;
  onRefreshCase: (caseId: string) => Promise<void>;
  onCaseUpdated?: (c: AccidentCase) => void;
  onResetDemo?: () => void;
}) {
  const caseId = caseDetail?.case.case_id ?? "CASE-TX-0098";
  const copy = ROLE_COPY[role];
  const [textInput, setTextInput] = useState("");
  const transcriptRef = useRef<HTMLDivElement>(null);

  const { mode, modeDetail, micActive, speaking, level, lastLatencyMs, toggleMic, transcripts, pendingAction, lastHandoff, sendText, confirmPending } =
    useVoiceSession(role, caseId, onCaseUpdated);

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" });
  }, [transcripts]);

  const inputDisabled = mode === "error";

  const send = (text: string) => {
    if (!text.trim() || inputDisabled) return;
    sendText(text.trim());
    setTextInput("");
  };

  const handleConfirm = (actionId?: string) => {
    // One confirmation path: the voice session executes it and tells the agent.
    confirmPending(actionId);
    window.setTimeout(() => void onRefreshCase(caseId), 800);
  };

  const handleSettleClaim = async () => {
    await api.settleClaim(caseId);
    await onRefreshCase(caseId);
  };

  const handleGenerateDummyDischarge = async () => {
    await api.generateDummyDischarge(caseId);
    await onRefreshCase(caseId);
  };

  const handleMarkAdmitted = async () => {
    await api.markAdmitted(caseId);
    await onRefreshCase(caseId);
  };

  const handleAdvanceClock = async (payload: { police_hours_elapsed?: number; treatment_days_elapsed?: number; add_spend_inr?: number }) => {
    await api.advanceClock(caseId, payload);
    await onRefreshCase(caseId);
  };

  const log = caseDetail?.case.audit_log ?? [];
  const c = caseDetail?.case;
  const handoffNotice =
    lastHandoff ??
    (role === "desk_copilot" && caseDetail?.police_status === "confirmed"
      ? `Police accepted eDAR (${c?.police.edar_id ?? caseId}) — full PM-RAHAT cover unlocked and claim unblocked.`
      : role === "claim_billing" && c?.treatment.discharge_ready
        ? `Hospital desk finalized discharge & bill (₹${(c.claim.claimed_inr || c.treatment.spend_inr).toLocaleString("en-IN")}) — ready to check and submit SHA claim.`
        : role === "claim_billing" && caseDetail?.police_status === "confirmed"
          ? `Police accepted eDAR (${c?.police.edar_id ?? caseId}) — awaiting hospital discharge & final bill.`
          : role === "family_support" && c?.claim.status === "submitted"
            ? `Hospital claim (${c.claim.claim_id}) submitted to SHA — guide the family on compensation & Rah-Veer.`
            : null);

  return (
    <div className="workspace">
      <div className="panel-stack">
        <div className="card agent-card">
          <div className="agent-head">
            <div className="agent-icon">{copy.icon}</div>
            <div>
              <h2>{copy.title}</h2>
              <div className="muted small">{copy.who}</div>
            </div>
            <div className="agent-badges">
              <VoiceModeBadge mode={mode} detail={modeDetail} />
            </div>
          </div>
          <p className="intro">{copy.intro}</p>

          {handoffNotice && (
            <div className="handoff-banner" role="status">
              <ArrowRightLeft size={15} />
              <span>{handoffNotice}</span>
            </div>
          )}

          <CallStrip
            mode={mode}
            micActive={micActive}
            speaking={speaking}
            level={level}
            transcripts={transcripts}
            latencyMs={lastLatencyMs}
            callee={calleeFor(role, caseDetail)}
          />

          <button className={`mic-btn ${micActive ? "live" : ""}`} onClick={() => toggleMic()} disabled={mode !== "gemini_live" && !micActive}>
            {micActive ? <MicOff size={20} /> : <Mic size={20} />}
            {micActive ? "Listening… tap to stop" : "Tap to speak"}
          </button>

          <div className="prompt-row" aria-label="Example lines">
            <span className="prompt-label">Try a line:</span>
            {copy.prompts.map((p) => (
              <button key={p.label} className="chip" onClick={() => send(p.text)} title={p.text} disabled={inputDisabled}>
                {p.label}
              </button>
            ))}
          </div>

          <div className={`transcript-box ${transcripts.length === 0 ? "is-empty" : ""}`} ref={transcriptRef}>
            {transcripts.length === 0 && <div className="empty">Live captions of the call appear here.</div>}
            {transcripts.map((item) =>
              item.speaker === "system" ? (
                <SystemLine key={item.id} item={item} />
              ) : (
                <div key={item.id} className={`bubble ${item.speaker}`}>
                  <div className="bubble-meta">
                    {item.speaker === "user" ? SPEAKER[role] : "Agent"}
                    {item.speaker === "agent" && item.latencyMs ? ` · ${(item.latencyMs / 1000).toFixed(1)} s` : ""}
                  </div>
                  <div>{item.text}</div>
                  {item.speaker === "agent" && <ReplySource sources={item.sources} />}
                </div>
              )
            )}
          </div>

          {pendingAction && (
            <div className="confirm-banner">
              <div className="confirm-title">Waiting for confirmation: nothing has happened yet</div>
              <div>{pendingAction.readback_text}</div>
              <div className="confirm-actions">
                <button className="btn success" onClick={() => handleConfirm(pendingAction.action_id)}>
                  <CheckCircle2 size={15} /> Confirm (&ldquo;haan&rdquo;)
                </button>
                <span className="muted small">or say &ldquo;haan, kar do&rdquo;</span>
              </div>
            </div>
          )}

          <div className="input-row">
            <input
              className="input"
              placeholder={inputDisabled ? "Voice session unavailable — check server mode" : "Or type here…"}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && send(textInput)}
              disabled={inputDisabled}
              aria-label="Type a message to the agent"
            />
            <button className="btn primary" onClick={() => send(textInput)} disabled={inputDisabled} aria-label="Send">
              <Send size={15} />
            </button>
          </div>
        </div>

        <div className="card">
          <div className="section-head">
            Case log <span className="pill">{log.length} {log.length === 1 ? "step" : "steps"}</span>
          </div>
          <div className="audit-list">
            {log
              .slice()
              .reverse()
              .map((evt) => (
                <div key={evt.event_id} className="audit-item">
                  <div className="audit-top">
                    <span className="audit-time">{new Date(evt.timestamp).toLocaleTimeString()}</span>
                    <strong>{actionLabel(evt.action)}</strong>
                    {evt.action.startsWith("readback_requested") ? (
                      <span className="pill amber">Read back</span>
                    ) : (
                      <span className="pill green">{evt.confirmed_by_human ? "Confirmed" : "Done"}</span>
                    )}
                  </div>
                  <div className="muted">{evt.detail}</div>
                </div>
              ))}
          </div>
        </div>
      </div>

      <CaseStatusPanel
        detail={caseDetail}
        role={role}
        onAdvanceClock={handleAdvanceClock}
        onMarkAdmitted={role === "desk_copilot" ? handleMarkAdmitted : undefined}
        onGenerateDummyDischarge={
          role === "desk_copilot" || role === "claim_billing" ? handleGenerateDummyDischarge : undefined
        }
        onSettleClaim={handleSettleClaim}
        onResetDemo={onResetDemo}
      />
    </div>
  );
}
