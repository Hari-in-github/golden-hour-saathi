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
