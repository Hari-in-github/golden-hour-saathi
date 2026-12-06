import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Ambulance, CheckCircle2, Hospital, Mic, MicOff, Phone, Send, ShieldCheck } from "lucide-react";
import { useVoiceSession } from "../audio/useVoiceSession";
import { CallStrip } from "../components/CallStrip";
import { useNow } from "../components/GoldenHourClock";
import { ReplySource } from "../components/ReplySource";
import { SystemLine } from "../components/SystemLine";
import { VoiceModeBadge } from "../components/VoiceModeBadge";
import type { AccidentCase, CaseDetailResponse, LanguageCode } from "../types";

interface Props {
  caseDetail: CaseDetailResponse | null;
  onCaseUpdated: (updated: AccidentCase) => void;
}

const EXAMPLES: { label: string; lang: LanguageCode; text: string }[] = [
  { label: "Hindi: unconscious, bleeding", lang: "hi-en", text: "Highway pe accident hua hai, Lucknow NH-44 par. Aadmi behosh hai aur sir se khoon beh raha hai!" },
  { label: "Afraid of police", lang: "hi-en", text: "Ruko, police case mein hum phas toh nahi jayenge? Hospital paise to nahi maangega?" },
  { label: "Tamil caller", lang: "ta", text: "நெடுஞ்சாலையில் விபத்து நடந்துள்ளது, இரத்தம் அதிகமாக வருகிறது!" },
];

function CallTimer() {
  const start = useRef(Date.now());
  const now = useNow(1000);
  const s = Math.max(0, Math.floor((now - start.current) / 1000));
  return <span className="call-timer">{`${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`}</span>;
}

/** The roadside helpline as the caller has it: a phone call, the mic first, everything else after. */
export function BystanderScreen({ caseDetail, onCaseUpdated }: Props) {
  const caseId = caseDetail?.case.case_id ?? "CASE-TX-0098";
  const [textInput, setTextInput] = useState("");
  const transcriptRef = useRef<HTMLDivElement>(null);
  const { mode, modeDetail, micActive, speaking, level, lastLatencyMs, transcripts, pendingAction, sendText, confirmPending, toggleMic } = useVoiceSession(
    "bystander",
    caseId,
    onCaseUpdated
  );

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" });
  }, [transcripts]);

  const c = caseDetail?.case;
  const hospital = c?.hospital;
  const inputDisabled = mode === "error";

  const send = (text: string, lang?: LanguageCode) => {
    if (!text.trim() || inputDisabled) return;
    sendText(text.trim(), lang);
    setTextInput("");
  };

  return (
    <div className="workspace roadside">
      <div className="phone device">
        <div className="call-header">
          <span className="call-avatar" aria-hidden="true">
            <Phone size={16} />
          </span>
          <div className="call-who">
            <strong>Golden Hour helpline</strong>
            <span>
              Roadside call · <CallTimer />
            </span>
          </div>
          <VoiceModeBadge mode={mode} detail={modeDetail} />
        </div>

        <div className="phone-body">
          <button className={`mic-btn big ${micActive ? "live" : ""}`} onClick={() => toggleMic()} disabled={mode !== "gemini_live" && !micActive}>
            {micActive ? <MicOff size={24} /> : <Mic size={24} />}
            {micActive ? "Listening… tap to stop" : "Tap to speak"}
          </button>
          <div className="center small muted">Speak in any language. Interrupt any time: the agent stops and listens.</div>

          <CallStrip mode={mode} micActive={micActive} speaking={speaking} level={level} transcripts={transcripts} latencyMs={lastLatencyMs} />

          <div className={`transcript-box phone-transcript ${transcripts.length === 0 ? "is-empty" : ""}`} ref={transcriptRef}>
            {transcripts.length === 0 && <div className="empty">Live captions of the call appear here.</div>}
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
                  {item.speaker === "agent" && <ReplySource sources={item.sources} />}
                </div>
              )
            )}
          </div>

          {pendingAction && (
            <div className="confirm-banner">
              <div className="confirm-title">Before calling 112: nothing has happened yet</div>
              <div>{pendingAction.readback_text}</div>
              <div className="confirm-actions">
                <button className="btn success" onClick={() => confirmPending(pendingAction.action_id)}>
                  <CheckCircle2 size={15} /> Call 112 (&ldquo;haan&rdquo;)
                </button>
                <span className="muted small">or say &ldquo;haan&rdquo;</span>
              </div>
            </div>
          )}

          <div className="prompt-row">
            <span className="prompt-label">Try a line:</span>
            {EXAMPLES.map((p) => (
              <button key={p.label} className="chip" onClick={() => send(p.text, p.lang)} title={p.text} disabled={inputDisabled}>
                {p.label}
              </button>
            ))}
          </div>

          <div className="input-row">
            <input
              className="input"
              placeholder={inputDisabled ? "Voice session unavailable — check server mode" : "Or type as the caller…"}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && send(textInput)}
              disabled={inputDisabled}
              aria-label="Type as the caller"
            />
            <button className="btn primary" onClick={() => send(textInput)} disabled={inputDisabled} aria-label="Send">
              <Send size={15} />
            </button>
          </div>
        </div>
      </div>

      <div className="panel-stack">
        <div className={`card help-card ${c?.emergency_112_connected ? "on-way" : ""}`}>
          <div className="section-head">
            <Ambulance size={16} /> {c?.emergency_112_connected ? "Help is on the way" : "Help: not called yet"}
            <span className={`pill ${c?.emergency_112_connected ? "green" : "amber"}`}>
              {c?.emergency_112_connected ? "112 on a joint call" : "Waiting for the caller"}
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
                <span className="kv-label">Emergency desk</span>
                <span className="kv-value">{hospital.pre_alerted_at ? "Warned before arrival" : "Not warned yet"}</span>
              </div>
            </>
          ) : (
            <p className="hint">
              Once the caller says where they are, the agent reads back what it will tell 112. After the caller&rsquo;s &ldquo;haan&rdquo; it
              calls 112 with the caller on the line and warns the nearest covered hospital. <span className="sim-tag">112 simulated</span>
            </p>
          )}
          <p className="hint">Sample hospital list for the demo. 112 and doctors decide where the patient goes; scheme cover never overrides that.</p>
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
            First aid comes only from an approved protocol, always alongside 112. The agent never diagnoses; doctors make every clinical
            decision.
          </p>
        </div>
      </div>
    </div>
  );
}
