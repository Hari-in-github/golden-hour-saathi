from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from golden_hour_saathi.domain.models import (
    AccidentCase,
    DistrictFunnelStats,
    FunnelStage,
    StationBottleneck,
    utc_now,
)
from golden_hour_saathi.domain.rules import (
    compute_golden_hour_status,
    compute_police_clock,
    derive_police_status,
)

STAGE_ORDER: dict[FunnelStage, int] = {
    FunnelStage.CRASH_REPORTED: 0,
    FunnelStage.IN_HOSPITAL_GOLDEN_HOUR: 1,
    FunnelStage.CASE_REGISTERED: 2,
    FunnelStage.POLICE_CONFIRMED: 3,
    FunnelStage.CLAIM_SETTLED: 4,
}


def can_transition(current: FunnelStage, target: FunnelStage) -> bool:
    return STAGE_ORDER[target] >= STAGE_ORDER[current]


def advance_funnel_stage(case: AccidentCase, target: FunnelStage) -> AccidentCase:
    if can_transition(case.stage, target):
        case.stage = target
    return case


def compute_district_funnel(
    cases: list[AccidentCase],
    district: str | None = None,
    now: datetime | None = None,
) -> DistrictFunnelStats:
    now_dt = now or utc_now()
    filtered = [c for c in cases if district is None or c.district.lower() == district.lower()]
    label = district or (filtered[0].district if filtered else "All Districts")

    crashes = len(filtered)
    in_hospital_60m = 0
    registered = 0
    police_confirmed = 0
    claim_settled = 0
    total_secured = 0
    total_cost = 0.0

    station_near: dict[str, list[str]] = defaultdict(list)
    station_expired: dict[str, list[str]] = defaultdict(list)

    for case in filtered:
        total_cost += case.estimated_cost_inr

        # Golden hour admission check
        if case.treatment.admitted_at is not None:
            gh = compute_golden_hour_status(case.crash_time, case.treatment.admitted_at, now_dt)
            if gh.within_golden_hour:
                in_hospital_60m += 1
        elif STAGE_ORDER[case.stage] >= STAGE_ORDER[FunnelStage.IN_HOSPITAL_GOLDEN_HOUR]:
            in_hospital_60m += 1

        if case.treatment.pm_rahat_tx_id or STAGE_ORDER[case.stage] >= STAGE_ORDER[FunnelStage.CASE_REGISTERED]:
            registered += 1
            if case.claim.status != "settled":
                # Treatment cover actively unlocked under PM-RAHAT
                total_secured += min(case.treatment.spend_inr, case.treatment.cap_inr)

        if case.police.confirmed_at is not None or STAGE_ORDER[case.stage] >= STAGE_ORDER[FunnelStage.POLICE_CONFIRMED]:
            police_confirmed += 1

        if case.claim.status == "settled" or case.stage == FunnelStage.CLAIM_SETTLED:
            claim_settled += 1
            total_secured += case.claim.approved_inr or min(case.claim.claimed_inr, case.treatment.cap_inr)

        # Police requests still waiting (here or at the district they were sent to) or timed out; decided ones are not.
        police_status = derive_police_status(case, now_dt)
        if case.police.edar_sent_at is not None and police_status in ("pending", "transferred", "timed_out"):
            clk = compute_police_clock(
                case.police.edar_sent_at,
                case.police.confirmation_window_hours,
                case.police.confirmed_at,
                now_dt,
            )
            station = case.police.station_name or "Unknown Station"
            if clk.is_expired:
                station_expired[station].append(case.case_id)
            elif clk.is_near_timeout:
                station_near[station].append(case.case_id)

    all_stations = set(station_near.keys()) | set(station_expired.keys())
    bottlenecks = [
        StationBottleneck(
            station_name=st,
            cases_near_timeout=len(station_near[st]),
            cases_expired=len(station_expired[st]),
            case_ids=sorted(set(station_near[st] + station_expired[st])),
        )
        for st in sorted(all_stations)
    ]
    bottlenecks.sort(key=lambda b: (b.cases_expired + b.cases_near_timeout), reverse=True)

    return DistrictFunnelStats(
        district=label,
        crashes_reported=crashes,
        in_hospital_60m=in_hospital_60m,
        case_registered=registered,
        police_confirmed=police_confirmed,
        claim_settled=claim_settled,
        total_secured_inr=total_secured,
        total_estimated_cost_inr=round(total_cost, 2),
        station_bottlenecks=bottlenecks,
    )
