import type { VoiceMode } from "../audio/useVoiceSession";
import { useDetails } from "./details";

/** Shows which brain is answering. Anything other than live Gemini is shown in red. */
export function VoiceModeBadge({ mode, detail }: { mode: VoiceMode; detail?: string }) {
  const { show } = useDetails();
  if (mode === "gemini_live") {
    return (
      <span className="pill green" title={detail}>
        Gemini Live{show && detail ? ` · ${detail}` : ""}
      </span>
    );
  }
  if (mode === "connecting" || mode === "reconnecting") {
    return <span className="pill amber">{mode === "reconnecting" ? "Reconnecting…" : "Connecting…"}</span>;
  }
  return (
    <span className="pill red" title={detail}>
      {mode === "simulator" ? "SIMULATOR · not Gemini" : "Gemini unavailable"}
    </span>
  );
}
