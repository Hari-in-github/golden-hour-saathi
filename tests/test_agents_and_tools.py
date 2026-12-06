from __future__ import annotations

from pathlib import Path

from golden_hour_saathi.agents import (
    AgentOrchestrator,
    CaseToolkit,
    StaffCopilot,
    get_agent_registry,
    is_affirmative_confirmation,
)
from golden_hour_saathi.agents.role_agents import build_adk_agents
from golden_hour_saathi.domain.models import FunnelStage, LanguageCode, RoleAgent
from golden_hour_saathi.storage import SQLiteCaseRepository


def test_agent_registry_and_adk_agents_construct() -> None:
    registry = get_agent_registry()
    roles = {c.role for c in registry}
    assert {
        RoleAgent.BYSTANDER,
        RoleAgent.DESK_COPILOT,
        RoleAgent.POLICE_CALLER,
        RoleAgent.CLAIM_FAMILY,
        RoleAgent.STAFF_COPILOT,
    }.issubset(roles)

    assert is_affirmative_confirmation("Haan kar do") is True
    assert is_affirmative_confirmation("Aama") is True
    assert is_affirmative_confirmation("No wait") is False


async def test_adk_agent_graph_builds(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "adk.db")
    await repo.init()
    toolkit = CaseToolkit(repo)
    agents = build_adk_agents(toolkit)
    assert RoleAgent.BYSTANDER in agents
    assert RoleAgent.SYSTEM in agents
    assert len(agents[RoleAgent.SYSTEM].sub_agents) == 4


async def test_full_5_step_multi_agent_flow_with_readback_gate(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "flow.db")
    await repo.init()
    orch = AgentOrchestrator(repo)
    cid = "CASE-DEMO-FLOW"

    # 1. Bystander calls in Hinglish over bleeding
    t1 = await orch.handle_turn(
        RoleAgent.BYSTANDER,
        cid,
        "Highway pe accident hua hai, aadmi ko khoon bahut beh raha hai!",
        prefer_live_adk=False,
    )
    assert t1.language == LanguageCode.HINGLISH
    assert "112" in t1.reply_text
    assert t1.pending_action is not None and t1.handoff is None  # 112 is called only after the caller's haan
    assert len(t1.citations) >= 1
    c_before_call = await repo.get_case(cid)
    assert c_before_call is not None and not c_before_call.emergency_112_connected
    t1_conf = await orch.handle_turn(RoleAgent.BYSTANDER, cid, "Haan, call karo", prefer_live_adk=False)
    assert t1_conf.handoff is not None
    assert t1_conf.handoff.to_agent == RoleAgent.DESK_COPILOT

    # 2. Bystander asks about police fear
    t2 = await orch.handle_turn(
        RoleAgent.BYSTANDER,
        cid,
        "Police case mein phas toh nahi jaunga?",
        prefer_live_adk=False,
    )
    assert "134A" in t2.reply_text

    # 3. Desk Copilot read-back gate (must NOT open TMS before confirmation)
    t3 = await orch.handle_turn(
        RoleAgent.DESK_COPILOT,
        cid,
        "Patient Ramesh Kumar age 35 bike crash NH-44, family speaks Tamil",
        prefer_live_adk=False,
    )
    assert t3.pending_action is not None
    c_before = await repo.get_case(cid)
    assert c_before is not None
    assert c_before.treatment.pm_rahat_tx_id is None

    # 3b. Staff confirms ("Haan") -> TMS 2.0 + eDAR + Tamil no-deposit + A2A handoff to Police Caller
    t3_conf = await orch.handle_turn(
        RoleAgent.DESK_COPILOT,
        cid,
        "Haan, confirm kar do",
        prefer_live_adk=False,
    )
    assert t3_conf.handoff is not None
    assert t3_conf.handoff.to_agent == RoleAgent.POLICE_CALLER
    c_after_desk = await repo.get_case(cid)
    assert c_after_desk is not None
    assert c_after_desk.treatment.pm_rahat_tx_id is not None
    assert c_after_desk.police.edar_id is not None
    assert c_after_desk.treatment.no_deposit_notified_family is True
    assert c_after_desk.stage == FunnelStage.CASE_REGISTERED

    # 4. The officer accepts in eDAR via read-back + "Haan"
    t4 = await orch.handle_turn(
        RoleAgent.POLICE_CALLER,
        cid,
        "Maine verify kar liya, accept kar do",
        prefer_live_adk=False,
    )
    assert t4.pending_action is not None
    await orch.handle_turn(RoleAgent.POLICE_CALLER, cid, "Haan", prefer_live_adk=False)
    c_after_pol = await repo.get_case(cid)
    assert c_after_pol is not None
    assert c_after_pol.stage == FunnelStage.POLICE_CONFIRMED

    # 5. Billing submits the claim on TMS 2.0 via read-back + "Yes"; the State Health Agency settles it
    t5 = await orch.handle_turn(
        RoleAgent.CLAIM_FAMILY,
        cid,
        "Check and submit PM-RAHAT claim",
        prefer_live_adk=False,
    )
    assert t5.pending_action is not None
    await orch.handle_turn(RoleAgent.CLAIM_FAMILY, cid, "Yes confirm", prefer_live_adk=False)
    c_final = await repo.get_case(cid)
    assert c_final is not None
    assert c_final.claim.status == "submitted" and c_final.stage == FunnelStage.POLICE_CONFIRMED


async def test_staff_copilot_timeout_query_with_seed(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "copilot.db")
    await repo.init()
    await repo.seed_if_empty()

    copilot = StaffCopilot(repo)
    resp = await copilot.answer_question("Which cases in my district may time out today?", district="Lucknow")
    assert "Station 14" in resp.answer
    assert len(resp.at_risk_case_ids) >= 4
    assert len(resp.citations) >= 1
