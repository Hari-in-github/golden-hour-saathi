import type { CaseDetailResponse, PoliceStatus } from "../types";

export type StepState = "done" | "active" | "waiting" | "problem";

export const POLICE_STATUS_LABEL: Record<PoliceStatus, { text: string; tone: "green" | "amber" | "red" | "blue" }> = {
  not_requested: { text: "Not requested yet", tone: "blue" },
  pending: { text: "Awaiting officer", tone: "amber" },
  info_requested: { text: "Awaiting officer", tone: "amber" },
  transferred: { text: "Sent to another district's police", tone: "blue" },
  confirmed: { text: "Accepted by the officer", tone: "green" },
  rejected: { text: "Rejected by the officer", tone: "red" },
  timed_out: { text: "Timed out: no police response", tone: "red" },
};

export function isIdentified(detail: CaseDetailResponse | null): boolean {
  const p = detail?.case.patient;
  if (!p) return false;
  return p.identity_status === "identified" || (!!p.name && !/unidentified|unknown/i.test(p.name));
}

export function patientLabel(detail: CaseDetailResponse | null): string {
  const p = detail?.case.patient;
  if (!p) return "—";
  const who = isIdentified(detail) ? p.name : "Unidentified patient";
  const age = p.age ? `${p.age_is_estimate ? "~" : ""}${p.age} yrs` : null;
  return [who, age, p.gender].filter(Boolean).join(" · ");
}

/** One line per stage of the journey, from the case alone (no model involved). */
export function journeySteps(detail: CaseDetailResponse | null) {
  const c = detail?.case;
  const police = detail?.police_status ?? "not_requested";
  const rescue: StepState = c?.emergency_112_connected ? "done" : "active";
  const hospital: StepState = c?.treatment.pm_rahat_tx_id ? "done" : c?.emergency_112_connected ? "active" : "waiting";
  const policeState: StepState =
    police === "confirmed" ? "done" : police === "rejected" || police === "timed_out" ? "problem" : c?.treatment.pm_rahat_tx_id ? "active" : "waiting";
  const claimState: StepState =
    c?.claim.status === "settled" ? "done" : police === "confirmed" || c?.treatment.discharge_ready ? "active" : "waiting";
  const familyState: StepState =
    c?.good_samaritan.status === "nominated"
      ? "done"
      : c?.treatment.pm_rahat_tx_id || police === "confirmed" || c?.claim.status === "submitted" || c?.claim.status === "settled"
        ? "active"
        : "waiting";
  return [
    {
      id: "bystander" as const,
      title: "Roadside call",
      state: rescue,
      note: c?.emergency_112_connected ? "112 and hospital alerted" : "Waiting for a call",
    },
    {
      id: "desk" as const,
      title: "Hospital desk",
      state: hospital,
      note: c?.treatment.pm_rahat_tx_id ? `Case ${c.treatment.pm_rahat_tx_id} open` : "Case not opened",
    },
    {
      id: "police" as const,
      title: "Police (eDAR)",
      state: policeState,
      note:
        police === "pending" || police === "info_requested"
          ? `${POLICE_STATUS_LABEL[police].text} · ${Math.round(detail?.police_clock.remaining_hours ?? 0)} h left`
          : police === "transferred" && c?.police.transferred_to
            ? `Sent to ${c.police.transferred_to} police`
            : POLICE_STATUS_LABEL[police].text,
    },
    {
      id: "claim" as const,
      title: "Hospital claim",
      state: claimState,
      note:
        c?.claim.status === "settled"
          ? "Hospital paid"
          : c?.claim.status === "submitted"
            ? "With State Health Agency"
            : c?.treatment.discharge_ready
              ? "Discharge & bill ready"
              : c?.claim.status && c.claim.status !== "not_started"
                ? `Claim ${c.claim.status}`
                : "After discharge",
    },
    {
      id: "family" as const,
      title: "Family & Rah-Veer",
      state: familyState,
      note:
        c?.good_samaritan.status === "nominated"
          ? "Rah-Veer nominated"
          : c?.patient.is_hit_and_run
            ? "Hit-and-run ₹2L / ₹50k"
            : "MACT & Rah-Veer",
    },
  ];
}

const LANGUAGE_NAMES: Record<string, string> = { ta: "Tamil", hi: "Hindi", "hi-en": "Hinglish", en: "English", bho: "Bhojpuri" };
export const languageName = (code: string | null | undefined) => (code ? LANGUAGE_NAMES[code] ?? code : "—");

const ACTION_LABEL: Record<string, string> = {
  first_aid_and_hospital_alert: "First aid given, 112 and hospital alerted",
  connect_112_and_alert_hospital: "112 connected, hospital alerted",
  readback_requested_call_112: "Read back what 112 will be told",
  joint_call_112: "Joint call with 112, hospital alerted",
  readback_requested_open_pm_rahat: "Read back the registration",
  open_pm_rahat_and_edar: "Registered on TMS 2.0; TMS sent the police request; family told",
  hospital_admission_recorded: "Admission recorded",
  treatment_spend_updated: "Treatment spend updated",
  readback_requested_discharge_and_bill: "Read back the discharge and final bill",
  finalize_discharge_and_bill: "Discharge & final bill recorded on TMS 2.0",
  handoff_to_doctor: "Handed to the doctor",
  readback_requested_police_confirm: "Read back the officer's decision",
  readback_requested_police_decision: "Read back the officer's decision",
  police_confirmation_recorded: "Officer accepted it in eDAR",
  police_rejected: "Officer rejected it in eDAR",
  police_transferred: "Officer sent it to another district",
  escalate_police_verification: "Escalated to the senior police officer",
  readback_requested_submit_claim: "Read back the claim before submitting",
  dummy_discharge_generated: "Generated dummy discharge summary & itemized bill",
  submit_sha_claim: "Claim submitted on TMS 2.0",
  claim_settled_by_sha: "State Health Agency settled the claim",
  file_good_samaritan_reward: "Helper's details sent to police for the award",
  readback_requested_update_patient_details: "Read back the patient's updated details",
  update_patient_details: "Updated patient's name and personal details",
};

const AGENT_NAME: Record<string, string> = {
  bystander: "roadside",
  desk_copilot: "hospital desk",
  police_caller: "officer's eDAR assistant",
  claim_billing: "claim & billing",
  family_support: "family & Rah-Veer",
  claim_family: "claim & billing",
};

/** A case-log entry in words staff understand; an unknown one is still readable, never a code name. */
export function actionLabel(action: string): string {
  if (ACTION_LABEL[action]) return ACTION_LABEL[action];
  const handoff = action.match(/^a2a_handoff_to_(.+)$/);
  if (handoff) return `Handed over to the ${AGENT_NAME[handoff[1]] ?? handoff[1].replaceAll("_", " ")} agent`;
  const words = action.replaceAll("_", " ").replace(/\bpm rahat\b/gi, "PM-RAHAT").replace(/\bedar\b/gi, "eDAR").replace(/\bsha\b/gi, "SHA");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const STAGE_LABEL: Record<string, string> = {
  crash_reported: "Crash reported",
  in_hospital_60m: "In hospital",
  case_registered: "PM-RAHAT case open",
  police_confirmed: "Police confirmed",
  claim_settled: "Hospital paid",
};
