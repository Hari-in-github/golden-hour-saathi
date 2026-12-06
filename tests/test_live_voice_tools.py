from __future__ import annotations

import struct
from pathlib import Path

from golden_hour_saathi.agents.role_agents import build_live_tools
from golden_hour_saathi.agents.tools import CaseToolkit
from golden_hour_saathi.domain.models import RoleAgent
from golden_hour_saathi.storage.sqlite_store import SQLiteCaseRepository
from golden_hour_saathi.voice.live_gateway import _TurnClock


async def test_desk_voice_tools_open_case_only_after_confirmation(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "t.db")
    await repo.init()
    tools = {f.__name__: f for f in build_live_tools(CaseToolkit(repo), RoleAgent.DESK_COPILOT, "CASE-V1")}

    first = await tools["register_patient_on_tms"](patient_name="Arjun", age=29, family_language="ta")
    assert first["status"] == "awaiting_confirmation"
    case = await repo.get_case("CASE-V1")
    assert case is not None and case.treatment.pm_rahat_tx_id is None  # nothing happened yet

    done = await tools["confirm_pending_action"]()
    assert done["tx_id"].startswith("TX-")
    case = await repo.get_case("CASE-V1")
    assert case is not None and case.treatment.no_deposit_notified_family



async def test_family_language_is_asked_never_assumed(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "t.db")
    await repo.init()
    tools = {f.__name__: f for f in build_live_tools(CaseToolkit(repo), RoleAgent.DESK_COPILOT, "CASE-V9")}

    asked = await tools["register_patient_on_tms"](patient_name="Arjun", age=29)
    assert asked["status"] == "needs_information" and asked["missing"] == ["family_language"]
    odd = await tools["register_patient_on_tms"](patient_name="Arjun", age=29, family_language="klingon")
    assert odd["status"] == "needs_information"

    told = await tools["register_patient_on_tms"](patient_name="Arjun", age=29, family_language="hindi")
    assert "Tell the family in Hindi" in told["readback_text"]
    done = await tools["confirm_pending_action"]()
    assert done["family_language"] == "Hindi"
    case = await repo.get_case("CASE-V9")
    assert case is not None and case.treatment.family_notice_language == "hi"

def test_turn_clock_measures_from_end_of_speech() -> None:
    clock = _TurnClock()
    silence = b"\x00\x00" * 1600
    loud = struct.pack("<1600h", *([8000, -8000] * 800))
    clock.observe_mic(silence)
    assert clock.latency_since_speech() is None  # silence is not speech
    clock.observe_mic(loud)
    assert clock.latency_since_speech() is not None
    assert clock.in_bytes == len(silence) + len(loud)


def test_follow_up_without_new_speech_has_no_latency() -> None:
    clock = _TurnClock()
    clock.observe_mic(struct.pack("<1600h", *([8000, -8000] * 800)))
    assert clock.latency_since_speech() is not None
    clock.next()  # the agent finished a turn; no new speech since
    assert clock.latency_since_speech() is None


async def test_unidentified_patient_and_declared_severity(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "u.db")
    await repo.init()
    tools = {f.__name__: f for f in build_live_tools(CaseToolkit(repo), RoleAgent.DESK_COPILOT, "CASE-U1")}

    refused = await tools["register_patient_on_tms"](life_threatening=True, family_language="hindi")
    assert refused["status"] == "needs_information" and "declared" in refused["message"]  # severity is not ours

    await tools["register_patient_on_tms"](
        age=30, age_is_estimate=True, gender="male", family_language="hindi",
        life_threatening=True, life_threatening_declared_by="Dr. Rao (hospital administrator)",
    )
    await tools["confirm_pending_action"]()
    case = await repo.get_case("CASE-U1")
    assert case is not None
    assert case.patient.identity_status == "unidentified"
    assert case.treatment.pm_rahat_tx_id
    assert case.police.confirmation_window_hours == 48


async def test_police_rejection_is_recorded_not_confirmed(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "p.db")
    await repo.init()
    toolkit = CaseToolkit(repo)
    desk = {f.__name__: f for f in build_live_tools(toolkit, RoleAgent.DESK_COPILOT, "CASE-P1")}
    await desk["register_patient_on_tms"](patient_name="Ravi")
    await desk["confirm_pending_action"]()
    police = {f.__name__: f for f in build_live_tools(toolkit, RoleAgent.POLICE_CALLER, "CASE-P1")}

    assert (await police["record_police_decision"](decision="reject"))["status"] == "needs_information"
    first = await police["record_police_decision"](decision="reject", reason="fall at home")
    assert first["status"] == "awaiting_confirmation"
    assert "SI Vikram Singh" in first["readback_text"]  # the officer signed in to eDAR, never a guessed name
    await police["confirm_pending_action"]()
    case = await repo.get_case("CASE-P1")
    assert case is not None
    assert case.police.decision == "rejected" and case.police.confirmed_at is None
    status = await police["get_edar_request"]()
    assert status["police_status"] == "rejected"


