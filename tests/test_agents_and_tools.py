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
        RoleAgent.CLAIM_BILLING,
        RoleAgent.FAMILY_SUPPORT,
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
    assert len(agents[RoleAgent.SYSTEM].sub_agents) == 5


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
    held = await orch.handle_turn(RoleAgent.CLAIM_BILLING, cid, "Check and submit PM-RAHAT claim", prefer_live_adk=False)
    assert held.pending_action is None  # no documents were said to be attached: nothing is assumed
    t5 = await orch.handle_turn(
        RoleAgent.CLAIM_BILLING,
        cid,
        "Check and submit PM-RAHAT claim; itemized bills and discharge summary attached",
        prefer_live_adk=False,
    )
    assert t5.pending_action is not None
    await orch.handle_turn(RoleAgent.CLAIM_BILLING, cid, "Yes confirm", prefer_live_adk=False)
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


async def test_post_police_happy_path_with_identity_spend_and_discharge(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "happy.db")
    await repo.init()
    toolkit = CaseToolkit(repo)
    orch = AgentOrchestrator(repo)
    cid = "CASE-HAPPY-01"

    # 1. Bystander call 112 + haan
    await orch.handle_turn(RoleAgent.BYSTANDER, cid, "Highway pe accident hua hai, bleeding!", prefer_live_adk=False)
    await orch.handle_turn(RoleAgent.BYSTANDER, cid, "Haan", prefer_live_adk=False)

    # 2. Arrival at hospital
    adm = await toolkit.mark_hospital_admitted(cid)
    assert adm["status"] == "admitted_on_time"

    # 3. Desk opens PM-RAHAT + eDAR
    await orch.handle_turn(
        RoleAgent.DESK_COPILOT,
        cid,
        "Unknown patient age 30 crash on NH-44, family speaks Hindi",
        prefer_live_adk=False,
    )
    await orch.handle_turn(RoleAgent.DESK_COPILOT, cid, "Haan", prefer_live_adk=False)

    # 3b. The desk records the helper who brought the patient, with the helper's consent
    gs_turn = await orch.handle_turn(
        RoleAgent.DESK_COPILOT,
        cid,
        "The helper Arjun Verma agrees to share details for the Rah-Veer 25,000 award",
        prefer_live_adk=False,
    )
    assert gs_turn.pending_action is not None
    await orch.handle_turn(RoleAgent.DESK_COPILOT, cid, "Haan", prefer_live_adk=False)
    case_gs = await repo.get_case(cid)
    assert case_gs is not None and case_gs.good_samaritan.status == "nominated"
    assert case_gs.good_samaritan.bystander_name == "Arjun Verma"

    # 4. Police accepts AND updates patient identity + hit-and-run + Good Samaritan certificate
    pol_req = await toolkit.request_or_execute_police_decision(
        cid,
        decision="accept",
        patient_name="Suresh Verma",
        is_hit_and_run=True,
        issue_good_samaritan_cert=True,
        confirm_immediately=False,
    )
    assert pol_req["status"] == "awaiting_confirmation"
    pol_exec = await toolkit.confirm_pending_action(cid, pol_req["action_id"], actor_role=RoleAgent.POLICE_CALLER)
    assert pol_exec["status"] == "executed"
    assert pol_exec["handoff"]["to_agent"] == "desk_copilot"

    case_mid = await repo.get_case(cid)
    assert case_mid is not None
    assert case_mid.patient.name == "Suresh Verma"
    assert case_mid.patient.identity_status == "identified"
    assert case_mid.patient.is_hit_and_run is True
    assert case_mid.good_samaritan.police_certificate_id is not None

    # 5. Hospital adds ICU spend and finalizes discharge + final bill
    spend_res = await toolkit.add_treatment_spend(cid, 45_000, "ICU & Ortho stabilization")
    assert spend_res["spend_inr"] == 63_400

    dis_turn = await orch.handle_turn(
        RoleAgent.DESK_COPILOT,
        cid,
        "Patient is ready for discharge. Final bill 63400; itemized bills and discharge summary attached",
        prefer_live_adk=False,
    )
    assert dis_turn.pending_action is not None
    dis_conf = await orch.handle_turn(RoleAgent.DESK_COPILOT, cid, "Haan", prefer_live_adk=False)
    assert dis_conf.handoff is not None
    assert dis_conf.handoff.to_agent == RoleAgent.CLAIM_BILLING

    case_dis = await repo.get_case(cid)
    assert case_dis is not None
    assert case_dis.treatment.discharge_ready is True
    assert case_dis.claim.claimed_inr == 63_400
    assert case_dis.claim.itemized_bills_attached and case_dis.claim.discharge_summary_attached
    # Nothing is written for the hospital: no discharge summary text or bill lines are made up.
    assert case_dis.treatment.discharge_summary_text is None and case_dis.treatment.final_bill_items == []

    # 6. Billing submits claim -> hands off to Family Support
    clm_turn = await orch.handle_turn(RoleAgent.CLAIM_BILLING, cid, "Check and submit claim", prefer_live_adk=False)
    assert clm_turn.pending_action is not None
    clm_conf = await orch.handle_turn(RoleAgent.CLAIM_BILLING, cid, "Haan", prefer_live_adk=False)
    assert clm_conf.handoff is not None and clm_conf.handoff.to_agent == RoleAgent.FAMILY_SUPPORT
    case_end = await repo.get_case(cid)
    assert case_end is not None and case_end.claim.status == "submitted"

    # 7. Family agent shares full case status and compensation
    fam_status = await orch.handle_turn(
        RoleAgent.FAMILY_SUPPORT, cid, "Please give the current status of all details", prefer_live_adk=False
    )
    assert "Suresh Verma" in fam_status.reply_text
    assert "submitted" in fam_status.reply_text
    assert "confirmed" in fam_status.reply_text

    fam_comp = await orch.handle_turn(
        RoleAgent.FAMILY_SUPPORT, cid, "Family ko kya compensation milega?", prefer_live_adk=False
    )
    assert "50,000" in fam_comp.reply_text

    upd_turn = await orch.handle_turn(
        RoleAgent.FAMILY_SUPPORT,
        cid,
        "Patient ka naam Suresh Kumar Verma hai, age 32, male, family phone +91-9876543210 — update kar do.",
        prefer_live_adk=False,
    )
    assert upd_turn.pending_action is not None
    assert upd_turn.pending_action.tool_name == "update_patient_details"
    await orch.handle_turn(RoleAgent.FAMILY_SUPPORT, cid, "Haan", prefer_live_adk=False)
    case_upd = await repo.get_case(cid)
    assert case_upd is not None
    assert case_upd.patient.name == "Suresh Kumar Verma"
    assert case_upd.patient.age == 32
    assert case_upd.patient.gender == "male"
    assert case_upd.patient.family_phone == "+91-9876543210"


