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

    first = await tools["open_pm_rahat_case_and_send_edar"](patient_name="Arjun", age=29, family_language="ta")
    assert first["status"] == "awaiting_confirmation"
    case = await repo.get_case("CASE-V1")
    assert case is not None and case.treatment.pm_rahat_tx_id is None  # nothing happened yet

    done = await tools["confirm_pending_action"]()
    assert done["tx_id"].startswith("TX-")
    case = await repo.get_case("CASE-V1")
    assert case is not None and case.treatment.no_deposit_notified_family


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
