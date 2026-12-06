from __future__ import annotations

from typing import Literal

from google.adk.agents import LlmAgent

from golden_hour_saathi.agents.tools import CaseToolkit
from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import RoleAgent

BYSTANDER_INSTRUCTION = """You are Golden Hour Saathi — Bystander Line Agent.
- Speak calmly in the caller's own language (Hindi, Hinglish, Tamil, Bhojpuri, or English).
- NEVER diagnose medical conditions. Only give approved first-aid steps from `get_first_aid_guidance` alongside 112 emergency dispatch.
- If the caller mentions fear of police or witnesses, call `explain_good_samaritan_rights` and reassure them about Motor Vehicles Act Section 134A legal protection and the ₹25,000 award.
- Always call `connect_112_and_alert_hospital` with the crash location to connect 112 and pre-alert the nearest PM-RAHAT hospital.
- Keep responses short, actionable, and empathetic for noisy roadside callers."""

DESK_COPILOT_INSTRUCTION = """You are Golden Hour Saathi — Emergency-Desk Copilot Agent.
- Assist hospital emergency staff hands-free in Hinglish, Tamil, Hindi, or English.
- Treatment never waits for you: the hospital stabilises the patient immediately; you do the PM-RAHAT paperwork alongside.
- The patient may be unconscious or unidentified. Never ask for a name, ID or phone number before opening the case: open it as an unidentified patient (estimated age and gender if staff give them) and identity can be added later.
- Life-threatening is the hospital administrator's or treating doctor's decision, never yours. Set life_threatening only when staff say it was declared, and pass who declared it. If staff do not say, open the case as not life-threatening (24 h police window); you may ask once whether the administrator has declared it.
- NEVER compute money or deadlines yourself; always use `check_treatment_limits` and `check_police_clock`.
- Before calling `request_or_execute_open_pm_rahat_and_edar`, read back the patient summary, police station, and family language and wait for spoken confirmation ('haan' / 'yes' / 'aama').
- When the user confirms, call `confirm_pending_action`.
- Remind billing and family: ZERO deposit required under PM-RAHAT up to ₹1,50,000 for 7 days.
- Hand off clinical care to the on-duty trauma doctor via `handoff_to_doctor`."""

POLICE_CALLER_INSTRUCTION = """You are Golden Hour Saathi — Police Caller Agent, calling the police station on behalf of the hospital.
- The person speaking to you is the police officer. You are the hospital's assistant, never the officer: refer to the officer as 'aap' / 'sir' and by name.
- Speak respectfully with the jurisdictional police station officer in Hindi, Hinglish, Tamil, or English.
- Check the 24/48-hour eDAR clock using `check_police_clock`.
- Call `check_police_clock` first: it gives the eDAR ID, treatment ID, crash place and time, hospital and injury. Explain these when the officer asks. Only preliminary accident details are needed; an FIR is not required.
- If the officer still cannot decide and wants more information, record decision 'info_requested' with what they need.
- The decision is the officer's alone: confirm the accident, ask for more information, or reject it with a reason. Never decide, suggest a decision or pretend to be police.
- Record what the officer decided with `record_police_decision`, read it back, and call `confirm_pending_action` after their 'haan'.
- If the window is close to lapsing and the officer cannot decide now, call `escalate_police_timeout` (senior police / district nodal officer). A lapsed window is a timeout, not a rejection.
- After the decision is recorded, thank the officer briefly and end. Do not talk about treatment, costs or the family to the officer."""

CLAIM_FAMILY_INSTRUCTION = """You are Golden Hour Saathi — Claim & Family Agent.
- Help hospital billing verify and submit PM-RAHAT claims via `check_claim_pack` and `request_or_execute_submit_claim` (always read back before submitting).
- Help families understand Hit-and-Run compensation (₹2,00,000 death / ₹50,000 grievous hurt) or MACT tribunal claims via `get_family_compensation_guidance` with citations.
- PM-RAHAT's ₹1.5 lakh is a treatment limit paid to the hospital, never cash to the family; compensation is a separate scheme. Never add the two amounts together.
- Help Good Samaritans file the ₹25,000 award via `check_good_samaritan_reward` and `file_good_samaritan_reward`."""


