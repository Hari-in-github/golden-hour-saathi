import { useState } from "react";
import { Award, Clock, FileCheck2, HeartPulse, Languages, PhoneCall, Scale, ShieldCheck, Sparkles, Stethoscope, UserRound, Wallet } from "lucide-react";
import type { CaseDetailResponse, RoleAgent } from "../types";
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
const ist = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) + " IST"
    : "—";

type Detail = CaseDetailResponse;
type ClockPayload = { police_hours_elapsed?: number; treatment_days_elapsed?: number; add_spend_inr?: number };

function PatientCard({ detail }: { detail: Detail }) {
  const c = detail.case;
  return (
    <div className="card">
      <div className="section-head">
        <UserRound size={15} /> Patient
        <span className={`pill ${isIdentified(detail) ? "green" : "amber"}`}>{isIdentified(detail) ? "Identified" : "Identity pending"}</span>
      </div>
      <Row label="Who">{patientLabel(detail)}</Row>
      <Row label="Injury">{c.patient.injury_summary || "—"}</Row>
      <Row label="Crash">{c.patient.crash_location || c.patient.highway_or_road || "—"}</Row>
      {c.patient.is_hit_and_run && (
        <Row label="Case type">
          <span className="pill amber">Hit-and-run</span>
        </Row>
      )}
      {c.patient.family_phone && <Row label="Family phone">{c.patient.family_phone}</Row>}
      <p className="hint">Treatment never waits for identity; police or family identify the patient later.</p>
    </div>
  );
}

function CoverMeter({ detail }: { detail: Detail }) {
  const cov = detail.treatment_coverage;
  return (
    <>
      <div className="meter-head">
        <span>
          <Wallet size={13} /> Cover used {inr(cov.spend_inr)} of {inr(cov.cap_inr)}
        </span>
        <span>Day {cov.day_of_treatment} of 7</span>
      </div>
      <div className="progress-track">
        <div className={`progress-fill ${cov.utilization_pct > 80 ? "warn" : ""}`} style={{ width: `${cov.utilization_pct}%` }} />
      </div>
      {cov.handover_recommended && <p className="hint warn-text">Plan hand-over: {cov.handover_target}</p>}
    </>
  );
}

function TreatmentCard({
  detail,
  onMarkAdmitted,
  onGenerateDummyDischarge,
}: {
  detail: Detail;
  onMarkAdmitted?: () => void;
  onGenerateDummyDischarge?: () => void;
}) {
  const c = detail.case;
  return (
    <div className="card">
      <div className="section-head">
        <HeartPulse size={15} /> Hospital &amp; treatment
        <span className="tag">TMS 2.0 simulated</span>
      </div>
      <Row label="Arrival">
        {c.treatment.admitted_at ? (
          <span className="pill green">{ist(c.treatment.admitted_at)}</span>
        ) : onMarkAdmitted ? (
          <button className="btn sm" onClick={onMarkAdmitted}>
            Mark patient arrived
          </button>
        ) : (
          <span className="muted">Not recorded yet</span>
        )}
      </Row>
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
      <Row label="Discharge">
        {c.treatment.discharge_ready ? (
          <span className="pill green">Discharged · final bill {inr(c.claim.claimed_inr || detail.treatment_coverage.spend_inr)}</span>
        ) : onGenerateDummyDischarge ? (
          <button className="btn sm" onClick={onGenerateDummyDischarge}>
            <Sparkles size={13} /> Dummy discharge &amp; bill
          </button>
        ) : (
          <span className="muted">In treatment</span>
        )}
      </Row>
      {c.good_samaritan.hospital_certificate_id && (
        <Row label="Helper cert">{c.good_samaritan.hospital_certificate_id}</Row>
      )}
      <CoverMeter detail={detail} />
    </div>
  );
}

/** The alerts eDAR sends by itself (PM-RAHAT guidelines), from the clock alone; nobody escalates by hand. */
function edarAlerts(detail: Detail): string[] {
  if (detail.police_status !== "pending" && detail.police_status !== "info_requested") return [];
  const clock = detail.police_clock;
  const alerts = ["District Collector told when the request arrived"];
  if (clock.elapsed_hours >= 24) alerts.push("senior police officer alerted after 24 h");
  if (clock.remaining_hours <= 3) alerts.push("Collector alerted again: 3 h or less left");
  return alerts;
}