async def test_officer_can_accept_or_send_to_another_district(tmp_path: Path) -> None:
    from datetime import timedelta

    repo = SQLiteCaseRepository(tmp_path / "d.db")
    await repo.init()
    toolkit = CaseToolkit(repo)
    for cid in ("CASE-A1", "CASE-T1"):
        desk = {f.__name__: f for f in build_live_tools(toolkit, RoleAgent.DESK_COPILOT, cid)}
        await desk["register_patient_on_tms"](patient_name="Ravi")
        await desk["confirm_pending_action"]()

    accept = {f.__name__: f for f in build_live_tools(toolkit, RoleAgent.POLICE_CALLER, "CASE-A1")}
    await accept["record_police_decision"](decision="accept")
    await accept["confirm_pending_action"]()
    case = await repo.get_case("CASE-A1")
    assert case is not None and case.police.decision == "confirmed" and case.police.officer_name == "SI Vikram Singh"

    move = {f.__name__: f for f in build_live_tools(toolkit, RoleAgent.POLICE_CALLER, "CASE-T1")}
    await move["record_police_decision"](decision="transfer", to_district="Barabanki")
    await move["confirm_pending_action"]()
    case = await repo.get_case("CASE-T1")
    assert case is not None and case.police.decision == "transferred" and case.police.transferred_to == "Barabanki"

    # A case is sent on only within 3 h of the request.
    late = await repo.get_case("CASE-A1")
    assert late is not None and late.police.edar_sent_at is not None
    late.police.decision, late.police.confirmed_at = "pending", None
    late.police.edar_sent_at -= timedelta(hours=4)
    await repo.save_case(late)
    refused = await accept["record_police_decision"](decision="transfer", to_district="Barabanki")
    assert refused["status"] == "not_allowed"


async def test_112_is_called_only_after_the_callers_haan(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "b.db")
    await repo.init()
    tools = {f.__name__: f for f in build_live_tools(CaseToolkit(repo), RoleAgent.BYSTANDER, "CASE-B1")}

    first = await tools["call_112_with_caller"](location_query="NH-44 Km 18", what_happened="bike crash, bleeding")
    assert first["status"] == "awaiting_confirmation" and "112" in first["readback_text"]
    case = await repo.get_case("CASE-B1")
    assert case is not None and not case.emergency_112_connected and case.hospital is None

    done = await tools["confirm_pending_action"]()
    assert done["connected_112"] and done["simulated_system"]
    case = await repo.get_case("CASE-B1")
    assert case is not None and case.emergency_112_connected and case.hospital is not None


def test_telemetry_counts_only_real_live_turns() -> None:
    from golden_hour_saathi.storage.repository import VoiceTurnMetric
    from golden_hour_saathi.voice.metrics import compute_telemetry_summary

    def m(i: int, source: str, latency: float, case: str = "C1") -> VoiceTurnMetric:
        return VoiceTurnMetric(metric_id=f"M{i}", case_id=case, role="desk_copilot", language="hi-en",
                               latency_ms=latency, audio_minutes=0.5, cost_inr=0.7, source=source)

    empty = compute_telemetry_summary([m(1, "text", 0.0)], [], 1.4)
    assert empty.live_turns == 0 and empty.p50_latency_ms is None and empty.avg_cost_per_live_case_inr is None

    summary = compute_telemetry_summary(
        [m(1, "text", 0.0), m(2, "gemini_live", 1200.0), m(3, "gemini_live", 2000.0),
         m(4, "gemini_live_untimed", 0.0, "C2")], [], 1.4)
    assert summary.live_turns == 3 and summary.timed_turns == 2
    assert summary.p50_latency_ms == 1600.0  # the 0 ms typed turn and the untimed turn are not in it
    assert summary.live_cases == 2 and summary.avg_cost_per_live_case_inr == 1.05


async def test_claim_goes_only_with_documents_and_helper_only_with_consent(tmp_path: Path) -> None:
    repo = SQLiteCaseRepository(tmp_path / "c.db")
    await repo.init()
    tools = {f.__name__: f for f in build_live_tools(CaseToolkit(repo), RoleAgent.CLAIM_FAMILY, "CASE-C1")}

    held = await tools["submit_claim_on_tms"](bills_attached=True, discharge_summary_attached=False)
    assert held["status"] == "needs_information" and held["missing"] == ["discharge summary"]
    ready = await tools["submit_claim_on_tms"](bills_attached=True, discharge_summary_attached=True)
    assert ready["status"] == "awaiting_confirmation" and "attached" in ready["readback_text"]

    asked = await tools["record_helper_for_rahveer"](helper_name="Arjun Verma", helper_agrees=False)
    assert asked["status"] == "needs_information"
    agreed = await tools["record_helper_for_rahveer"](helper_name="Arjun Verma", helper_agrees=True)
    assert agreed["status"] == "awaiting_confirmation"