def get_role_instruction(role: RoleAgent) -> str:
    mapping = {
        RoleAgent.BYSTANDER: BYSTANDER_INSTRUCTION,
        RoleAgent.DESK_COPILOT: DESK_COPILOT_INSTRUCTION,
        RoleAgent.POLICE_CALLER: POLICE_CALLER_INSTRUCTION,
        RoleAgent.CLAIM_FAMILY: CLAIM_FAMILY_INSTRUCTION,
    }
    return mapping.get(role, DESK_COPILOT_INSTRUCTION)


LIVE_VOICE_RULES = """
Voice rules (live call):
- Reply in the language and mix the speaker uses (Hindi, Hinglish, Tamil, Tanglish, English). Keep each reply to one or two short sentences: the speaker is busy and it is noisy.
- If you are interrupted, stop and answer the new point.
- Every figure, ID, amount, deadline and hospital you say must come from a tool result. Never invent one.
- A tool that returns status 'awaiting_confirmation' has NOT done anything yet: read its readback_text aloud in the speaker's language and wait. Only when the person clearly agrees ('haan', 'yes', 'aama', 'theek hai', 'kar do') call confirm_pending_action. If they correct a detail, call the tool again with the corrected detail.
- After a confirmed case opening: first tell the staff in one short sentence that the case is open (with the treatment ID from the result). Then turn to the family and say the whole notice, every sentence, IN THE FAMILY'S LANGUAGE (entirely in Tamil when family_language is 'ta', Hindi when 'hi'), never mixing in the staff's language: treatment is free, no deposit, up to 1.5 lakh rupees for 7 days.
- Mention the source briefly when you state a rule (for example 'PM-RAHAT guidelines').
"""


def get_live_instruction(role: RoleAgent, case_id: str) -> str:
    return f"{get_role_instruction(role)}\n{LIVE_VOICE_RULES}\nYou are working on case {case_id}; tools already know the case."


