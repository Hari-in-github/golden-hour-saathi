import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Plus } from "lucide-react";
import { MilestoneIcon } from "./Logo";
import { GoldenHourClock } from "./GoldenHourClock";
import type { CaseDetailResponse } from "../types";
import { journeySteps, patientLabel, type StepState } from "./caseStatus";

export type JourneyTab = "bystander" | "desk" | "police" | "claim" | "family";

/** The one accident case, stage by stage. Every role works on this same case. A stage that has just
 *  been completed by an agent lights up, so the rescue is seen moving. */
export function CaseJourney({
  detail,
  active,
  onSelect,
  onNewCrash,
}: {
  detail: CaseDetailResponse | null;
  active: string;
  onSelect: (tab: JourneyTab) => void;
  onNewCrash?: () => void;
}) {
  const steps = journeySteps(detail);
  const caseId = detail?.case.case_id;
  const stateKey = steps.map((s) => s.state).join(",");
  const seen = useRef<{ caseId?: string; states: Record<string, StepState> }>({ states: {} });
  const [fresh, setFresh] = useState<Record<string, number>>({});

  useEffect(() => {
    if (!caseId) return;
    const prev = seen.current;
    const now: Record<string, StepState> = {};
    const lit: Record<string, number> = {};
    for (const s of steps) {
      now[s.id] = s.state;
      if (prev.caseId === caseId && prev.states[s.id] && prev.states[s.id] !== "done" && s.state === "done") lit[s.id] = Date.now();
    }
    seen.current = { caseId, states: now };
    if (Object.keys(lit).length) setFresh((f) => ({ ...f, ...lit }));
  }, [caseId, stateKey]);

  return (
    <section className="journey" aria-label="Case journey">
      <div className="journey-head">
        <div className="journey-id">
          <div className="eyebrow">One accident · one shared case</div>
          <strong>{caseId ?? "…"}</strong>
          <span className="journey-patient">{patientLabel(detail)}</span>
        </div>
        <GoldenHourClock crashTime={detail?.case.crash_time} admittedAt={detail?.case.treatment.admitted_at} />
        <div className="journey-meta">
          {detail?.case.patient.crash_location && (
            <span className="milestone">
              <MilestoneIcon />
              {detail.case.patient.crash_location}
            </span>
          )}
          {onNewCrash && (
            <button className="btn sm ghost-green" onClick={onNewCrash} title="Starts a new case at the moment of the crash">
              <Plus size={14} /> New crash
            </button>
          )}
        </div>
      </div>
      <ol className="journey-steps" aria-label="The case, stage by stage: choose a stage to open its screen">
        {steps.map((s, i) => (
          <li key={s.id} className={i > 0 && steps[i - 1].state === "done" ? "seg-done" : ""}>
            <button
              key={`${s.id}-${fresh[s.id] ?? 0}`}
              className={`journey-step ${s.state} ${active === s.id ? "current" : ""} ${fresh[s.id] ? "just-done" : ""}`}
              onClick={() => onSelect(s.id)}
              aria-current={active === s.id ? "step" : undefined}
            >
              <span className="journey-icon" aria-hidden="true">
                {s.state === "done" ? <Check size={15} strokeWidth={3} /> : s.state === "problem" ? <AlertTriangle size={14} /> : <span>{i + 1}</span>}
              </span>
              <span className="journey-text">
                <span className="journey-title">{s.title}</span>
                <span className="journey-note">{s.note}</span>
              </span>
              <span className="journey-mark" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ol>
      <div className="journey-foot">Simulated for the demo: 112 · TMS 2.0 · eDAR · State Health Agency. Every step in them waits for a person's “haan”.</div>
    </section>
  );
}
