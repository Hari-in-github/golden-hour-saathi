import { createContext, useCallback, useContext, useState } from "react";

/** "Show details": technical detail (tool calls, timings, model, platform) for judges and builders.
 *  Off by default so everyday users see a plain product; remembered per browser. */
const KEY = "ghs-show-details";

function readSaved(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

const DetailsContext = createContext<{ show: boolean; toggle: () => void }>({ show: false, toggle: () => {} });

export function DetailsProvider({ children }: { children: React.ReactNode }) {
  const [show, setShow] = useState<boolean>(readSaved);
  const toggle = useCallback(() => {
    setShow((v) => {
      try {
        window.localStorage.setItem(KEY, v ? "0" : "1");
      } catch {
        // storage unavailable: the switch still works for this visit
      }
      return !v;
    });
  }, []);
  return <DetailsContext.Provider value={{ show, toggle }}>{children}</DetailsContext.Provider>;
}

export const useDetails = () => useContext(DetailsContext);

export function DetailsSwitch() {
  const { show, toggle } = useDetails();
  return (
    <label className="switch" title="Show tool calls, timings, the model and the platform">
      <input type="checkbox" checked={show} onChange={toggle} />
      <span className="switch-track" aria-hidden="true">
        <span className="switch-thumb" />
      </span>
      Show details
    </label>
  );
}

const PLAIN: Record<string, (status: string | null) => string> = {
  connect_112_and_alert_hospital: () => "Connected 112 and alerted the nearest covered hospital",
  call_112_with_caller: (s) =>
    s === "awaiting_confirmation" ? "Ready to call 112: waiting for the caller's haan" : "Called 112 with the caller on the line",
  register_patient_on_tms: (s) =>
    s === "awaiting_confirmation"
      ? "Ready to register on TMS 2.0: waiting for haan"
      : s === "needs_information"
        ? "Needs to know who declared it life-threatening"
        : "Registered on TMS 2.0",
  get_case_status_for_family: () => "Checked the current status of all case details for the family",
  update_patient_details: (s) =>
    s === "awaiting_confirmation"
      ? "Read back the patient's details: waiting for haan"
      : s === "needs_information"
        ? "Needs patient details to update"
        : "Updated patient's name and personal details",
  get_family_compensation_guidance: () => "Checked family compensation routes",
  generate_dummy_discharge_summary: () => "Generated dummy discharge summary and itemized bill",
  get_edar_request: () => "Read the request in eDAR",
  submit_claim_on_tms: (s) =>
    s === "awaiting_confirmation"
      ? "Ready to submit the claim on TMS 2.0: waiting for haan"
      : s === "needs_information"
        ? "Not submitted: a document isn't attached yet"
        : "Submitted the claim on TMS 2.0",
  record_helper_for_rahveer: (s) =>
    s === "awaiting_confirmation"
      ? "Ready to record the helper: waiting for haan"
      : s === "needs_information"
        ? "Not recorded: the helper has to agree first"
        : "Recorded the helper for the award",
  get_first_aid_guidance: () => "Looked up approved first-aid steps",
  explain_good_samaritan_rights: () => "Looked up the helper's legal protection",
  lookup_grounded_rule: () => "Checked the scheme rules",
  open_pm_rahat_case_and_send_edar: (s) =>
    s === "awaiting_confirmation"
      ? "Prepared the PM-RAHAT case: waiting for confirmation"
      : s === "needs_information"
        ? "Needs to know who declared it life-threatening"
        : "Opened the PM-RAHAT case",
  confirm_pending_action: (s) =>
    s === "executed" || s === "escalated"
      ? "Confirmed and done"
      : s === "no_pending_action"
        ? "Nothing was waiting for confirmation"
        : "Couldn't complete the confirmation; the agent will say what to do next",
  mark_hospital_admitted: () => "Recorded patient arrival at the hospital",
  add_treatment_spend: () => "Updated treatment spend on TMS 2.0",
  finalize_discharge_and_bill: (s) =>
    s === "awaiting_confirmation"
      ? "Read back the discharge and final bill: waiting for haan"
      : s === "needs_information"
        ? "Needs the final bill amount or documents first"
        : "Recorded discharge & final bill on TMS 2.0",
  check_treatment_limits: () => "Checked the cover and days left",
  check_police_clock: () => "Checked the police deadline",
  handoff_to_doctor: () => "Handed care to the doctor",
  record_police_decision: (s) =>
    s === "awaiting_confirmation"
      ? "Read back the officer's decision: waiting for the officer's haan"
      : s === "needs_information"
        ? "Needs one more detail from the officer"
        : s === "not_allowed"
          ? "That choice is closed for this case"
          : "Recorded the officer's decision",
  escalate_police_timeout: () => "Escalated to the senior police officer",
  check_claim_pack: () => "Checked the claim against the scheme rules",
};

/** The agent's action in words a nurse, officer or family member understands. */
export function plainAction(name: string, status: string | null): string {
  if (status === "error") return "That step didn't work; the agent will say what to do next";
  return (PLAIN[name] ?? (() => "Took an action on the case"))(status);
}

/** "Approved Trauma First-Aid Protocol §3-§4" -> "Approved Trauma First-Aid Protocol", each name once. */
export function sourceNames(citations: string[]): string[] {
  return Array.from(new Set(citations.map((c) => c.replace(/\s*§.*$/, "").trim()).filter(Boolean)));
}
