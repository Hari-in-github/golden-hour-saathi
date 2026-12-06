from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from golden_hour_saathi.domain.models import AccidentCase, AuditEvent, RoleAgent, utc_now


class AgentCard(BaseModel):
    agent_id: str
    name: str
    role: RoleAgent
    description: str
    languages: list[str]
    capabilities: list[str]
    a2a_protocol_version: str = "0.2"
    # Not registered yet: registration needs a Gemini Enterprise Standard or Plus app (see README).
    registered_in_gemini_enterprise: bool = False


class A2AHandoffEnvelope(BaseModel):
    handoff_id: str = Field(default_factory=lambda: f"A2A-{uuid.uuid4().hex[:8].upper()}")
    case_id: str
    from_agent: RoleAgent
    to_agent: RoleAgent
    reason: str
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


def get_agent_registry() -> list[AgentCard]:
    return [
        AgentCard(
            agent_id="saathi-bystander-line",
            name="Bystander Line Agent",
            role=RoleAgent.BYSTANDER,
            description=(
                "Guides crash-site callers in Hindi/Tamil/Hinglish with approved non-diagnostic "
                "first aid, Good Samaritan MV Act §134A rights, a joint call to 112 with the caller on "
                "the line (after the caller's 'haan'), and the nearest PM-RAHAT hospital's alert."
            ),
            languages=["hi", "ta", "hi-en", "bho", "en"],
            capabilities=["first_aid_protocol", "good_samaritan_rights", "hospital_lookup", "112_joint_call"],
        ),
        AgentCard(
            agent_id="saathi-desk-copilot",
            name="Emergency-Desk Copilot Agent",
            role=RoleAgent.DESK_COPILOT,
            description=(
                "Hands-free hospital desk copilot that reads back details before opening TMS 2.0 "
                "cases, dispatches eDAR to police, notifies family 'no deposit', tracks ₹1.5L/7d, "
                "and hands off to the trauma doctor."
            ),
            languages=["hi-en", "ta", "hi", "en"],
            capabilities=["tms_registration", "no_deposit_notice", "limit_tracker", "doctor_handoff"],
        ),
        AgentCard(
            agent_id="saathi-police-caller",
            name="Officer's eDAR Assistant",
            role=RoleAgent.POLICE_CALLER,
            description=(
                "Works for the station officer signed in to eDAR: reads out the request TMS 2.0 sent, answers "
                "questions about the case, and records the officer's own decision (accept, reject, or send to "
                "another district) after the officer's 'haan'."
            ),
            languages=["hi", "hi-en", "ta", "en"],
            capabilities=["edar_request_readout", "officer_decision_readback", "police_clock"],
        ),
        AgentCard(
            agent_id="saathi-claim-billing",
            name="Claim & Billing Agent",
            role=RoleAgent.CLAIM_BILLING,
            description=(
                "Checks claim packs, discharge summaries, and itemized bills against PM-RAHAT rules "
                "before hospital billing submits them on TMS 2.0 to the State Health Agency."
            ),
            languages=["en", "hi-en", "hi", "ta"],
            capabilities=["claim_check", "discharge_summary_generator", "tms_claim_submit", "limit_tracker"],
        ),
        AgentCard(
            agent_id="saathi-family-support",
            name="Family Status & Rah-Veer Agent",
            role=RoleAgent.FAMILY_SUPPORT,
            description=(
                "Informs accident victims' families in their own language of the current status of all case details "
                "(patient, hospital, treatment cover, police eDAR, claim), updates patient identity and personal "
                "details after 'haan', explains hit-and-run (₹2L/₹50k) or MACT compensation vs zero-deposit hospital "
                "cover, and records consented helpers for the ₹25,000 Rah-Veer award."
            ),
            languages=["hi", "ta", "hi-en", "bho", "en"],
            capabilities=[
                "case_status_briefing",
                "patient_identity_update",
                "hit_and_run_mact",
                "rahveer_award_route",
                "family_language_guidance",
            ],
        ),
        AgentCard(
            agent_id="saathi-staff-copilot",
            name="District & Hospital Copilot",
            role=RoleAgent.STAFF_COPILOT,
            description=(
                "Natural-language analytics & policy copilot for hospital and district officials "
                "with live timeout alerts and cited circulars."
            ),
            languages=["en", "hi-en", "hi", "ta"],
            capabilities=["district_funnel_qa", "bottleneck_alerts", "cited_policy_search"],
        ),
    ]


def build_a2a_handoff(
    case: AccidentCase,
    from_agent: RoleAgent,
    to_agent: RoleAgent,
    reason: str,
    payload: dict[str, Any] | None = None,
) -> tuple[A2AHandoffEnvelope, AuditEvent]:
    envelope = A2AHandoffEnvelope(
        case_id=case.case_id,
        from_agent=from_agent,
        to_agent=to_agent,
        reason=reason,
        payload=payload or {},
    )
    event = AuditEvent(
        event_id=f"EVT-{uuid.uuid4().hex[:8].upper()}",
        case_id=case.case_id,
        actor_role=from_agent,
        action=f"a2a_handoff_to_{to_agent.value}",
        detail=f"Agent handoff {envelope.handoff_id}: {from_agent.value} -> {to_agent.value} ({reason})",
        confirmed_by_human=True,
        metadata={"handoff_id": envelope.handoff_id, "payload": envelope.payload},
    )
    case.audit_log.append(event)
    return envelope, event