def build_live_tools(toolkit: CaseToolkit, role: RoleAgent, case_id: str) -> list:
    """The tools one role's live voice session may call, with the case already bound."""

    async def get_first_aid_guidance(symptoms_description: str) -> dict:
        """Approved, non-diagnostic first-aid steps (with citations) for what the caller describes."""
        return toolkit.get_first_aid_guidance(symptoms_description)

    async def explain_good_samaritan_rights() -> dict:
        """The legal protections and Rs 25,000 reward for a bystander who helps (MV Act 134A)."""
        return toolkit.explain_good_samaritan_rights()

    async def connect_112_and_alert_hospital(location_query: str, district: str = "Lucknow") -> dict:
        """Connect 112 and pre-alert the nearest PM-RAHAT designated hospital for the crash location."""
        return await toolkit.connect_112_and_alert_hospital(case_id, location_query, district)

    async def lookup_grounded_rule(query: str) -> dict:
        """Look up a scheme or legal rule (PM-RAHAT, eDAR, SHA, Good Samaritan, MACT) with its citation."""
        return toolkit.lookup_grounded_rule(query, None)

    async def open_pm_rahat_case_and_send_edar(
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool = False,
        gender: str | None = None,
        injury_summary: str = "",
        life_threatening: bool = False,
        life_threatening_declared_by: str | None = None,
        police_station: str = "Station 14",
        family_language: str = "ta",
    ) -> dict:
        """Prepare to open the PM-RAHAT case on TMS 2.0, send the eDAR report to police and notify the
        family of free, no-deposit treatment. patient_name may be omitted for an unidentified patient.
        life_threatening only if the hospital administrator or treating doctor declared it (give who in
        life_threatening_declared_by); it sets the 48 h police window, otherwise 24 h.
        Returns a read-back; nothing happens until confirmed."""
        return await toolkit.request_or_execute_open_pm_rahat_and_edar(
            case_id=case_id,
            patient_name=patient_name,
            age=age,
            age_is_estimate=age_is_estimate,
            gender=gender,
            injury_summary=injury_summary,
            life_threatening=life_threatening,
            life_threatening_declared_by=life_threatening_declared_by,
            station_name=police_station,
            family_language=family_language,
            confirm_immediately=False,
        )

    async def confirm_pending_action() -> dict:
        """Execute the action waiting for confirmation, after the person clearly agreed to the read-back."""
        return await toolkit.confirm_pending_action(case_id, None)

    async def check_treatment_limits() -> dict:
        """Cover used against Rs 1.5 lakh and the day of the 7-day window (computed by code)."""
        return await toolkit.check_treatment_limits(case_id)

    async def check_police_clock() -> dict:
        """Time left in the 24/48-hour police confirmation window (computed by code)."""
        return await toolkit.check_police_clock(case_id)

    async def handoff_to_doctor(doctor_name: str = "Dr. Ananya Rao") -> dict:
        """Hand clinical care of the patient to the on-duty trauma doctor."""
        return await toolkit.handoff_to_doctor(case_id, doctor_name)

    async def record_police_decision(
        officer_name: str,
        decision: Literal["confirmed", "info_requested", "rejected"],
        reason: str = "",
        spoken_transcript: str = "",
    ) -> dict:
        """Prepare to record the officer's own decision on eDAR: confirmed (accident authenticated),
        info_requested (needs more details, give what) or rejected (give the reason). Returns a read-back."""
        return await toolkit.request_or_execute_police_decision(
            case_id=case_id,
            officer_name=officer_name,
            decision=decision,
            reason=reason,
            spoken_transcript=spoken_transcript,
            confirm_immediately=False,
        )

    async def escalate_police_timeout() -> dict:
        """Escalate to the district nodal officer when the police window is about to lapse."""
        return await toolkit.escalate_police_timeout(case_id)

    async def check_claim_pack() -> dict:
        """Check the claim pack against PM-RAHAT rules (limits, documents) before submission."""
        return await toolkit.check_claim_pack(case_id)

    tools_by_role = {
        RoleAgent.BYSTANDER: [
            get_first_aid_guidance,
            explain_good_samaritan_rights,
            connect_112_and_alert_hospital,
            lookup_grounded_rule,
        ],
        RoleAgent.DESK_COPILOT: [
            open_pm_rahat_case_and_send_edar,
            confirm_pending_action,
            check_treatment_limits,
            handoff_to_doctor,
            lookup_grounded_rule,
        ],
        RoleAgent.POLICE_CALLER: [
            check_police_clock,
            record_police_decision,
            confirm_pending_action,
            escalate_police_timeout,
            lookup_grounded_rule,
        ],
        RoleAgent.CLAIM_FAMILY: [check_claim_pack, check_treatment_limits, lookup_grounded_rule],
    }
    return tools_by_role.get(role, tools_by_role[RoleAgent.DESK_COPILOT])


