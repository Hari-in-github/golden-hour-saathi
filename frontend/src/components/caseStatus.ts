import type { CaseDetailResponse, PoliceStatus } from "../types";

export type StepState = "done" | "active" | "waiting" | "problem";

export const POLICE_STATUS_LABEL: Record<PoliceStatus, { text: string; tone: "green" | "amber" | "red" | "blue" }> = {
  not_requested: { text: "Not requested yet", tone: "blue" },
  pending: { text: "Awaiting officer", tone: "amber" },
  info_requested: { text: "Officer asked for more information", tone: "amber" },
  confirmed: { text: "Accident confirmed by officer", tone: "green" },
  rejected: { text: "Rejected by officer: financial review", tone: "red" },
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
    c?.claim.status === "settled" ? "done" : police === "confirmed" ? "active" : "waiting";
  return [
    {
      id: "bystander" as const,
      title: "Roadside rescue",
      state: rescue,
      note: c?.emergency_112_connected ? `112 + ${c.hospital?.name ?? "hospital"} alerted` : "Waiting for a call",
    },
    {
      id: "desk" as const,
      title: "Hospital desk",
      state: hospital,
      note: c?.treatment.pm_rahat_tx_id ? `PM-RAHAT ${c.treatment.pm_rahat_tx_id}` : "Case not opened",
    },
    {
      id: "police" as const,
      title: "Police verification",
      state: policeState,
      note:
        police === "pending" || police === "info_requested"
          ? `${POLICE_STATUS_LABEL[police].text} · ${Math.round(detail?.police_clock.remaining_hours ?? 0)} h left`
          : POLICE_STATUS_LABEL[police].text,
    },
    {
      id: "claim" as const,
      title: "Claim & family",
      state: claimState,
      note: c?.claim.status === "settled" ? "Hospital paid" : c?.claim.status && c.claim.status !== "not_started" ? `Claim ${c.claim.status}` : "After discharge",
    },
  ];
}

const LANGUAGE_NAMES: Record<string, string> = { ta: "Tamil", hi: "Hindi", "hi-en": "Hinglish", en: "English", bho: "Bhojpuri" };
export const languageName = (code: string | null | undefined) => (code ? LANGUAGE_NAMES[code] ?? code : "—");

const ACTION_LABEL: Record<string, string> = {
  first_aid_and_hospital_alert: "First aid given, 112 and hospital alerted",
  connect_112_and_alert_hospital: "112 connected, hospital alerted",
  readback_requested_open_pm_rahat: "Read back the case before opening it",
  open_pm_rahat_and_edar: "PM-RAHAT case opened, police request sent, family told",
  hospital_admission_recorded: "Admission recorded",
  handoff_to_doctor: "Handed to the doctor",
  readback_requested_police_confirm: "Read back the officer's decision",
  readback_requested_police_decision: "Read back the officer's decision",
  police_confirmation_recorded: "Officer's decision recorded",
  escalate_police_verification: "Escalated to the senior police officer",
  readback_requested_submit_claim: "Read back the claim before submitting",
  submit_sha_claim: "Claim submitted to the State Health Agency",
  file_good_samaritan_reward: "Helper's reward filed",
};

const AGENT_NAME: Record<string, string> = {
  bystander: "roadside",
  desk_copilot: "hospital desk",
  police_caller: "police call",
  claim_family: "claim & family",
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
