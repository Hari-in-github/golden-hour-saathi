from __future__ import annotations

from datetime import UTC, datetime, timedelta

from golden_hour_saathi.domain.models import (
    AccidentCase,
    ClaimPack,
    HospitalInfo,
    PoliceRecord,
    TreatmentLedger,
    utc_now,
)
from golden_hour_saathi.domain.rules import (
    GOOD_SAMARITAN_REWARD_INR,
    HIT_AND_RUN_DEATH_INR,
    HIT_AND_RUN_GRIEVOUS_INR,
    PM_RAHAT_CAP_INR,
    compute_claim_eligibility,
    compute_compensation_options,
    compute_golden_hour_status,
    compute_good_samaritan_eligibility,
    compute_police_clock,
    compute_sha_clock,
    compute_treatment_coverage,
)


def test_golden_hour_within_and_late() -> None:
    crash = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    on_time = compute_golden_hour_status(crash, crash + timedelta(minutes=42))
    assert on_time.within_golden_hour is True
    assert on_time.status == "admitted_on_time"
    assert on_time.elapsed_minutes == 42.0

    late = compute_golden_hour_status(crash, crash + timedelta(minutes=75))
    assert late.within_golden_hour is False
    assert late.status == "admitted_late"


def test_police_clock_near_timeout_and_expired() -> None:
    sent = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    near = compute_police_clock(sent, window_hours=48, now=sent + timedelta(hours=44))
    assert near.is_near_timeout is True
    assert near.is_expired is False
    assert near.status_label == "red"
    assert near.remaining_hours == 4.0

    expired = compute_police_clock(sent, window_hours=48, now=sent + timedelta(hours=50))
    assert expired.is_expired is True
    assert expired.remaining_hours == 0.0

    confirmed = compute_police_clock(
        sent,
        window_hours=48,
        confirmed_at=sent + timedelta(hours=10),
    )
    assert confirmed.status_label == "completed"


def test_treatment_coverage_cap_and_day7_handover() -> None:
    adm = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    day1 = compute_treatment_coverage(18_400, adm, now=adm + timedelta(hours=4))
    assert day1.remaining_inr == PM_RAHAT_CAP_INR - 18_400
    assert day1.day_of_treatment == 1
    assert day1.handover_recommended is False

    day6_near_cap = compute_treatment_coverage(
        132_000,
        adm,
        now=adm + timedelta(days=5, hours=2),
        has_pmjay=True,
    )
    assert day6_near_cap.day_of_treatment == 6
    assert day6_near_cap.handover_recommended is True
    assert "PM-JAY" in (day6_near_cap.handover_target or "")


def test_claim_eligibility_requires_edar_and_caps_at_150k() -> None:
    now = utc_now()
    hosp = HospitalInfo(
        hospital_id="H1",
        name="City Hospital",
        district="Lucknow",
        city="Lucknow",
        address="NH-44",
        lat=26.8,
        lng=80.9,
        is_pm_rahat_designated=True,
    )
    case = AccidentCase(
        case_id="C1",
        hospital=hosp,
        treatment=TreatmentLedger(pm_rahat_tx_id="TX-1", spend_inr=180_000),
        police=PoliceRecord(edar_id="E1", edar_sent_at=now),
        claim=ClaimPack(
            claimed_inr=180_000,
            itemized_bills_attached=True,
            discharge_summary_attached=True,
        ),
    )
    res_missing = compute_claim_eligibility(case)
    assert res_missing.eligible is False
    assert any("eDAR confirmation" in m for m in res_missing.missing_requirements)

    case.police.confirmed_at = now + timedelta(hours=2)
    res_ok = compute_claim_eligibility(case)
    assert res_ok.eligible is True
    assert res_ok.reimbursable_inr == PM_RAHAT_CAP_INR
    assert len(res_ok.warnings) == 1

    # Timeout does not forfeit prior eligible treatment
    timed_out_case = AccidentCase(
        case_id="C2",
        hospital=hosp,
        treatment=TreatmentLedger(pm_rahat_tx_id="TX-2", spend_inr=42_000),
        police=PoliceRecord(edar_id="E2", edar_sent_at=now - timedelta(hours=30)),
        claim=ClaimPack(
            claimed_inr=42_000,
            itemized_bills_attached=True,
            discharge_summary_attached=True,
        ),
    )
    res_timeout = compute_claim_eligibility(timed_out_case)
    assert res_timeout.eligible is True
    assert res_timeout.reimbursable_inr == 42_000
    assert any("timed out" in w.lower() for w in res_timeout.warnings)

    # Rejection still protects life-threatening stabilization given before rejection
    rejected_lt = AccidentCase(
        case_id="C3",
        hospital=hosp,
        treatment=TreatmentLedger(
            pm_rahat_tx_id="TX-3",
            spend_inr=25_000,
            life_threatening=True,
            life_threatening_declared_by="Dr. Rao",
        ),
        police=PoliceRecord(
            edar_id="E3",
            edar_sent_at=now - timedelta(hours=4),
            decision="rejected",
            decision_reason="Not a road accident",
        ),
        claim=ClaimPack(
            claimed_inr=25_000,
            itemized_bills_attached=True,
            discharge_summary_attached=True,
        ),
    )
    res_rej = compute_claim_eligibility(rejected_lt)
    assert res_rej.eligible is True
    assert res_rej.reimbursable_inr == 25_000
    assert any("rejected" in w.lower() for w in res_rej.warnings)



