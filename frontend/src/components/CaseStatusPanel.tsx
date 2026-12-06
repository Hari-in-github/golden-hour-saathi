import { useState } from "react";
import { Clock, FileCheck2, HeartPulse, Scale, ShieldCheck, Stethoscope, UserRound, Wallet } from "lucide-react";
import type { CaseDetailResponse } from "../types";
import { POLICE_STATUS_LABEL, isIdentified, languageName, patientLabel } from "./caseStatus";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="kv-row">
      <span className="kv-label">{label}</span>
      <span className="kv-value">{children}</span>
    </div>
  );
}

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

/** The case as every role sees it: what is done, what is waiting, and who decided what. */
export function CaseStatusPanel({
  detail,
  onAdvanceClock,
}: {
  detail: CaseDetailResponse | null;
  onAdvanceClock?: (p: { police_hours_elapsed?: number; treatment_days_elapsed?: number; add_spend_inr?: number }) => void;
}) {
  const [showDemo, setShowDemo] = useState(false);
  const c = detail?.case;
  if (!c || !detail) {
    return <div className="card muted-card">Loading case…</div>;
  }
  const cov = detail.treatment_coverage;
  const clock = detail.police_clock;
  const police = POLICE_STATUS_LABEL[detail.police_status];
  const claim = detail.claim_eligibility;

  return (
    <div className="panel-stack">
      <div className="card">
        <div className="section-head">
          <UserRound size={15} /> Patient
          <span className={`pill ${isIdentified(detail) ? "green" : "amber"}`}>
            {isIdentified(detail) ? "Identified" : "Identity pending"}
          </span>
        </div>
        <Row label="Who">{patientLabel(detail)}</Row>
        <Row label="Injury">{c.patient.injury_summary || "—"}</Row>
        <Row label="Crash">{c.patient.crash_location || c.patient.highway_or_road || "—"}</Row>
        <p className="hint">Treatment never waits for identity; police or family identify the patient later.</p>
      </div>

      <div className="card">
        <div className="section-head">
          <HeartPulse size={15} /> Hospital &amp; treatment
          <span className="tag">TMS 2.0 simulated</span>
        </div>
        <Row label="PM-RAHAT case">
          {c.treatment.pm_rahat_tx_id ? <strong>{c.treatment.pm_rahat_tx_id}</strong> : <span className="muted">Not opened</span>}
        </Row>
        <Row label="Severity">
          {c.treatment.life_threatening ? (
            <span className="pill red">Life-threatening · declared by {c.treatment.life_threatening_declared_by}</span>
          ) : c.treatment.pm_rahat_tx_id ? (
            <span className="muted">Not declared life-threatening</span>
          ) : (
            <span className="muted">Hospital decides</span>
          )}
        </Row>
        <Row label="Family told">
          {c.treatment.no_deposit_notified_family ? (
            <span className="pill green">No deposit · told in {languageName(c.treatment.family_notice_language ?? c.patient.family_language)}</span>
          ) : (
            <span className="muted">Not yet</span>
          )}
        </Row>
        <Row label="Doctor">
          <Stethoscope size={13} /> {c.treatment.handed_off_to_doctor ? c.treatment.doctor_name : <span className="muted">Not handed off</span>}
        </Row>
        <div className="meter-head">
          <span>
            <Wallet size={13} /> Cover used {inr(cov.spend_inr)} of {inr(cov.cap_inr)}
          </span>
          <span>
            Day {cov.day_of_treatment} of 7
          </span>
        </div>
        <div className="progress-track">
          <div className={`progress-fill ${cov.utilization_pct > 80 ? "warn" : ""}`} style={{ width: `${cov.utilization_pct}%` }} />
        </div>
        {cov.handover_recommended && <p className="hint warn-text">Plan hand-over: {cov.handover_target}</p>}
      </div>

      <div className="card">
        <div className="section-head">
          <ShieldCheck size={15} /> Police verification
          <span className="tag">eDAR simulated</span>
        </div>
        <Row label="Status">
          <span className={`pill ${police.tone}`}>{police.text}</span>
        </Row>
        <Row label="Station">{c.police.station_name}{c.police.officer_name ? ` · ${c.police.officer_name}` : ""}</Row>
        {c.police.edar_id && (
          <Row label="Window">
            {c.police.confirmation_window_hours} h{" "}
            <span className="muted">
              ({c.treatment.life_threatening ? "life-threatening, declared by hospital" : "standard"})
            </span>
          </Row>
        )}
        {(detail.police_status === "pending" || detail.police_status === "info_requested") && (
          <Row label="Time left">
            <span className={`pill ${clock.is_near_timeout ? "red" : "amber"}`}>
              <Clock size={12} /> {clock.remaining_hours.toFixed(1)} h
            </span>
          </Row>
        )}
        {c.police.decision_reason && <Row label="Reason">{c.police.decision_reason}</Row>}
        {detail.police_status === "timed_out" && (
          <p className="hint warn-text">Cover stops, but treatment already given in the window stays reimbursable. A timeout is not a rejection.</p>
        )}
        {detail.police_status === "rejected" && (
          <p className="hint warn-text">Sent to authorised financial review. The patient is never billed automatically.</p>
        )}
        <p className="hint">The officer decides. The agent only explains the case and records the decision after a read-back.</p>
      </div>

      <div className="card">
        <div className="section-head">
          <FileCheck2 size={15} /> Hospital claim
          <span className="tag">SHA simulated</span>
        </div>
        <Row label="Status">
          <span className={`pill ${c.claim.status === "settled" ? "green" : claim.eligible ? "blue" : "amber"}`}>
            {c.claim.status === "settled" ? `Paid ${inr(c.claim.approved_inr)}` : claim.eligible ? "Ready to submit" : "Not ready"}
          </span>
        </Row>
        {!claim.eligible && claim.missing_requirements.length > 0 && (
          <ul className="checklist">
            {claim.missing_requirements.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        )}
      </div>

      <div className="card">
        <div className="section-head">
          <Scale size={15} /> Family compensation <span className="tag">separate scheme</span>
        </div>
        {detail.compensation_routes.map((r) => (
          <div key={r.route_type} className="comp-route">
            <strong>{r.route_type === "hit_and_run" ? "Hit-and-run compensation" : "Motor Accident Claims Tribunal (MACT)"}</strong>
            {r.eligible_amount_inr ? <span className="pill blue">{inr(r.eligible_amount_inr)}</span> : null}
            <div className="muted">{r.description}</div>
          </div>
        ))}
        <p className="hint">The ₹1.5 lakh is treatment cover paid to the hospital, not cash to the family. It is never added to compensation.</p>
      </div>

      {onAdvanceClock && (
        <div className="card demo-card">
          <button className="link-btn" onClick={() => setShowDemo((v) => !v)}>
            {showDemo ? "Hide" : "Show"} demo controls (simulated clock)
          </button>
          {showDemo && (
            <div className="demo-actions">
              <button className="btn sm" onClick={() => onAdvanceClock({ police_hours_elapsed: Math.max(0, c.police.confirmation_window_hours - 3) })}>
                Police clock: 3 h left
              </button>
              <button className="btn sm" onClick={() => onAdvanceClock({ police_hours_elapsed: c.police.confirmation_window_hours + 1 })}>
                Police clock: lapse it
              </button>
              <button className="btn sm" onClick={() => onAdvanceClock({ treatment_days_elapsed: 5.5, add_spend_inr: 115000 })}>
                Day 6, ₹1.15 lakh spent
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