async def test_cross_role_confirmation_isolation_and_retry(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "iso.db")
    await repo.init()
    orch = AgentOrchestrator(repo)
    cid = "CASE-ISO-01"

    # Bystander creates a pending action for 112
    b_turn = await orch.handle_turn(
        RoleAgent.BYSTANDER,
        cid,
        "Highway pe accident hua hai, bleeding!",
        prefer_live_adk=False,
    )
    assert b_turn.pending_action is not None

    # Saying "Haan" on desk_copilot must NOT execute bystander's pending 112 call
    await orch.handle_turn(RoleAgent.DESK_COPILOT, cid, "Haan", prefer_live_adk=False)
    case_after = await repo.get_case(cid)
    assert case_after is not None
    assert case_after.emergency_112_connected is False
    assert any(not a.confirmed and a.actor_role == RoleAgent.BYSTANDER for a in case_after.pending_actions)


async def test_rejected_is_not_a_bottleneck_and_transferred_waits_at_the_receiving_district(
    tmp_path: Path,
) -> None:
    from datetime import timedelta

    from golden_hour_saathi.domain.models import AccidentCase, PoliceRecord, utc_now

    repo = SQLiteCaseRepository(tmp_path / "bot.db")
    await repo.init()
    now = utc_now()
    await repo.save_case(
        AccidentCase(
            case_id="CASE-REJ-01",
            district="Lucknow",
            police=PoliceRecord(
                station_name="Station 14",
                edar_id="EDAR-REJ-1",
                edar_sent_at=now - timedelta(hours=22),
                decision="rejected",
                decision_reason="Not a road crash",
            ),
        )
    )
    await repo.save_case(
        AccidentCase(
            case_id="CASE-TRF-01",
            district="Barabanki",
            police=PoliceRecord(
                station_name="Barabanki district police",
                edar_id="EDAR-TRF-1",
                edar_sent_at=now - timedelta(hours=22),
                decision="transferred",
                transferred_to="Barabanki",
            ),
        )
    )
    copilot = StaffCopilot(repo)
    resp = await copilot.answer_question("Which cases in my district may time out today?", district="Lucknow")
    assert "CASE-REJ-01" not in resp.at_risk_case_ids
    assert "CASE-TRF-01" not in resp.at_risk_case_ids  # it is no longer Lucknow's
    there = await copilot.answer_question("Which cases in my district may time out today?", district="Barabanki")
    assert "CASE-TRF-01" in there.at_risk_case_ids  # it waits, with its clock, at Barabanki's police
