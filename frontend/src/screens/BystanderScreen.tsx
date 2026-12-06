import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Hospital, Mic, MicOff, PhoneCall, Plus, Send, ShieldCheck } from "lucide-react";
import { useVoiceSession } from "../audio/useVoiceSession";
import { SystemLine } from "../components/SystemLine";
import { VoiceModeBadge } from "../components/VoiceModeBadge";
import type { AccidentCase, CaseDetailResponse, LanguageCode } from "../types";

interface Props {
  caseDetail: CaseDetailResponse | null;
  onCaseUpdated: (updated: AccidentCase) => void;
  onNewCrashCall: () => void;
}

const EXAMPLES: { label: string; lang: LanguageCode; text: string }[] = [
  { label: "Hindi: unconscious, bleeding", lang: "hi-en", text: "Highway pe accident hua hai, Lucknow NH-44 par. Aadmi behosh hai aur sir se khoon beh raha hai!" },
  { label: "Afraid of police", lang: "hi-en", text: "Ruko, police case mein hum phas toh nahi jayenge? Hospital paise to nahi maangega?" },
  { label: "Tamil caller", lang: "ta", text: "நெடுஞ்சாலையில் விபத்து நடந்துள்ளது, இரத்தம் அதிகமாக வருகிறது!" },
];

export function BystanderScreen({ caseDetail, onCaseUpdated, onNewCrashCall }: Props) {
  const caseId = caseDetail?.case.case_id ?? "CASE-TX-0098";
  const [textInput, setTextInput] = useState("");
  const transcriptRef = useRef<HTMLDivElement>(null);
  const { mode, modeDetail, micActive, lastLatencyMs, transcripts, sendText, toggleMic } = useVoiceSession(
    "bystander",
    caseId,
    onCaseUpdated
  );

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" });
  }, [transcripts]);

  const c = caseDetail?.case;
  const hospital = c?.hospital;

  const send = (text: string, lang?: LanguageCode) => {
    if (!text.trim()) return;
    sendText(text.trim(), lang);
    setTextInput("");
  };

  return (
    <div className="workspace">
      <div className="phone">
        <div className="phone-top">
          <div>
            <div className="eyebrow">Roadside helpline call</div>
            <strong>Bystander at the crash</strong>
          </div>
          <VoiceModeBadge mode={mode} detail={modeDetail} />
        </div>
        <p className="intro">
          Anyone at the crash speaks in their own language. The agent connects 112, alerts a covered hospital, gives safe
          first aid and explains the helper's legal protection. No app or English needed.
        </p>

        <button className={`mic-btn big ${micActive ? "live" : ""}`} onClick={() => toggleMic()} disabled={mode !== "gemini_live"}>
          {micActive ? <MicOff size={24} /> : <Mic size={24} />}
          {micActive ? "Listening… tap to stop" : "Tap to speak"}
        </button>
        <div className="center small muted">
          {lastLatencyMs !== null ? `Last reply in ${(lastLatencyMs / 1000).toFixed(1)} s` : "Interrupt any time: the agent stops and listens"}
        </div>

        <div className="prompt-row">
          {EXAMPLES.map((p) => (
            <button key={p.label} className="chip" onClick={() => send(p.text, p.lang)} title={p.text}>
              {p.label}
            </button>
          ))}
        </div>

        <div className="transcript-box phone-transcript" ref={transcriptRef}>
          {transcripts.length === 0 && <div className="empty">The call transcript appears here.</div>}
          {transcripts.map((item) =>
            item.speaker === "system" ? (
              <SystemLine key={item.id} item={item} />
            ) : (
              <div key={item.id} className={`bubble ${item.speaker}`}>
                <div className="bubble-meta">
                  {item.speaker === "user" ? "Caller" : "Agent"}
                  {item.speaker === "agent" && item.latencyMs ? ` · ${(item.latencyMs / 1000).toFixed(1)} s` : ""}
                </div>
                <div>{item.text}</div>
              </div>
            )
          )}
        </div>

        <div className="input-row">
          <input
            className="input"
            placeholder="Or type as the caller…"
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && send(textInput)}
            aria-label="Type as the caller"
          />
          <button className="btn primary" onClick={() => send(textInput)} aria-label="Send">
            <Send size={15} />
          </button>
        </div>
        <button className="link-btn" onClick={onNewCrashCall}>
          <Plus size={14} /> Start a new crash case
        </button>
      </div>

      <div className="panel-stack">
        <div className="card">
          <div className="section-head">
            <PhoneCall size={15} /> 112 &amp; nearest covered hospital
            <span className={`pill ${c?.emergency_112_connected ? "green" : "amber"}`}>
              {c?.emergency_112_connected ? "112 connected" : "Not yet"}
            </span>
          </div>
          {hospital ? (
            <>
              <div className="kv-row">
                <span className="kv-label">Hospital</span>
                <span className="kv-value">
                  <Hospital size={14} /> <strong>{hospital.name}</strong>
                </span>
              </div>
              {hospital.eta_minutes != null && (
                <div className="kv-row">
                  <span className="kv-label">Distance</span>
                  <span className="kv-value">
                    {hospital.eta_minutes} min{hospital.distance_km != null ? ` · ${hospital.distance_km} km` : ""}
                  </span>
                </div>
              )}
              <div className="kv-row">
                <span className="kv-label">Scheme</span>
                <span className={`pill ${hospital.is_pm_rahat_designated ? "green" : "amber"}`}>
                  {hospital.is_pm_rahat_designated ? "PM-RAHAT designated" : "Stabilise and refer"} · {hospital.trauma_level}
                </span>
              </div>
              <div className="kv-row">
                <span className="kv-label">Pre-alert</span>
                <span className="kv-value">{hospital.pre_alerted_at ? "Sent to the emergency desk" : "Not sent"}</span>
              </div>
            </>
          ) : (
            <p className="hint">When the caller gives a location, the agent connects 112 and alerts the nearest covered hospital.</p>
          )}
          <p className="hint">
            Sample hospital list for the demo. 112 and doctors decide where the patient goes; scheme cover never overrides
            that.
          </p>
        </div>

        <div className="card">
          <div className="section-head">
            <ShieldCheck size={15} /> The helper is protected <span className="tag">MV Act §134A</span>
          </div>
          <ul className="plain-list">
            <li>No detention by police and no forced witness role.</li>
            <li>No need to give personal details.</li>
            <li>The hospital cannot ask the helper for money.</li>
            <li>₹25,000 reward for bringing a victim in the golden hour.</li>
          </ul>
        </div>

        <div className="card">
          <div className="section-head">
            <AlertTriangle size={15} /> Safe guidance only
          </div>
          <p className="hint">
            First aid comes only from an approved protocol, always alongside 112. The agent never diagnoses; doctors make
            every clinical decision.
          </p>
        </div>
      </div>
    </div>
  );
}
