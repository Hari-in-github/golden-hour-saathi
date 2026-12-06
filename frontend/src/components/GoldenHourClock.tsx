import { useEffect, useState } from "react";

const GOLDEN_MIN = 60;

/** The time now, refreshed every `ms` milliseconds. */
export function useNow(ms = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), ms);
    return () => window.clearInterval(t);
  }, [ms]);
  return now;
}

function spoken(minutes: number): string {
  if (minutes < 60) return `${Math.floor(minutes)} min`;
  const h = Math.floor(minutes / 60);
  if (h >= 48) return `${Math.floor(h / 24)} days`;
  return `${h} h ${Math.floor(minutes % 60)} min`;
}

/** The golden hour, counted from the crash: running until the patient is admitted, then fixed at the minute they arrived. */
export function GoldenHourClock({ crashTime, admittedAt }: { crashTime?: string; admittedAt?: string | null }) {
  const now = useNow(1000);
  if (!crashTime) return null;
  const crash = new Date(crashTime).getTime();
  const admitted = admittedAt ? new Date(admittedAt).getTime() : null;
  const elapsedMin = Math.max(0, ((admitted ?? now) - crash) / 60000);
  const inHour = elapsedMin <= GOLDEN_MIN;
  const tone = admitted ? (inHour ? "safe" : "late") : elapsedMin < 40 ? "running" : inHour ? "closing" : "late";
  const frac = Math.min(1, elapsedMin / GOLDEN_MIN);
  const r = 17;
  const circ = 2 * Math.PI * r;

  let big: string;
  let small: string;
  if (admitted) {
    big = `Minute ${Math.max(1, Math.round(elapsedMin))}`;
    small = inHour ? "In hospital within the golden hour" : "In hospital after the golden hour";
  } else if (elapsedMin < GOLDEN_MIN) {
    const s = Math.floor((elapsedMin * 60) % 60);
    big = `${Math.floor(elapsedMin)}:${String(s).padStart(2, "0")}`;
    small = `since the crash · ${Math.ceil(GOLDEN_MIN - elapsedMin)} min of the golden hour left`;
  } else {
    big = spoken(elapsedMin);
    small = "since the crash · golden hour passed, every minute still counts";
  }

  return (
    <div className={`gh-clock ${tone}`} role="timer" aria-label={`Golden hour: ${big}, ${small}`}>
      <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true">
        <circle cx="22" cy="22" r={r} className="gh-track" />
        <circle
          cx="22"
          cy="22"
          r={r}
          className="gh-fill"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - frac)}
          transform="rotate(-90 22 22)"
        />
      </svg>
      <div className="gh-text">
        <span className="gh-label">Golden hour</span>
        <strong>{big}</strong>
        <span className="gh-sub">{small}</span>
      </div>
    </div>
  );
}
