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
  check_treatment_limits: () => "Checked the cover and days left",
  check_police_clock: () => "Checked the police deadline",
  handoff_to_doctor: () => "Handed care to the doctor",
  record_police_decision: (s) =>
    s === "awaiting_confirmation" ? "Prepared the officer's decision: waiting for confirmation" : "Recorded the officer's decision",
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
