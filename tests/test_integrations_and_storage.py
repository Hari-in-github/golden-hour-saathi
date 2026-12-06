from __future__ import annotations

from pathlib import Path

from golden_hour_saathi.domain.models import (
    AccidentCase,
    AuditEvent,
    FunnelStage,
    LanguageCode,
    RoleAgent,
)
from golden_hour_saathi.integrations import (
    HospitalLocator,
    MockEDARClient,
    MockSHAClient,
    MockTMSClient,
    NotificationService,
)
from golden_hour_saathi.storage import SQLiteCaseRepository, VoiceTurnMetric


async def test_end_to_end_mocked_gov_integrations() -> None:
    locator = HospitalLocator()
    hosp = await locator.find_nearest("NH-44 Lucknow", district="Lucknow")
    assert hosp.is_pm_rahat_designated is True
    assert hosp.pre_alerted_at is not None

    case = AccidentCase(case_id="CASE-INT-1", hospital=hosp)
    tms = MockTMSClient()
    tms_res = tms.open_case(case, initial_spend_inr=18_400)
    assert tms_res.tx_id.startswith("TX-")
    assert case.stage == FunnelStage.CASE_REGISTERED

    edar = MockEDARClient()
    # Not declared life-threatening: the police window is 24 h (PM-RAHAT guidelines).
    assert edar.send_edar(AccidentCase(case_id="CASE-INT-0"), station_name="Station 14").window_hours == 24
    # Declared life-threatening by the hospital administrator: 48 h.
    case.treatment.life_threatening = True
    case.treatment.life_threatening_declared_by = "Hospital administrator"
    edar_res = edar.send_edar(case, station_name="Station 14")
    assert edar_res.edar_id.startswith("EDAR-")
    assert edar_res.window_hours == 48

    notifier = NotificationService()
    msg = notifier.send_family_no_deposit_notice("+91-9999999999", LanguageCode.TAMIL, tms_res.tx_id)
    assert "No deposit" in msg.text
    assert tms_res.tx_id in msg.text

    edar.record_confirmation(case, officer_name="SI Verma", spoken_transcript="Haan, confirmed.")
    assert case.stage == FunnelStage.POLICE_CONFIRMED

    case.claim.itemized_bills_attached = True
    case.claim.discharge_summary_attached = True
    sha = MockSHAClient()
    claim_res = sha.submit_claim(case, settle_immediately=True)
    assert claim_res.status == "settled"
    assert claim_res.reimbursable_inr == 18_400
    assert case.stage == FunnelStage.CLAIM_SETTLED


async def test_sqlite_repository_crud_and_seed(tmp_path: Path) -> None:
    db_file = tmp_path / "test_saathi.db"
    repo = SQLiteCaseRepository(db_file)
    await repo.init()

    inserted = await repo.seed_if_empty()
    assert inserted >= 9
    assert await repo.seed_if_empty() == 0

    demo = await repo.get_case("CASE-TX-0098")
    assert demo is not None
    assert demo.treatment.pm_rahat_tx_id == "TX-0098"

    evt = AuditEvent(
        event_id="EVT-TEST-1",
        case_id="CASE-TX-0098",
        actor_role=RoleAgent.POLICE_CALLER,
        action="test_event",
        detail="Verified audit append",
    )
    await repo.append_audit(evt)
    reloaded = await repo.get_case("CASE-TX-0098")
    assert reloaded is not None
    assert any(e.event_id == "EVT-TEST-1" for e in reloaded.audit_log)

    await repo.record_voice_metric(
        VoiceTurnMetric(
            metric_id="M1",
            case_id="CASE-TX-0098",
            role="bystander",
            language="hi-en",
            latency_ms=720.0,
            audio_minutes=0.5,
            cost_inr=0.73,
        )
    )
    metrics = await repo.list_voice_metrics("CASE-TX-0098")
    assert len(metrics) == 1
    assert metrics[0].latency_ms == 720.0
