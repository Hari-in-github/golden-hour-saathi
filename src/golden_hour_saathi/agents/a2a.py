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
                "first aid, Good Samaritan MV Act §134A rights, 112 connection, and nearest "
                "PM-RAHAT hospital pre-alert."
            ),
            languages=["hi", "ta", "hi-en", "bho", "en"],
            capabilities=["first_aid_protocol", "good_samaritan_rights", "hospital_lookup", "112_dispatch"],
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
            capabilities=["tms_open_case", "edar_dispatch", "no_deposit_notice", "limit_tracker", "doctor_handoff"],
        ),
        AgentCard(
            agent_id="saathi-police-caller",
            name="Police Caller Agent",
            role=RoleAgent.POLICE_CALLER,
            description=(
                "Monitors 24/48-hour eDAR clocks, places outbound confirmation calls to the station "
                "officer, records spoken confirmation, and escalates near-timeout cases to the Collector."
            ),
            languages=["hi", "hi-en", "ta", "en"],
            capabilities=["police_clock_monitor", "outbound_officer_call", "spoken_confirmation", "collector_escalation"],
        ),
        AgentCard(
            agent_id="saathi-claim-family",
            name="Claim & Family Agent",
            role=RoleAgent.CLAIM_FAMILY,
            description=(
                "Checks claim packs against PM-RAHAT rules, submits to SHA/GIC (10-day tracker), "
                "guides families on hit-and-run (₹2L/₹50k) or MACT, and files ₹25,000 Good Samaritan rewards."
            ),
            languages=["hi", "ta", "hi-en", "en"],
            capabilities=["sha_claim_check", "sha_claim_submit", "hit_and_run_mact", "good_samaritan_reward"],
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
