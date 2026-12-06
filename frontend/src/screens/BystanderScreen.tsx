import { useState } from "react";
import { AlertTriangle, Hospital, Mic, MicOff, PhoneCall, ShieldCheck, VolumeX } from "lucide-react";
import { useVoiceSession } from "../audio/useVoiceSession";
import { VoiceModeBadge } from "../components/VoiceModeBadge";
import type { AccidentCase, CaseDetailResponse, LanguageCode } from "../types";

interface Props {
  caseDetail: CaseDetailResponse | null;
  onCaseUpdated: (updated: AccidentCase) => void;
  onNewCrashCall: () => void;
}

const QUICK_PHRASES: { label: string; lang: LanguageCode; text: string }[] = [
  {
    label: "Hinglish: Bleeding crash",
    lang: "hi-en",
    text: "Highway pe accident hua hai, aadmi behosh hai aur khoon bahut beh raha hai!",
  },
  {
    label: "Barge-in: Police fear",
    lang: "hi-en",
    text: "Ruko, police case mein hum phas toh nahi jayenge?",
  },
  {
    label: "Tamil: Crash & breathing",
    lang: "ta",
    text: "நெடுஞ்சாலையில் விபத்து நடந்துள்ளது, இரத்தம் அதிகமாக வருகிறது!",
  },
];

export function BystanderScreen({ caseDetail, onCaseUpdated, onNewCrashCall }: Props) {
  const caseId = caseDetail?.case.case_id ?? "CASE-TX-0098";
  const [lang, setLang] = useState<LanguageCode>("hi-en");
  const [textInput, setTextInput] = useState("");

  const {
    mode,
    modeDetail,
    micActive,
    speaking,
    lastLatencyMs,
    transcripts,
    lastHandoff,
    sendText,
    bargeIn,
    toggleMic,
  } = useVoiceSession("bystander", caseId, onCaseUpdated);

  const c = caseDetail?.case;
  const hospital = c?.hospital;

  const handleSend = () => {
    if (!textInput.trim()) return;
    sendText(textInput.trim(), lang);
    setTextInput("");
  };

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-title">
          <div>
            <h2>Bystander Voice Line (Crash Site)</h2>
            <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
              Case {caseId} · Native voice-to-voice + barge-in
            </span>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className={`pill ${lastLatencyMs !== null && lastLatencyMs < 1000 ? "green" : "amber"}`}>
              {lastLatencyMs !== null ? `${(lastLatencyMs / 1000).toFixed(2)} s` : "< 1.0 s target"}
            </span>
            <VoiceModeBadge mode={mode} detail={modeDetail} />
          </div>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
          <select
            className="select"
            value={lang}
            onChange={(e) => setLang(e.target.value as LanguageCode)}
            aria-label="Caller language"
          >
            <option value="hi-en">Hinglish</option>
            <option value="hi">Hindi (हिन्दी)</option>
            <option value="ta">Tamil (தமிழ்)</option>
            <option value="bho">Bhojpuri (भोजपुरी)</option>
            <option value="en">English</option>
          </select>

          <button
            className={`btn ${micActive ? "danger" : "primary"}`}
            onClick={() => toggleMic(QUICK_PHRASES[0].text)}
          >
            {micActive ? <MicOff size={16} /> : <Mic size={16} />}
            {micActive ? "Stop mic" : "Speak (live mic)"}
          </button>

          <button className="btn danger" onClick={bargeIn} disabled={!speaking && transcripts.length === 0}>
            <VolumeX size={16} /> Barge-in Interrupt
          </button>

          <button className="btn" onClick={onNewCrashCall}>
            + Fresh Crash Call
          </button>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 12 }}>
          {QUICK_PHRASES.map((p) => (
            <button
              key={p.label}
              className="btn sm"
              onClick={() => sendText(p.text, p.lang)}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="transcript-box">
          {transcripts.length === 0 && (
            <div style={{ color: "var(--muted)", fontSize: "0.85rem", margin: "auto", textAlign: "center" }}>
              Tap a quick roadside phrase or speak into the mic. The agent responds in the caller&apos;s
              language, guides non-diagnostic first aid, explains Good Samaritan immunity, and alerts 112.
            </div>
          )}
          {transcripts.map((item) => (
            <div key={item.id} className={`bubble ${item.speaker}`}>
              <div style={{ fontSize: "0.72rem", color: "var(--muted)", marginBottom: 3 }}>
                {item.speaker === "user" ? "Caller" : item.speaker === "agent" ? "Saathi Agent" : "System"}
                {item.language ? ` · ${item.language}` : ""}
                {item.latencyMs ? ` · ${item.latencyMs} ms` : ""}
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

        <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
          <input
            className="input"
            style={{ flex: 1 }}
            placeholder="Speak or type as bystander (Hindi / Tamil / Hinglish)..."
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSend()}
          />
          <button className="btn primary" onClick={handleSend}>
            Send
          </button>
        </div>

        {lastHandoff && (
          <div style={{ marginTop: 10 }} className="pill blue">
            {lastHandoff}
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <div className="card">
          <div className="card-title">
            <h3>112 Dispatch &amp; Nearest PM-RAHAT Hospital</h3>
            <span className={`pill ${c?.emergency_112_connected ? "green" : "amber"}`}>
              <PhoneCall size={13} /> {c?.emergency_112_connected ? "Connected to 112" : "Ready to Connect"}
            </span>
          </div>
          {hospital ? (
            <>
              <div className="kv-row">
                <span style={{ color: "var(--muted)" }}>Hospital</span>
                <strong>
                  <Hospital size={14} style={{ verticalAlign: "middle", marginRight: 4 }} />
                  {hospital.name}
                </strong>
              </div>
              <div className="kv-row">
                <span style={{ color: "var(--muted)" }}>ETA / Distance</span>
                <strong>
                  {hospital.eta_minutes ?? 6} min ({hospital.distance_km ?? 2.8} km)
                </strong>
              </div>
              <div className="kv-row">
                <span style={{ color: "var(--muted)" }}>Trauma &amp; Scheme</span>
                <span className="pill green">PM-RAHAT Designated · {hospital.trauma_level}</span>
              </div>
              <div className="kv-row">
                <span style={{ color: "var(--muted)" }}>Pre-Alert Status</span>
                <strong>{hospital.pre_alerted_at ? "Pre-alerted ✓" : "Pending"}</strong>
              </div>
            </>
          ) : (
            <div style={{ color: "var(--muted)", fontSize: "0.85rem" }}>
              Trigger a bystander call to locate and pre-alert the nearest PM-RAHAT hospital.
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <h3>Good Samaritan Protection (MV Act §134A)</h3>
            <span className="pill green">
              <ShieldCheck size={13} /> ₹25,000 Award Eligible
            </span>
          </div>
          <p style={{ fontSize: "0.84rem", color: "var(--muted)", margin: "0 0 8px" }}>
            No police detention, no forced witness appearance, and zero hospital deposit demanded from
            bystanders helping within the golden hour.
          </p>
          <span className="citation-tag">MV Act §134A &amp; MoRTH Good Samaritan Rules 2020</span>
        </div>

        <div className="card">
          <div className="card-title">
            <h3>Safety Guardrail</h3>
            <span className="pill amber">
              <AlertTriangle size={13} /> Non-Diagnostic Only
            </span>
          </div>
          <p style={{ fontSize: "0.84rem", color: "var(--muted)", margin: 0 }}>
            First-aid instructions strictly follow MoHFW/Red Cross approved bystander protocols alongside
            112 dispatch. Doctors always make clinical decisions.
          </p>
        </div>
      </div>
    </div>
  );
}
