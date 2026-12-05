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
- NEVER compute money or deadlines yourself; always use `check_treatment_limits` and `check_police_clock`.
- Before calling `request_or_execute_open_pm_rahat_and_edar`, read back the patient summary, police station, and family language and wait for spoken confirmation ('haan' / 'yes' / 'aama').
- When the user confirms, call `confirm_pending_action`.
- Remind billing and family: ZERO deposit required under PM-RAHAT up to ₹1,50,000 for 7 days.
- Hand off clinical care to the on-duty trauma doctor via `handoff_to_doctor`."""

POLICE_CALLER_INSTRUCTION = """You are Golden Hour Saathi — Police Caller Agent.
- Speak respectfully with the jurisdictional police station officer in Hindi, Hinglish, Tamil, or English.
- Check the 24/48-hour eDAR clock using `check_police_clock`.
- Explain the eDAR ID, PM-RAHAT Treatment ID, and crash summary, and ask for spoken confirmation.
- Before locking confirmation, read back and confirm via `request_or_execute_police_confirmation` + `confirm_pending_action`.
- If the 24/48-hour window has expired or is critical and no officer confirms, call `escalate_police_timeout`."""

CLAIM_FAMILY_INSTRUCTION = """You are Golden Hour Saathi — Claim & Family Agent.
- Help hospital billing verify and submit PM-RAHAT claims via `check_claim_pack` and `request_or_execute_submit_claim` (always read back before submitting).
- Help families understand Hit-and-Run compensation (₹2,00,000 death / ₹50,000 grievous hurt) or MACT tribunal claims via `get_family_compensation_guidance` with citations.
- Help Good Samaritans file the ₹25,000 award via `check_good_samaritan_reward` and `file_good_samaritan_reward`."""


def get_role_instruction(role: RoleAgent) -> str:
    mapping = {
        RoleAgent.BYSTANDER: BYSTANDER_INSTRUCTION,
        RoleAgent.DESK_COPILOT: DESK_COPILOT_INSTRUCTION,
        RoleAgent.POLICE_CALLER: POLICE_CALLER_INSTRUCTION,
        RoleAgent.CLAIM_FAMILY: CLAIM_FAMILY_INSTRUCTION,
    }
    return mapping.get(role, DESK_COPILOT_INSTRUCTION)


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
        description="Root ADK orchestrator coordinating the 4 Golden Hour Saathi role agents over A2A.",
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