def test_after_a_timeout_only_treatment_before_the_deadline_is_claimed() -> None:
    from golden_hour_saathi.domain.models import SpendEntry

    now = utc_now()
    sent = now - timedelta(hours=30)  # the 24 h window ended 6 h ago
    case = AccidentCase(
        case_id="C9",
        hospital=HospitalInfo(
            hospital_id="H1", name="City Hospital", district="Lucknow", city="Lucknow", address="NH-44",
            lat=26.8, lng=80.9, is_pm_rahat_designated=True,
        ),
        treatment=TreatmentLedger(
            pm_rahat_tx_id="TX-9",
            spend_inr=100_000,
            spend_entries=[
                SpendEntry(amount_inr=40_000, at=sent + timedelta(hours=1)),
                SpendEntry(amount_inr=60_000, at=now - timedelta(hours=2)),  # after cover ended
            ],
        ),
        police=PoliceRecord(edar_id="E9", edar_sent_at=sent),
        claim=ClaimPack(claimed_inr=100_000, itemized_bills_attached=True, discharge_summary_attached=True),
    )
    res = compute_claim_eligibility(case)
    assert res.eligible is True and res.reimbursable_inr == 40_000
    assert any("60,000" in w for w in res.warnings)
    assert any("financial review" in w for w in res.warnings)

    # A life-threatening case the police reject: only what came before their decision.
    case.police.edar_sent_at = now - timedelta(hours=10)
    case.police.decision, case.police.decided_at = "rejected", now - timedelta(hours=5)
    case.treatment.life_threatening = True
    case.treatment.spend_entries[0].at = now - timedelta(hours=9)
    res_rej = compute_claim_eligibility(case)
    assert res_rej.eligible is True and res_rej.reimbursable_inr == 40_000

def test_sha_clock_and_compensation_and_good_samaritan() -> None:
    sub = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    sha = compute_sha_clock(sub, now=sub + timedelta(days=9, hours=12))
    assert sha.is_near_timeout is True
    assert sha.status_label == "red"

    hr_death = compute_compensation_options(is_hit_and_run=True, outcome_severity="death")
    assert hr_death[0].route_type == "hit_and_run"
    assert hr_death[0].eligible_amount_inr == HIT_AND_RUN_DEATH_INR

    hr_inj = compute_compensation_options(is_hit_and_run=True, outcome_severity="grievous_injury")
    assert hr_inj[0].eligible_amount_inr == HIT_AND_RUN_GRIEVOUS_INR

    mact = compute_compensation_options(is_hit_and_run=False)
    assert mact[0].route_type == "mact"

    gs = compute_good_samaritan_eligibility(has_hospital_cert=True, has_police_cert=True)
    assert gs.eligible_for_filing is True
    assert gs.reward_amount_inr == GOOD_SAMARITAN_REWARD_INR
