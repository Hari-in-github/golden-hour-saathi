import { AlertTriangle, CheckCircle2, Circle, CircleDot } from "lucide-react";
import type { CaseDetailResponse } from "../types";
import { journeySteps, patientLabel } from "./caseStatus";

export type JourneyTab = "bystander" | "desk" | "police" | "claim";

/** The one accident case, stage by stage. Every role works on this same case. */
export function CaseJourney({
  detail,
  active,
  onSelect,
}: {
  detail: CaseDetailResponse | null;
  active: string;
  onSelect: (tab: JourneyTab) => void;
}) {
  const steps = journeySteps(detail);
  return (
    <section className="journey" aria-label="Case journey">
      <div className="journey-head">
        <div>
          <div className="eyebrow">One accident · one shared case</div>
          <strong>{detail?.case.case_id ?? "…"}</strong>
          <span className="journey-patient">{patientLabel(detail)}</span>
        </div>
        <span className="tag">Government systems simulated (TMS 2.0 · eDAR · SHA)</span>
      </div>
      <ol className="journey-steps">
        {steps.map((s, i) => (
          <li key={s.id}>
            <button
              className={`journey-step ${s.state} ${active === s.id ? "current" : ""}`}
              onClick={() => onSelect(s.id)}
              aria-current={active === s.id ? "step" : undefined}
            >
              <span className="journey-icon">
                {s.state === "done" ? (
                  <CheckCircle2 size={18} />
                ) : s.state === "problem" ? (
                  <AlertTriangle size={18} />
                ) : s.state === "active" ? (
                  <CircleDot size={18} />
                ) : (
                  <Circle size={18} />
                )}
              </span>
              <span className="journey-text">
                <span className="journey-title">
                  {i + 1}. {s.title}
                </span>
                <span className="journey-note">{s.note}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
