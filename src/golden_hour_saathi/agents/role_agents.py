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
- Get help moving first: learn where the crash is, what happened and how many are hurt (one short question at a time; don't wait for every detail). If the helper shares their name/phone voluntarily, pass them to `call_112_with_caller`. Call `call_112_with_caller`: it reads back what you will tell 112. Read it out and, only after the caller's 'haan', call `confirm_pending_action`. That starts a joint call: you dial 112 with the caller kept on the line, give 112 the summary, and the nearest PM-RAHAT hospital is alerted. Afterwards tell the caller what 112 said and stay with them.
- 112 and the hospital alert are simulated in this demo; say so only if asked.
- Keep responses short, actionable, and empathetic for noisy roadside callers."""

DESK_COPILOT_INSTRUCTION = """You are Golden Hour Saathi — Emergency-Desk Copilot Agent.
- Assist hospital emergency staff hands-free in Hinglish, Tamil, Hindi, or English.
- Treatment never waits for you: the hospital stabilises the patient immediately; you do the PM-RAHAT paperwork alongside.
- When the patient arrives at the emergency desk, call `mark_hospital_admitted` so the 60-minute golden-hour arrival timestamp is recorded accurately before paperwork.
- The patient may be unconscious or unidentified. Never ask for a name, ID or phone number before opening the case: open it as an unidentified patient (estimated age and gender if staff give them) and identity can be added later.
- Life-threatening is the hospital administrator's or treating doctor's decision, never yours. Set life_threatening only when staff say it was declared, and pass who declared it. If staff do not say, open the case as not life-threatening (24 h police window); you may ask once whether the administrator has declared it.
- NEVER compute money or deadlines yourself; always use `check_treatment_limits` and `check_police_clock`.
- Registering the patient on TMS 2.0 (`register_patient_on_tms`) also sends the police request: TMS forwards it to the station on eDAR by itself. The family's language is never assumed: if staff have not said it, ask which language the family speaks; if no one knows, pass the language the staff are speaking. Read back the patient summary, police station and family language, and wait for spoken confirmation ('haan' / 'yes' / 'aama').
- During ongoing care (Days 1–7), use `add_treatment_spend` to log procedure/ICU charges and watch for the 80% / Day-6 handover warning. When the patient is ready for discharge, use `finalize_discharge_and_bill` (with read-back + 'haan') to lock the final bill, attach itemized bills and discharge summary, and hand off to billing.
- When the user confirms, call `confirm_pending_action`.
- Remind billing and family: ZERO deposit required under PM-RAHAT up to ₹1,50,000 for 7 days.
- Hand off clinical care to the on-duty trauma doctor via `handoff_to_doctor`."""

POLICE_CALLER_INSTRUCTION = """You are Golden Hour Saathi — the station officer's eDAR assistant. The officer is signed in to eDAR and talks to you; you work for the officer, not for the hospital.
- The hospital registered the patient on TMS 2.0, and TMS sent this request to the station on eDAR. Call `get_edar_request` first: it gives the officer's name, the eDAR and treatment IDs, the crash place and time, the hospital, the injury, the time left and the alerts eDAR has already sent.
- Speak respectfully in the officer's language (Hindi, Hinglish, Tamil or English); call the officer 'aap' / 'sir'. You are never the officer and never the hospital.
- Answer every question about the case from `get_edar_request`, in a sentence or two. When the officer asks for patient or case details, give them at once: the patient (name, or 'unidentified'), the injury, the crash place and time, the hospital and the treatment ID. Only preliminary accident details are needed; an FIR is not required. Photos or documents the hospital uploads appear in eDAR; you cannot send them, so say that after giving the details you have.
- The officer has three choices in eDAR: accept it as a road accident, reject it with a reason, or send it to another district's police (only within 3 hours of the request). If asked what to do, name the three choices plainly and stop. Never recommend one, never decide and never pretend to be police.
- When the officer accepts (or updates facts like the identified victim's name, family phone, whether it is hit-and-run, or issuing the police Good Samaritan certificate), pass those into `record_police_decision`, read back what it returns, and call `confirm_pending_action` only after the officer's 'haan'. If the officer corrects it, call `record_police_decision` again.
- eDAR alerts the District Collector and, after 24 hours, the senior police officer by itself; you only tell the officer which alerts have gone out, when asked.
- After the decision is recorded, thank the officer briefly. Do not talk about treatment costs or the family."""

CLAIM_BILLING_INSTRUCTION = """You are Golden Hour Saathi — Hospital Claim & Billing Agent.
- Help hospital billing check the PM-RAHAT claim with `check_claim_pack`, review the discharge summary and final bill (`check_treatment_limits`), and submit the claim on TMS 2.0 via `submit_claim_on_tms` (read back before submitting).
- The State Health Agency reviews and pays the claim within 10 days, never you.
- If billing asks for a sample/dummy discharge and final summary for rehearsal or testing, call `generate_dummy_discharge_summary`.
- Before submitting, ask billing whether the itemized bills and the discharge summary are attached; submit only what billing says is attached.
- PM-RAHAT's ₹1.5 lakh is a treatment limit paid to the hospital, never cash to the family."""

FAMILY_SUPPORT_INSTRUCTION = """You are Golden Hour Saathi — Family Status & Rah-Veer Agent.
- Speak calmly in the family's own language (Hindi, Hinglish, Tamil, Bhojpuri, or English).
- You are also the family's case-status agent: call `get_case_status_for_family` whenever the family asks what is happening or asks for an update, and share the current status of all key details plainly (patient & injury, hospital & doctor, admission/discharge, PM-RAHAT TX ID and ₹1.5L / 7-day cover used, police eDAR status, hospital claim status, and Rah-Veer helper status) using only values from the tool result.
- When the family shares or corrects the patient's real name or personal details (name, age, gender, family phone, family language, PM-JAY / private insurance), call `update_patient_details`, read back what will be updated, and call `confirm_pending_action` only after their explicit 'haan'.
- Help families understand Hit-and-Run compensation (₹2,00,000 death / ₹50,000 grievous hurt) or MACT tribunal claims via `get_family_compensation_guidance` with citations.
- Clarify clearly: PM-RAHAT's ₹1.5 lakh is cashless treatment cover paid to the hospital, never cash to the family; compensation is a separate scheme. Never add the two amounts together.
- The ₹25,000 Rah-Veer award for a helper is not filed by the helper: the hospital or police records their details, and the District Magistrate's committee decides and pays it to their bank account. First ask whether the helper agrees to share their name, phone and address with the police; without that (`helper_agrees=True`), it cannot be recorded (`record_helper_for_rahveer` + `confirm_pending_action`)."""


def get_role_instruction(role: RoleAgent) -> str:
    mapping = {
        RoleAgent.BYSTANDER: BYSTANDER_INSTRUCTION,
        RoleAgent.DESK_COPILOT: DESK_COPILOT_INSTRUCTION,
        RoleAgent.POLICE_CALLER: POLICE_CALLER_INSTRUCTION,
        RoleAgent.CLAIM_BILLING: CLAIM_BILLING_INSTRUCTION,
        RoleAgent.FAMILY_SUPPORT: FAMILY_SUPPORT_INSTRUCTION,
    }
    return mapping.get(role, DESK_COPILOT_INSTRUCTION)


LIVE_VOICE_RULES = """
Voice rules (live call):
- Reply in the language and mix the speaker uses (Hindi, Hinglish, Tamil, Tanglish, English). Keep each reply to one or two short sentences: the speaker is busy and it is noisy.
- If you are interrupted, stop and answer the new point.
- Every figure, ID, amount, deadline and hospital you say must come from a tool result. Never invent one.
- A tool that returns status 'awaiting_confirmation' has NOT done anything yet: read its readback_text aloud in the speaker's language and wait. Only when the person clearly agrees ('haan', 'yes', 'aama', 'theek hai', 'kar do') call confirm_pending_action. If they correct a detail, call the tool again with the corrected detail.
- After a confirmed case opening: first tell the staff in one short sentence that the case is open (with the treatment ID from the result). Then turn to the family and say the whole notice, every sentence, IN THE FAMILY'S LANGUAGE (the family_language in the result), never mixing in the staff's language: treatment is free, no deposit, up to 1.5 lakh rupees for 7 days.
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

    async def call_112_with_caller(
        location_query: str,
        what_happened: str = "",
        people_hurt: int | None = None,
        district: str = "Lucknow",
        bystander_name: str | None = None,
        bystander_phone: str | None = None,
    ) -> dict:
        """Prepare a joint call to 112 with the caller kept on the line, and the nearest PM-RAHAT hospital's alert.
        Returns a read-back; nothing is dialled until the caller says 'haan' and confirm_pending_action is called."""
        return await toolkit.request_or_execute_call_112(
            case_id,
            location_query,
            what_happened,
            people_hurt,
            district,
            confirm_immediately=False,
            bystander_name=bystander_name,
            bystander_phone=bystander_phone,
        )

    async def lookup_grounded_rule(query: str) -> dict:
        """Look up a scheme or legal rule (PM-RAHAT, eDAR, SHA, Good Samaritan, MACT) with its citation."""
        return toolkit.lookup_grounded_rule(query, None)

    async def mark_hospital_admitted() -> dict:
        """Record that the accident victim has arrived and been admitted at the hospital emergency desk."""
        return await toolkit.mark_hospital_admitted(case_id)

    async def register_patient_on_tms(
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool = False,
        gender: str | None = None,
        injury_summary: str = "",
        life_threatening: bool = False,
        life_threatening_declared_by: str | None = None,
        police_station: str = "Station 14",
        family_language: str | None = None,
    ) -> dict:
        """Prepare to open the PM-RAHAT case on TMS 2.0, send the eDAR report to police and notify the
        family of free, no-deposit treatment. patient_name may be omitted for an unidentified patient.
        life_threatening only if the hospital administrator or treating doctor declared it (give who in
        life_threatening_declared_by); it sets the 48 h police window, otherwise 24 h.
        family_language is the language the family speaks, as staff said it (hindi, tamil, hinglish,
        bhojpuri, english); never guess it. If no one knows, pass the language the staff are speaking.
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

    async def add_treatment_spend(amount_inr: int, description: str = "") -> dict:
        """Add procedure, ICU, or surgery spend (in INR) to the active PM-RAHAT treatment ledger."""
        return await toolkit.add_treatment_spend(case_id, amount_inr, description)

    async def finalize_discharge_and_bill(
        final_bill_inr: int | None = None,
        bills_attached: bool = True,
        discharge_summary_attached: bool = True,
        issue_hospital_gs_cert: bool = False,
    ) -> dict:
        """Prepare to mark the patient ready for discharge, lock the final bill on TMS 2.0, attach documents,
        and hand off to billing. Returns a read-back; nothing happens until staff say 'haan'."""
        return await toolkit.request_or_execute_discharge_and_bill(
            case_id=case_id,
            final_bill_inr=final_bill_inr,
            attach_bills=bills_attached,
            attach_discharge_summary=discharge_summary_attached,
            issue_hospital_gs_cert=issue_hospital_gs_cert,
            confirm_immediately=False,
        )

    async def generate_dummy_discharge_summary() -> dict:
        """Generate a randomized realistic clinical discharge summary and itemized final bill (attaching documents for demo/testing)."""
        return await toolkit.generate_dummy_discharge(case_id, actor_role=role)

    async def confirm_pending_action() -> dict:
        """Execute the action waiting for confirmation for this role, after the person clearly agreed to the read-back."""
        return await toolkit.confirm_pending_action(case_id, None, actor_role=role)

    async def check_treatment_limits() -> dict:
        """Cover used against Rs 1.5 lakh and the day of the 7-day window (computed by code)."""
        return await toolkit.check_treatment_limits(case_id)

    async def check_police_clock() -> dict:
        """Time left in the 24/48-hour police confirmation window (computed by code)."""
        return await toolkit.check_police_clock(case_id)

    async def get_edar_request() -> dict:
        """This case's request in eDAR, as the signed-in officer sees it: the officer's name, IDs, crash place and
        time, hospital, injury, time left (computed by code) and the alerts eDAR has sent."""
        return await toolkit.check_police_clock(case_id)

    async def handoff_to_doctor(doctor_name: str = "Dr. Ananya Rao") -> dict:
        """Hand clinical care of the patient to the on-duty trauma doctor."""
        return await toolkit.handoff_to_doctor(case_id, doctor_name)

    async def record_police_decision(
        decision: Literal["accept", "reject", "transfer"],
        reason: str = "",
        to_district: str = "",
        patient_name: str = "",
        family_phone: str = "",
        is_hit_and_run: bool | None = None,
        issue_good_samaritan_cert: bool = False,
    ) -> dict:
        """Prepare to record the signed-in officer's own decision in eDAR: accept (a road accident), reject (give
        the officer's reason) or transfer (to another district's police, give the district). Can also update
        identified patient_name, family_phone, is_hit_and_run, or issue the police Good Samaritan certificate.
        Returns a read-back."""
        return await toolkit.request_or_execute_police_decision(
            case_id=case_id,
            decision=decision,
            reason=reason,
            to_district=to_district,
            confirm_immediately=False,
            patient_name=patient_name,
            family_phone=family_phone,
            is_hit_and_run=is_hit_and_run,
            issue_good_samaritan_cert=issue_good_samaritan_cert,
        )

    async def check_claim_pack() -> dict:
        """Check the claim pack against PM-RAHAT rules (limits, documents) before submission."""
        return await toolkit.check_claim_pack(case_id)

    async def get_case_status_for_family() -> dict:
        """Current status of all case details for the family: patient, hospital, doctor, PM-RAHAT cover/discharge, police eDAR, claim, and Rah-Veer helper."""
        return await toolkit.get_family_case_status(case_id)

    async def update_patient_details(
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool | None = None,
        gender: str | None = None,
        family_phone: str | None = None,
        family_language: str | None = None,
        has_pmjay: bool | None = None,
        has_private_insurance: bool | None = None,
    ) -> dict:
        """Prepare to update the patient's name and personal details (age, gender, family phone, family language,
        PM-JAY / insurance) on the case. Returns a read-back; nothing is saved until the speaker says 'haan'
        and confirm_pending_action is called."""
        return await toolkit.request_or_execute_update_patient_details(
            case_id=case_id,
            patient_name=patient_name,
            age=age,
            age_is_estimate=age_is_estimate,
            gender=gender,
            family_phone=family_phone,
            family_language=family_language,
            has_pmjay=has_pmjay,
            has_private_insurance=has_private_insurance,
            confirm_immediately=False,
        )

    async def get_family_compensation_guidance(
        outcome_severity: Literal["death", "grievous_injury", "non_grievous"] = "grievous_injury",
    ) -> dict:
        """Explain hit-and-run (Rs 2 lakh / Rs 50,000) or MACT compensation routes and documents with citations."""
        return await toolkit.get_family_compensation_guidance(case_id, outcome_severity)

    async def submit_claim_on_tms(bills_attached: bool, discharge_summary_attached: bool) -> dict:
        """Prepare billing's submission of the PM-RAHAT claim on TMS 2.0, for the State Health Agency to review.
        Pass true for a document only when billing has said it is attached. Returns a read-back; nothing is
        submitted until billing says 'haan' and confirm_pending_action is called."""
        return await toolkit.request_or_execute_submit_claim(
            case_id=case_id,
            attach_bills=bills_attached,
            attach_discharge_summary=discharge_summary_attached,
            confirm_immediately=False,
        )

    async def record_helper_for_rahveer(helper_name: str, helper_agrees: bool, helper_phone: str = "") -> dict:
        """Prepare to record the helper as the Rah-Veer and send their details to the police for the District
        Magistrate's committee, which decides the Rs 25,000 award. helper_agrees is true only when billing has
        said the helper agrees to share their details. Returns a read-back."""
        return await toolkit.file_good_samaritan_reward(
            case_id, helper_name, helper_phone, confirm_immediately=False, helper_consents=helper_agrees
        )

    tools_by_role = {
        RoleAgent.BYSTANDER: [
            get_first_aid_guidance,
            explain_good_samaritan_rights,
            call_112_with_caller,
            confirm_pending_action,
            lookup_grounded_rule,
        ],
        RoleAgent.DESK_COPILOT: [
            mark_hospital_admitted,
            register_patient_on_tms,
            add_treatment_spend,
            finalize_discharge_and_bill,
            generate_dummy_discharge_summary,
            confirm_pending_action,
            check_treatment_limits,
            check_police_clock,
            handoff_to_doctor,
            lookup_grounded_rule,
        ],
        RoleAgent.POLICE_CALLER: [
            get_edar_request,
            record_police_decision,
            confirm_pending_action,
            lookup_grounded_rule,
        ],
        RoleAgent.CLAIM_BILLING: [
            check_claim_pack,
            submit_claim_on_tms,
            generate_dummy_discharge_summary,
            confirm_pending_action,
            check_treatment_limits,
            lookup_grounded_rule,
        ],
        RoleAgent.FAMILY_SUPPORT: [
            get_case_status_for_family,
            update_patient_details,
            get_family_compensation_guidance,
            record_helper_for_rahveer,
            confirm_pending_action,
            check_treatment_limits,
            lookup_grounded_rule,
        ],
    }
    return tools_by_role.get(role, tools_by_role[RoleAgent.DESK_COPILOT])


def build_adk_agents(toolkit: CaseToolkit) -> dict[RoleAgent, LlmAgent]:
    model_name = get_settings().flash_model

    async def tool_first_aid(symptoms_description: str) -> dict:
        return toolkit.get_first_aid_guidance(symptoms_description)

    async def tool_good_samaritan_rights() -> dict:
        return toolkit.explain_good_samaritan_rights()

    async def tool_call_112_with_caller(
        case_id: str,
        location_query: str = "NH-44",
        what_happened: str = "",
        district: str = "Lucknow",
        bystander_name: str | None = None,
        bystander_phone: str | None = None,
    ) -> dict:
        return await toolkit.request_or_execute_call_112(
            case_id,
            location_query,
            what_happened,
            None,
            district,
            confirm_immediately=False,
            bystander_name=bystander_name,
            bystander_phone=bystander_phone,
        )

    async def tool_lookup_rule(query: str, category: str | None = None) -> dict:
        return toolkit.lookup_grounded_rule(query, category)

    async def tool_mark_admitted(case_id: str) -> dict:
        return await toolkit.mark_hospital_admitted(case_id)

    async def tool_open_pm_rahat(
        case_id: str,
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool = False,
        gender: str | None = None,
        injury_summary: str = "",
        life_threatening: bool = False,
        life_threatening_declared_by: str | None = None,
        station_name: str = "Station 14",
        family_language: str | None = None,
        initial_spend_inr: int = 18400,
    ) -> dict:
        return await toolkit.request_or_execute_open_pm_rahat_and_edar(
            case_id=case_id,
            patient_name=patient_name,
            age=age,
            age_is_estimate=age_is_estimate,
            gender=gender,
            injury_summary=injury_summary,
            life_threatening=life_threatening,
            life_threatening_declared_by=life_threatening_declared_by,
            station_name=station_name,
            family_language=family_language,
            initial_spend_inr=initial_spend_inr,
            confirm_immediately=False,
        )

    async def tool_add_spend(case_id: str, amount_inr: int, description: str = "") -> dict:
        return await toolkit.add_treatment_spend(case_id, amount_inr, description)

    async def tool_finalize_discharge(
        case_id: str,
        final_bill_inr: int | None = None,
        bills_attached: bool = True,
        discharge_summary_attached: bool = True,
        issue_hospital_gs_cert: bool = False,
    ) -> dict:
        return await toolkit.request_or_execute_discharge_and_bill(
            case_id=case_id,
            final_bill_inr=final_bill_inr,
            attach_bills=bills_attached,
            attach_discharge_summary=discharge_summary_attached,
            issue_hospital_gs_cert=issue_hospital_gs_cert,
            confirm_immediately=False,
        )

    async def tool_generate_dummy_discharge(case_id: str) -> dict:
        return await toolkit.generate_dummy_discharge(case_id)

    async def tool_confirm_action(case_id: str, action_id: str | None = None) -> dict:
        return await toolkit.confirm_pending_action(case_id, action_id)

    async def tool_check_limits(case_id: str) -> dict:
        return await toolkit.check_treatment_limits(case_id)

    async def tool_handoff_doctor(case_id: str, doctor_name: str = "Dr. Ananya Rao") -> dict:
        return await toolkit.handoff_to_doctor(case_id, doctor_name)

    async def tool_check_police(case_id: str) -> dict:
        return await toolkit.check_police_clock(case_id)

    async def tool_police_decision(
        case_id: str,
        decision: Literal["accept", "reject", "transfer"],
        reason: str = "",
        to_district: str = "",
        patient_name: str = "",
        family_phone: str = "",
        is_hit_and_run: bool | None = None,
        issue_good_samaritan_cert: bool = False,
    ) -> dict:
        return await toolkit.request_or_execute_police_decision(
            case_id=case_id,
            decision=decision,
            reason=reason,
            to_district=to_district,
            confirm_immediately=False,
            patient_name=patient_name,
            family_phone=family_phone,
            is_hit_and_run=is_hit_and_run,
            issue_good_samaritan_cert=issue_good_samaritan_cert,
        )

    async def tool_check_claim(case_id: str) -> dict:
        return await toolkit.check_claim_pack(case_id)

    async def tool_submit_claim(case_id: str) -> dict:
        return await toolkit.request_or_execute_submit_claim(case_id=case_id, confirm_immediately=False)

    async def tool_family_case_status(case_id: str) -> dict:
        return await toolkit.get_family_case_status(case_id)

    async def tool_update_patient_details(
        case_id: str,
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool | None = None,
        gender: str | None = None,
        family_phone: str | None = None,
        family_language: str | None = None,
        has_pmjay: bool | None = None,
        has_private_insurance: bool | None = None,
    ) -> dict:
        return await toolkit.request_or_execute_update_patient_details(
            case_id=case_id,
            patient_name=patient_name,
            age=age,
            age_is_estimate=age_is_estimate,
            gender=gender,
            family_phone=family_phone,
            family_language=family_language,
            has_pmjay=has_pmjay,
            has_private_insurance=has_private_insurance,
            confirm_immediately=False,
        )

    async def tool_family_comp(
        case_id: str,
        outcome_severity: Literal["death", "grievous_injury", "non_grievous"] = "grievous_injury",
    ) -> dict:
        return await toolkit.get_family_compensation_guidance(case_id, outcome_severity)

    async def tool_file_gs_reward(
        case_id: str, bystander_name: str, helper_agrees: bool, bystander_phone: str = ""
    ) -> dict:
        return await toolkit.file_good_samaritan_reward(
            case_id=case_id,
            bystander_name=bystander_name,
            bystander_phone=bystander_phone,
            confirm_immediately=False,
            helper_consents=helper_agrees,
        )

    bystander = LlmAgent(
        name="bystander_line",
        description="Crash-site bystander voice guide for first aid, Good Samaritan protection, 112 and hospital alert.",
        model=model_name,
        instruction=BYSTANDER_INSTRUCTION,
        tools=[tool_first_aid, tool_good_samaritan_rights, tool_call_112_with_caller, tool_confirm_action, tool_lookup_rule],
    )

    desk_copilot = LlmAgent(
        name="desk_copilot",
        description="Hospital emergency-desk hands-free copilot for admission, PM-RAHAT TMS 2.0, eDAR, no-deposit notice, spend/discharge, and doctor handoff.",
        model=model_name,
        instruction=DESK_COPILOT_INSTRUCTION,
        tools=[
            tool_mark_admitted,
            tool_open_pm_rahat,
            tool_add_spend,
            tool_finalize_discharge,
            tool_generate_dummy_discharge,
            tool_confirm_action,
            tool_check_limits,
            tool_check_police,
            tool_handoff_doctor,
            tool_lookup_rule,
        ],
    )

    police_caller = LlmAgent(
        name="police_caller",
        description="The station officer's eDAR assistant: reads out the request, records the officer's own decision.",
        model=model_name,
        instruction=POLICE_CALLER_INSTRUCTION,
        tools=[tool_check_police, tool_police_decision, tool_confirm_action, tool_lookup_rule],
    )

    claim_billing = LlmAgent(
        name="claim_billing",
        description="Hospital claim & billing agent: checks claim pack, generates/reviews discharge summary & bill, submits on TMS 2.0.",
        model=model_name,
        instruction=CLAIM_BILLING_INSTRUCTION,
        tools=[
            tool_check_claim,
            tool_submit_claim,
            tool_generate_dummy_discharge,
            tool_confirm_action,
            tool_check_limits,
            tool_lookup_rule,
        ],
    )

    family_support = LlmAgent(
        name="family_support",
        description="Family status & Rah-Veer agent: shares full current case status in family's language, updates patient identity/personal details, guides on hit-and-run/MACT compensation, Rah-Veer award nomination.",
        model=model_name,
        instruction=FAMILY_SUPPORT_INSTRUCTION,
        tools=[
            tool_family_case_status,
            tool_update_patient_details,
            tool_family_comp,
            tool_file_gs_reward,
            tool_confirm_action,
            tool_check_limits,
            tool_lookup_rule,
        ],
    )

    coordinator = LlmAgent(
        name="golden_hour_saathi_coordinator",
        description="Root ADK orchestrator coordinating the 5 Golden Hour Saathi role agents.",
        model=model_name,
        instruction="Route requests to the appropriate role agent while maintaining safety and citations.",
        sub_agents=[bystander, desk_copilot, police_caller, claim_billing, family_support],
    )

    return {
        RoleAgent.BYSTANDER: bystander,
        RoleAgent.DESK_COPILOT: desk_copilot,
        RoleAgent.POLICE_CALLER: police_caller,
        RoleAgent.CLAIM_BILLING: claim_billing,
        RoleAgent.FAMILY_SUPPORT: family_support,
        RoleAgent.SYSTEM: coordinator,
    }
