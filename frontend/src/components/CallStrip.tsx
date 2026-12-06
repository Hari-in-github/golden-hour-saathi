import type { VoiceMode } from "../audio/useVoiceSession";
import type { TranscriptItem } from "../types";

// Only a script tells us the language for certain; Latin text (English, Hinglish) is not named.
const SCRIPTS: [RegExp, string][] = [
  [/[஀-௿]/, "Tamil"],
  [/[ऀ-ॿ]/, "Hindi"],
  [/[ঀ-৿]/, "Bengali"],
  [/[ఀ-౿]/, "Telugu"],
  [/[ಀ-೿]/, "Kannada"],
  [/[ഀ-ൿ]/, "Malayalam"],
  [/[઀-૿]/, "Gujarati"],
  [/[਀-੿]/, "Punjabi"],
];

export function heardLanguage(items: TranscriptItem[]): string | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const it = items[i];
    if (it.speaker !== "user") continue;
    for (const [re, name] of SCRIPTS) if (re.test(it.text)) return name;
    return null;
  }
  return null;
}

/** What the call is doing right now: who is talking, how loud, in which language, how fast the agent answers. */
export function CallStrip({
  mode,
  micActive,
  speaking,
  level,
  transcripts,
  latencyMs,
  callee,
}: {
  mode: VoiceMode;
  micActive: boolean;
  speaking: boolean;
  level: number;
  transcripts: TranscriptItem[];
  latencyMs: number | null;
  callee?: string;
}) {
  const state =
    mode === "connecting"
      ? { key: "idle", text: "Connecting the voice agent…" }
      : mode === "reconnecting"
        ? { key: "idle", text: "Reconnecting the voice agent…" }
      : mode !== "gemini_live"
        ? { key: "down", text: "Voice agent unavailable" }
        : speaking
          ? { key: "speaking", text: "Agent speaking" }
          : micActive
            ? { key: "listening", text: "Listening" }
            : { key: "ready", text: "Ready: tap to speak" };
  const lang = heardLanguage(transcripts);
  const bars = [0.55, 0.85, 1, 0.75, 0.5];

  return (
    <div className={`call-strip ${state.key}`} aria-live="polite">
      <span className="call-dot" aria-hidden="true" />
      <div className="call-state">
        <strong>{state.text}</strong>
        {callee && <span className="call-callee">{callee}</span>}
      </div>
      <div className="call-bars" aria-hidden="true">
        {bars.map((b, i) => (
          <span
            key={i}
            style={state.key === "listening" ? { transform: `scaleY(${Math.max(0.15, Math.min(1, level * b * 1.6))})` } : undefined}
          />
        ))}
      </div>
      <div className="call-meta">
        {lang && <span className="pill blue">Heard: {lang}</span>}
        {latencyMs !== null && (
          <span className={`pill ${latencyMs < 2000 ? "green" : "amber"}`}>Replied in {(latencyMs / 1000).toFixed(1)} s</span>
        )}
      </div>
    </div>
  );
}