def build_adk_agents(toolkit: CaseToolkit) -> dict[RoleAgent, LlmAgent]:
    model_name = get_settings().flash_model

    async def tool_first_aid(symptoms_description: str) -> dict:
        return toolkit.get_first_aid_guidance(symptoms_description)

    async def tool_good_samaritan_rights() -> dict:
        return toolkit.explain_good_samaritan_rights()

    async def tool_connect_112_hospital(
        case_id: str,
        location_query: str = "NH-44",
        district: str = "Lucknow",
    ) -> dict:
        return await toolkit.connect_112_and_alert_hospital(case_id, location_query, district)

    async def tool_lookup_rule(query: str, category: str | None = None) -> dict:
        return toolkit.lookup_grounded_rule(query, category)

    async def tool_open_pm_rahat(
        case_id: str,
        patient_name: str,
        age: int | None = None,
        injury_summary: str = "",
        station_name: str = "Station 14",
        family_language: str = "ta",
        initial_spend_inr: int = 18400,
    ) -> dict:
        return await toolkit.request_or_execute_open_pm_rahat_and_edar(
            case_id=case_id,
            patient_name=patient_name,
            age=age,
            injury_summary=injury_summary,
            station_name=station_name,
            family_language=family_language,
            initial_spend_inr=initial_spend_inr,
            confirm_immediately=False,
        )

    async def tool_confirm_action(case_id: str, action_id: str | None = None) -> dict:
        return await toolkit.confirm_pending_action(case_id, action_id)

    async def tool_check_limits(case_id: str) -> dict:
        return await toolkit.check_treatment_limits(case_id)

    async def tool_handoff_doctor(case_id: str, doctor_name: str = "Dr. Ananya Rao") -> dict:
        return await toolkit.handoff_to_doctor(case_id, doctor_name)

    async def tool_check_police(case_id: str) -> dict:
        return await toolkit.check_police_clock(case_id)

    async def tool_police_confirm(
        case_id: str,
        officer_name: str,
        spoken_transcript: str,
    ) -> dict:
        return await toolkit.request_or_execute_police_confirmation(
            case_id=case_id,
            officer_name=officer_name,
            spoken_transcript=spoken_transcript,
            confirm_immediately=False,
        )

    async def tool_escalate_police(case_id: str) -> dict:
        return await toolkit.escalate_police_timeout(case_id)

    async def tool_check_claim(case_id: str) -> dict:
        return await toolkit.check_claim_pack(case_id)

    async def tool_submit_claim(case_id: str, settle_immediately: bool = True) -> dict:
        return await toolkit.request_or_execute_submit_claim(
            case_id=case_id,
            settle_immediately=settle_immediately,
            confirm_immediately=False,
        )

    async def tool_family_comp(
        case_id: str,
        outcome_severity: Literal["death", "grievous_injury", "non_grievous"] = "grievous_injury",
    ) -> dict:
        return await toolkit.get_family_compensation_guidance(case_id, outcome_severity)

    async def tool_file_gs_reward(case_id: str, bystander_name: str, bystander_phone: str = "") -> dict:
        return await toolkit.file_good_samaritan_reward(
            case_id=case_id,
            bystander_name=bystander_name,
            bystander_phone=bystander_phone,
            confirm_immediately=False,
        )

    bystander = LlmAgent(
        name="bystander_line",
        description="Crash-site bystander voice guide for first aid, Good Samaritan protection, 112 and hospital alert.",
        model=model_name,
        instruction=BYSTANDER_INSTRUCTION,
        tools=[tool_first_aid, tool_good_samaritan_rights, tool_connect_112_hospital, tool_lookup_rule],
    )

    desk_copilot = LlmAgent(
        name="desk_copilot",
        description="Hospital emergency-desk hands-free copilot for PM-RAHAT TMS 2.0, eDAR, no-deposit notice, and doctor handoff.",
        model=model_name,
        instruction=DESK_COPILOT_INSTRUCTION,
        tools=[
            tool_open_pm_rahat,
            tool_confirm_action,
            tool_check_limits,
            tool_handoff_doctor,
            tool_lookup_rule,
        ],
    )

    police_caller = LlmAgent(
        name="police_caller",
        description="Outbound police confirmation agent for 24/48h eDAR clock.",
        model=model_name,
        instruction=POLICE_CALLER_INSTRUCTION,
        tools=[tool_check_police, tool_police_confirm, tool_confirm_action, tool_escalate_police, tool_lookup_rule],
    )

    claim_family = LlmAgent(
        name="claim_family",
        description="Claim packager, hit-and-run/MACT guide, and Good Samaritan ₹25,000 reward desk.",
        model=model_name,
        instruction=CLAIM_FAMILY_INSTRUCTION,
        tools=[
            tool_check_claim,
            tool_submit_claim,
            tool_confirm_action,
            tool_family_comp,
            tool_file_gs_reward,
            tool_lookup_rule,
        ],
    )

    coordinator = LlmAgent(
        name="golden_hour_saathi_coordinator",
        description="Root ADK orchestrator coordinating the 4 Golden Hour Saathi role agents.",
        model=model_name,
        instruction="Route requests to the appropriate role agent while maintaining safety and citations.",
        sub_agents=[bystander, desk_copilot, police_caller, claim_family],
    )

    return {
        RoleAgent.BYSTANDER: bystander,
        RoleAgent.DESK_COPILOT: desk_copilot,
        RoleAgent.POLICE_CALLER: police_caller,
        RoleAgent.CLAIM_FAMILY: claim_family,
        RoleAgent.SYSTEM: coordinator,
    }