function PoliceCard({ detail, compact }: { detail: Detail; compact?: boolean }) {
  const c = detail.case;
  const police = POLICE_STATUS_LABEL[detail.police_status];
  const clock = detail.police_clock;
  return (
    <div className="card">
      <div className="section-head">
        <ShieldCheck size={15} /> Police decision
        <span className="tag">eDAR simulated</span>
      </div>
      <Row label="Status">
        <span className={`pill ${police.tone}`}>{police.text}</span>
      </Row>
      {detail.police_status === "transferred" && c.police.transferred_to && (
        <Row label="Sent to">{c.police.transferred_to} district police</Row>
      )}
      {(detail.police_status === "pending" || detail.police_status === "info_requested") && (
        <Row label="Time left">
          <span className={`pill ${clock.is_near_timeout ? "red" : "amber"}`}>
            <Clock size={12} /> {clock.remaining_hours.toFixed(1)} h of {c.police.confirmation_window_hours} h
          </span>
        </Row>
      )}
      {!compact && (
        <>
          <Row label="Officer">
            {c.police.officer_name ?? c.police.assigned_officer ?? "—"}
            <span className="muted"> · {c.police.station_name}</span>
          </Row>
          {edarAlerts(detail).length > 0 && (
            <Row label="eDAR alerts">
              <span className="small">{edarAlerts(detail).join("; ")}</span>
            </Row>
          )}
          {c.police.edar_id && (
            <Row label="Window">
              {c.police.confirmation_window_hours} h{" "}
              <span className="muted">({c.treatment.life_threatening ? "declared life-threatening by the hospital" : "standard"})</span>
            </Row>
          )}
        </>
      )}
      {c.police.decision_reason && <Row label="Reason">{c.police.decision_reason}</Row>}
      {c.good_samaritan.police_certificate_id && (
        <Row label="Helper cert">{c.good_samaritan.police_certificate_id}</Row>
      )}
      {detail.police_status === "timed_out" && (
        <p className="hint warn-text">Cover stops, but treatment already given in the window stays reimbursable. A timeout is not a rejection.</p>
      )}
      {detail.police_status === "rejected" && (
        <p className="hint warn-text">Cover stops; the hospital is paid for stabilisation given before the decision. The patient is never billed automatically.</p>
      )}
      {!compact && (
        <p className="hint">
          The officer decides in eDAR: accept, reject with a reason, or send it to another district (within 3 h). The assistant reads each
          decision back and records nothing without the officer&rsquo;s &ldquo;haan&rdquo;.
        </p>
      )}
    </div>
  );
}

/** What the agent tells the officer on the call, so the officer can decide. */
function OfficerBrief({ detail }: { detail: Detail }) {
  const c = detail.case;
  return (
    <div className="card brief-card">
      <div className="section-head">
        <PhoneCall size={15} /> The request in eDAR
      </div>
      <Row label="Crash">{ist(c.crash_time)}</Row>
      <Row label="Place">{c.patient.crash_location || "—"}</Row>
      <Row label="Patient">{patientLabel(detail)}</Row>
      <Row label="Injury">{c.patient.injury_summary || "—"}</Row>
      <Row label="Hospital">{c.hospital?.name ?? "—"}</Row>
      <Row label="Request">{c.police.edar_id ?? <span className="muted">Not sent yet</span>}</Row>
      <p className="hint">Sent by TMS 2.0 when the hospital registered the patient. The assistant answers the officer&rsquo;s questions from this; photos and documents the hospital uploads appear in eDAR.</p>
    </div>
  );
}

