from __future__ import annotations

from datetime import timedelta

from golden_hour_saathi.domain.models import AccidentCase, FunnelStage, utc_now
from golden_hour_saathi.domain.state_machine import (
    advance_funnel_stage,
    can_transition,
    compute_district_funnel,
)
from golden_hour_saathi.storage.seed import build_seed_cases


def test_funnel_stage_never_regresses() -> None:
    assert can_transition(FunnelStage.CRASH_REPORTED, FunnelStage.CASE_REGISTERED) is True
    assert can_transition(FunnelStage.POLICE_CONFIRMED, FunnelStage.CRASH_REPORTED) is False

    case = AccidentCase(case_id="C-SM-1", stage=FunnelStage.POLICE_CONFIRMED)
    advance_funnel_stage(case, FunnelStage.CASE_REGISTERED)
    assert case.stage == FunnelStage.POLICE_CONFIRMED

    advance_funnel_stage(case, FunnelStage.CLAIM_SETTLED)
    assert case.stage == FunnelStage.CLAIM_SETTLED


def test_district_funnel_and_bottlenecks_on_seed() -> None:
    cases = build_seed_cases()
    funnel = compute_district_funnel(cases, district="Lucknow", now=utc_now())
    assert funnel.crashes_reported == len(cases)
    assert funnel.case_registered >= 8
    assert funnel.police_confirmed >= 4
    assert funnel.claim_settled == 3
    assert funnel.total_secured_inr > 0

    station_14 = [b for b in funnel.station_bottlenecks if b.station_name == "Station 14"]
    assert len(station_14) == 1
    assert station_14[0].cases_near_timeout == 4
    assert len(station_14[0].case_ids) == 4


def test_expired_bottleneck_detected() -> None:
    now = utc_now()
    c = AccidentCase(case_id="C-EXP")
    c.police.station_name = "Station 99"
    c.police.edar_sent_at = now - timedelta(hours=52)
    funnel = compute_district_funnel([c], district="Lucknow", now=now)
    assert funnel.station_bottlenecks[0].cases_expired == 1
