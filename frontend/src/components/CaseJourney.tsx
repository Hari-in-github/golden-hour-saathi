import { AlertTriangle, Check } from "lucide-react";
import { MilestoneIcon } from "./Logo";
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
        <div className="journey-meta">
          {detail?.case.patient.crash_location && (
            <span className="milestone">
              <MilestoneIcon />
              {detail.case.patient.crash_location}
            </span>
          )}
          <span className="tag">Government systems simulated (TMS 2.0 · eDAR · SHA)</span>
        </div>
      </div>
      <ol className="journey-steps">
        {steps.map((s, i) => (
          <li key={s.id}>
            <button
              className={`journey-step ${s.state} ${active === s.id ? "current" : ""}`}
              onClick={() => onSelect(s.id)}
              aria-current={active === s.id ? "step" : undefined}
            >
              <span className="journey-icon" aria-hidden="true">
                {s.state === "done" ? <Check size={15} strokeWidth={3} /> : s.state === "problem" ? <AlertTriangle size={14} /> : <span>{i + 1}</span>}
              </span>
              <span className="journey-text">
                <span className="journey-title">
                  {s.title}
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