function ClaimCard({
  detail,
  onGenerateDummyDischarge,
}: {
  detail: Detail;
  onGenerateDummyDischarge?: () => void;
}) {
  const c = detail.case;
  const claim = detail.claim_eligibility;
  const billItems = c.treatment.final_bill_items ?? [];
  return (
    <div className="card">
      <div className="section-head">
        <FileCheck2 size={15} /> Hospital claim
        <span className="tag">TMS 2.0 · State Health Agency simulated</span>
      </div>
      <Row label="Status">
        <span className={`pill ${c.claim.status === "settled" ? "green" : c.claim.status === "submitted" ? "blue" : claim.eligible ? "blue" : "amber"}`}>
          {c.claim.status === "settled"
            ? `Paid ${inr(c.claim.approved_inr)}`
            : c.claim.status === "submitted"
              ? "Submitted on TMS: State Health Agency reviewing"
              : claim.eligible
                ? "Ready to submit"
                : "Not ready"}
        </span>
      </Row>
      {c.claim.status === "submitted" && detail.sha_clock && (
        <Row label="SHA 10-day clock">
          <span className={`pill ${detail.sha_clock.is_expired ? "red" : detail.sha_clock.is_near_timeout ? "amber" : "blue"}`}>
            <Clock size={12} /> {(detail.sha_clock.remaining_hours / 24).toFixed(1)} days left of 10 days
          </span>
        </Row>
      )}
      <Row label="Documents">
        <span className="small">
          Bills: {c.claim.itemized_bills_attached ? c.claim.itemized_bill_id ?? "Attached" : "Missing"} · Summary:{" "}
          {c.claim.discharge_summary_attached ? c.claim.discharge_summary_id ?? "Attached" : "Missing"}
        </span>
      </Row>
      {onGenerateDummyDischarge && (
        <Row label="Demo discharge">
          <button className="btn sm" onClick={onGenerateDummyDischarge}>
            <Sparkles size={13} /> {c.treatment.discharge_ready ? "Regenerate dummy discharge & summary" : "Generate dummy discharge & summary"}
          </button>
        </Row>
      )}
      {!claim.eligible && claim.missing_requirements.length > 0 && (
        <>
          <div className="small muted">Still needed:</div>
          <ul className="checklist">
            {claim.missing_requirements.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </>
      )}
      <CoverMeter detail={detail} />
      {billItems.length > 0 && (
        <>
          <div className="small muted" style={{ marginTop: 10 }}>
            Itemized final bill ({inr(c.claim.claimed_inr || detail.treatment_coverage.spend_inr)}):
          </div>
          <ul className="bill-items">
            {billItems.map((item) => (
              <li key={item.item_name}>
                <span>
                  {item.item_name} <span className="muted">({item.category})</span>
                </span>
                <strong>{inr(item.amount_inr)}</strong>
              </li>
            ))}
          </ul>
        </>
      )}
      {c.treatment.discharge_summary_text && (
        <div className="summary-box">{c.treatment.discharge_summary_text}</div>
      )}
    </div>
  );
}

function FamilyCaseStatusCard({ detail }: { detail: Detail }) {
  const c = detail.case;
  const cov = detail.treatment_coverage;
  const police = POLICE_STATUS_LABEL[detail.police_status];
  return (
    <div className="card">
      <div className="section-head">
        <HeartPulse size={15} /> Current case status
        <span className="pill blue">{c.case_id}</span>
      </div>
      <Row label="Patient">{patientLabel(detail)}</Row>
      {c.patient.family_phone && <Row label="Family phone">{c.patient.family_phone}</Row>}
      <Row label="Injury">{c.patient.injury_summary || "—"}</Row>
      <Row label="Crash place">{c.patient.crash_location || c.patient.highway_or_road || "—"}</Row>
      <Row label="Hospital">{c.hospital?.name ?? <span className="muted">Not assigned yet</span>}</Row>
      <Row label="Admission">
        {c.treatment.admitted_at ? <span className="pill green">{ist(c.treatment.admitted_at)}</span> : <span className="muted">Not recorded yet</span>}
      </Row>
      <Row label="Doctor">
        {c.treatment.handed_off_to_doctor ? c.treatment.doctor_name : <span className="muted">Not handed off yet</span>}
      </Row>
      <Row label="PM-RAHAT">
        {c.treatment.pm_rahat_tx_id ? (
          <>
            <strong>{c.treatment.pm_rahat_tx_id}</strong> · {inr(cov.spend_inr)} / {inr(cov.cap_inr)} (Day {cov.day_of_treatment} of 7)
          </>
        ) : (
          <span className="muted">Not opened yet</span>
        )}
      </Row>
      <Row label="Discharge">
        {c.treatment.discharge_ready ? (
          <span className="pill green">Ready · {inr(c.claim.claimed_inr || cov.spend_inr)}</span>
        ) : (
          <span className="muted">In treatment</span>
        )}
      </Row>
      <Row label="Police eDAR">
        <span className={`pill ${police.tone}`}>{police.text}</span>
      </Row>
      <Row label="Hospital claim">
        {c.claim.status === "settled"
          ? `Paid (${inr(c.claim.approved_inr)})`
          : c.claim.status === "submitted"
            ? `Submitted (${c.claim.claim_id ?? "SHA reviewing"})`
            : detail.claim_eligibility.eligible
              ? "Ready to submit"
              : "Pending discharge/police"}
      </Row>
    </div>
  );
}

/** The family's side, in their language: what is free, what is not cash, and where compensation comes from. */
function FamilyCard({ detail }: { detail: Detail }) {
  const c = detail.case;
  const lang = languageName(c.treatment.family_notice_language ?? c.patient.family_language);
  return (
    <div className="card family-card">
      <div className="section-head">
        <Languages size={15} /> What the family is told
        <span className="pill blue">In {lang}</span>
      </div>
      <ul className="plain-list">
        <li>Treatment is free: no deposit, no bill, up to {inr(detail.treatment_coverage.cap_inr)} for 7 days.</li>
        <li>That cover is paid to the hospital. It is not cash for the family.</li>
        <li>Compensation is a separate claim, explained below.</li>
      </ul>
      <Row label="Notice sent">
        {c.treatment.no_deposit_notified_family ? <span className="pill green">Yes, in {lang}</span> : <span className="muted">Not yet</span>}
      </Row>
    </div>
  );
}

function CompensationCard({ detail }: { detail: Detail }) {
  return (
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
    </div>
  );
}

function RahVeerCard({ detail }: { detail: Detail }) {
  const gs = detail.case.good_samaritan;
  return (
    <div className="card">
      <div className="section-head">
        <Award size={15} /> Rah-Veer helper award <span className="tag">₹25,000 · DM Committee</span>
      </div>
      <Row label="Helper">{gs.bystander_name ?? <span className="muted">Not recorded yet</span>}</Row>
      <Row label="Status">
        <span className={`pill ${gs.status === "nominated" || gs.status === "approved" ? "green" : "blue"}`}>
          {gs.status === "nominated"
            ? "Sent to police for DM committee"
            : gs.status === "approved"
              ? "Approved"
              : "Requires helper consent"}
        </span>
      </Row>
      {gs.hospital_certificate_id && <Row label="Hospital cert">{gs.hospital_certificate_id}</Row>}
      {gs.police_certificate_id && <Row label="Police cert">{gs.police_certificate_id}</Row>}
      <p className="hint">Recorded only when the helper agrees to share their details with the police.</p>
    </div>
  );
}

function DemoControls({
  detail,
  onAdvanceClock,
  onResetDemo,
  onSettleClaim,
}: {
  detail: Detail;
  onAdvanceClock: (p: ClockPayload) => void;
  onResetDemo?: () => void;
  onSettleClaim?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const w = detail.case.police.confirmation_window_hours;
  return (
    <div className="card demo-card">
      <button className="link-btn" onClick={() => setOpen((v) => !v)}>
        {open ? "Hide" : "Show"} demo controls (simulated clock)
      </button>
      {open && (
        <div className="demo-actions">
          <button className="btn sm" onClick={() => onAdvanceClock({ police_hours_elapsed: Math.max(0, w - 3) })}>
            Police clock: 3 h left
          </button>
          <button className="btn sm" onClick={() => onAdvanceClock({ police_hours_elapsed: w + 1 })}>
            Police clock: lapse it
          </button>
          <button className="btn sm" onClick={() => onAdvanceClock({ treatment_days_elapsed: 5.5, add_spend_inr: 115000 })}>
            Day 6, ₹1.15 lakh spent
          </button>
          {onSettleClaim && detail.case.claim.status === "submitted" && (
            <button className="btn sm" onClick={onSettleClaim} title="The State Health Agency's own decision; no agent settles a claim.">
              State Health Agency settles the claim
            </button>
          )}
          {onResetDemo && (
            <button className="btn sm" onClick={onResetDemo} title="Sample cases back as seeded, times from now. Your new cases are kept.">
              Reset sample cases
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** The case as one role needs it: the desk sees the patient and treatment, the police call sees what the officer
 *  is told and the deadline, billing sees the claim & discharge summary, and family sees compensation & Rah-Veer. */
export function CaseStatusPanel({
  detail,
  role,
  onAdvanceClock,
  onMarkAdmitted,
  onGenerateDummyDischarge,
  onResetDemo,
  onSettleClaim,
}: {
  detail: CaseDetailResponse | null;
  role: Extract<RoleAgent, "desk_copilot" | "police_caller" | "claim_billing" | "family_support">;
  onAdvanceClock?: (p: ClockPayload) => void;
  onMarkAdmitted?: () => void;
  onGenerateDummyDischarge?: () => void;
  onResetDemo?: () => void;
  onSettleClaim?: () => void;
}) {
  if (!detail) return <div className="card muted-card">Loading case…</div>;
  return (
    <div className="panel-stack">
      {role === "desk_copilot" && (
        <>
          <PatientCard detail={detail} />
          <TreatmentCard detail={detail} onMarkAdmitted={onMarkAdmitted} onGenerateDummyDischarge={onGenerateDummyDischarge} />
          <PoliceCard detail={detail} compact />
        </>
      )}
      {role === "police_caller" && (
        <>
          <PoliceCard detail={detail} />
          <OfficerBrief detail={detail} />
        </>
      )}
      {role === "claim_billing" && (
        <>
          <ClaimCard detail={detail} onGenerateDummyDischarge={onGenerateDummyDischarge} />
          <PoliceCard detail={detail} compact />
        </>
      )}
      {role === "family_support" && (
        <>
          <FamilyCaseStatusCard detail={detail} />
          <FamilyCard detail={detail} />
          <CompensationCard detail={detail} />
          <RahVeerCard detail={detail} />
        </>
      )}
      {onAdvanceClock && (
        <DemoControls detail={detail} onAdvanceClock={onAdvanceClock} onResetDemo={onResetDemo} onSettleClaim={onSettleClaim} />
      )}
    </div>
  );
}
