from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase, ClockStatus, CompensationRoute, utc_now

# Statutory & Scheme Constants (Never computed by LLM)
PM_RAHAT_CAP_INR = 150_000
PM_RAHAT_MAX_DAYS = 7
GOLDEN_HOUR_MINUTES = 60
POLICE_WINDOW_SIMPLE_HOURS = 24
POLICE_WINDOW_SERIOUS_HOURS = 48
POLICE_NEAR_TIMEOUT_HOURS = 6.0
SHA_SETTLEMENT_MAX_DAYS = 10
HIT_AND_RUN_DEATH_INR = 200_000
HIT_AND_RUN_GRIEVOUS_INR = 50_000
GOOD_SAMARITAN_REWARD_INR = 25_000


class GoldenHourCheck(BaseModel):
    elapsed_minutes: float
    within_golden_hour: bool
    remaining_minutes: float
    status: Literal["within_window", "breached", "admitted_on_time", "admitted_late"]


class TreatmentCoverageCheck(BaseModel):
    spend_inr: int
    cap_inr: int
    remaining_inr: int
    utilization_pct: float
    day_of_treatment: int
    days_remaining: int
    cap_reached: bool
    day_limit_reached: bool
    handover_recommended: bool
    handover_target: str | None
    alerts: list[str]


class ClaimEligibilityResult(BaseModel):
    eligible: bool
    reimbursable_inr: int
    missing_requirements: list[str]
    warnings: list[str]
    citations: list[str]


class GoodSamaritanEligibility(BaseModel):
    eligible_for_filing: bool
    reward_amount_inr: int
    missing_certificates: list[str]
    citations: list[str]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=utc_now().tzinfo)
    return dt


def compute_golden_hour_status(
    crash_time: datetime,
    admitted_at: datetime | None,
    now: datetime | None = None,
) -> GoldenHourCheck:
    now_dt = _ensure_utc(now or utc_now())
    crash_dt = _ensure_utc(crash_time)
    if admitted_at is not None:
        adm_dt = _ensure_utc(admitted_at)
        elapsed_min = max(0.0, (adm_dt - crash_dt).total_seconds() / 60.0)
        on_time = elapsed_min <= GOLDEN_HOUR_MINUTES
        return GoldenHourCheck(
            elapsed_minutes=round(elapsed_min, 1),
            within_golden_hour=on_time,
            remaining_minutes=round(max(0.0, GOLDEN_HOUR_MINUTES - elapsed_min), 1),
            status="admitted_on_time" if on_time else "admitted_late",
        )

    elapsed_min = max(0.0, (now_dt - crash_dt).total_seconds() / 60.0)
    within = elapsed_min <= GOLDEN_HOUR_MINUTES
    return GoldenHourCheck(
        elapsed_minutes=round(elapsed_min, 1),
        within_golden_hour=within,
        remaining_minutes=round(max(0.0, GOLDEN_HOUR_MINUTES - elapsed_min), 1),
        status="within_window" if within else "breached",
    )


def compute_police_clock(
    edar_sent_at: datetime | None,
    window_hours: int = POLICE_WINDOW_SERIOUS_HOURS,
    confirmed_at: datetime | None = None,
    now: datetime | None = None,
) -> ClockStatus:
    limit_h = float(window_hours)
    if confirmed_at is not None:
        elapsed_h = 0.0
        if edar_sent_at is not None:
            elapsed_h = max(
                0.0,
                (_ensure_utc(confirmed_at) - _ensure_utc(edar_sent_at)).total_seconds() / 3600.0,
            )
        return ClockStatus(
            name="police_edar_confirmation",
            elapsed_hours=round(elapsed_h, 2),
            remaining_hours=round(max(0.0, limit_h - elapsed_h), 2),
            limit_hours=limit_h,
            is_expired=False,
            is_near_timeout=False,
            status_label="completed",
        )

    if edar_sent_at is None:
        return ClockStatus(
            name="police_edar_confirmation",
            elapsed_hours=0.0,
            remaining_hours=limit_h,
            limit_hours=limit_h,
            is_expired=False,
            is_near_timeout=False,
            status_label="amber",
        )

    now_dt = _ensure_utc(now or utc_now())
    sent_dt = _ensure_utc(edar_sent_at)
    elapsed_h = max(0.0, (now_dt - sent_dt).total_seconds() / 3600.0)
    remaining_h = max(0.0, limit_h - elapsed_h)
    is_expired = remaining_h <= 0.0
    is_near_timeout = (not is_expired) and (remaining_h <= POLICE_NEAR_TIMEOUT_HOURS)
    label = "red" if (is_expired or is_near_timeout) else ("amber" if remaining_h <= 12.0 else "green")
    return ClockStatus(
        name="police_edar_confirmation",
        elapsed_hours=round(elapsed_h, 2),
        remaining_hours=round(remaining_h, 2),
        limit_hours=limit_h,
        is_expired=is_expired,
        is_near_timeout=is_near_timeout,
        status_label=label,
    )


def compute_treatment_coverage(
    spend_inr: int,
    admitted_at: datetime | None,
    now: datetime | None = None,
    has_pmjay: bool = False,
    has_private_insurance: bool = False,
) -> TreatmentCoverageCheck:
    now_dt = _ensure_utc(now or utc_now())
    safe_spend = max(0, spend_inr)
    remaining = max(0, PM_RAHAT_CAP_INR - safe_spend)
    utilization = round(min(100.0, (safe_spend / PM_RAHAT_CAP_INR) * 100.0), 1)

    if admitted_at is None:
        day_num = 1
    else:
        days_elapsed = max(0.0, (now_dt - _ensure_utc(admitted_at)).total_seconds() / 86400.0)
        day_num = int(days_elapsed) + 1

    days_remaining = max(0, PM_RAHAT_MAX_DAYS - day_num + 1)
    cap_reached = safe_spend >= PM_RAHAT_CAP_INR
    day_limit_reached = day_num > PM_RAHAT_MAX_DAYS

    alerts: list[str] = []
    if safe_spend >= int(0.8 * PM_RAHAT_CAP_INR) and not cap_reached:
        alerts.append("PM-RAHAT spend has crossed 80% of ₹1,50,000 cap; prepare handover.")
    if cap_reached:
        alerts.append("PM-RAHAT ₹1,50,000 limit reached; do not demand deposit before handover.")
    if day_num >= 6 and not day_limit_reached:
        alerts.append(f"Day {day_num} of 7 under PM-RAHAT; plan continuity before Day 7 ends.")
    if day_limit_reached:
        alerts.append("7-day PM-RAHAT window completed; transition patient to follow-on cover.")

    handover_recommended = cap_reached or day_limit_reached or safe_spend >= int(0.8 * PM_RAHAT_CAP_INR) or day_num >= 6
    handover_target: str | None = None
    if handover_recommended:
        if has_pmjay:
            handover_target = "PM-JAY (AB-PMJAY) cashless package continuation"
        elif has_private_insurance:
            handover_target = "Private Motor / Health Insurance cashless desk"
        else:
            handover_target = "State Trauma Fund / Free Care Nodal Officer escalation"

    return TreatmentCoverageCheck(
        spend_inr=safe_spend,
        cap_inr=PM_RAHAT_CAP_INR,
        remaining_inr=remaining,
        utilization_pct=utilization,
        day_of_treatment=day_num,
        days_remaining=days_remaining,
        cap_reached=cap_reached,
        day_limit_reached=day_limit_reached,
        handover_recommended=handover_recommended,
        handover_target=handover_target,
        alerts=alerts,
    )


def compute_sha_clock(
    submitted_at: datetime | None,
    settled_at: datetime | None = None,
    now: datetime | None = None,
) -> ClockStatus:
    limit_h = float(SHA_SETTLEMENT_MAX_DAYS * 24)
    if settled_at is not None:
        elapsed_h = 0.0
        if submitted_at is not None:
            elapsed_h = max(
                0.0,
                (_ensure_utc(settled_at) - _ensure_utc(submitted_at)).total_seconds() / 3600.0,
            )
        return ClockStatus(
            name="sha_10_day_settlement",
            elapsed_hours=round(elapsed_h, 2),
            remaining_hours=round(max(0.0, limit_h - elapsed_h), 2),
            limit_hours=limit_h,
            is_expired=False,
            is_near_timeout=False,
            status_label="completed",
        )
    if submitted_at is None:
        return ClockStatus(
            name="sha_10_day_settlement",
            elapsed_hours=0.0,
            remaining_hours=limit_h,
            limit_hours=limit_h,
            is_expired=False,
            is_near_timeout=False,
            status_label="amber",
        )
    now_dt = _ensure_utc(now or utc_now())
    elapsed_h = max(0.0, (now_dt - _ensure_utc(submitted_at)).total_seconds() / 3600.0)
    remaining_h = max(0.0, limit_h - elapsed_h)
    is_expired = remaining_h <= 0.0
    is_near = (not is_expired) and (remaining_h <= 24.0)
    label = "red" if (is_expired or is_near) else "green"
    return ClockStatus(
        name="sha_10_day_settlement",
        elapsed_hours=round(elapsed_h, 2),
        remaining_hours=round(remaining_h, 2),
        limit_hours=limit_h,
        is_expired=is_expired,
        is_near_timeout=is_near,
        status_label=label,
    )


def spend_given_by(case: AccidentCase, cutoff: datetime) -> int:
    """Treatment charges recorded on TMS at or before the cut-off.

    Cases stored before charges carried their time hold one total: it was set at registration, so it counts
    from then."""
    entries = case.treatment.spend_entries
    if not entries:
        start = case.treatment.registered_at or case.police.edar_sent_at
        return case.treatment.spend_inr if start is not None and start <= cutoff else 0
    return sum(e.amount_inr for e in entries if e.at <= cutoff)


def claimable_amount(case: AccidentCase) -> tuple[int, list[str]]:
    """What the claim may ask for, with why it is less than the bill: after a police timeout or a rejection of a
    life-threatening case, cover ended, so only treatment given before the cut-off counts; and the ₹1.5 lakh cap."""
    notes: list[str] = []
    amount = case.claim.claimed_inr or case.treatment.spend_inr
    police_status = derive_police_status(case)
    cutoff: datetime | None = None
    if police_status == "timed_out" and case.police.edar_sent_at is not None:
        cutoff = case.police.edar_sent_at + timedelta(hours=case.police.confirmation_window_hours)
    elif police_status == "rejected" and case.treatment.life_threatening:
        cutoff = case.police.decided_at
    if cutoff is not None:
        before = spend_given_by(case, cutoff)
        if before < amount:
            notes.append(
                f"₹{amount - before:,} of treatment was given after cover ended and is not claimed under PM-RAHAT."
            )
        amount = min(amount, before)
    if amount > PM_RAHAT_CAP_INR:
        notes.append(f"Claimed amount ₹{amount:,} exceeds PM-RAHAT cap; reimbursable capped at ₹{PM_RAHAT_CAP_INR:,}.")
    return min(max(0, amount), PM_RAHAT_CAP_INR), notes


def compute_claim_eligibility(case: AccidentCase) -> ClaimEligibilityResult:
    missing: list[str] = []
    warnings: list[str] = []
    police_status = derive_police_status(case)

    if not case.treatment.pm_rahat_tx_id:
        missing.append("PM-RAHAT Treatment ID (TMS 2.0 registration)")
    if case.hospital is None or not case.hospital.is_pm_rahat_designated:
        missing.append("PM-RAHAT designated / empanelled hospital confirmation")

    # After a timeout or a rejection, cover ends: only treatment given before the cut-off is payable (see
    # claimable_amount), and the claim goes to authorised financial review (PM-RAHAT guidelines).
    if police_status == "timed_out":
        warnings.append(
            "The police eDAR window timed out: cover ended at the deadline. Only treatment given before it is "
            "claimed, and the claim goes to authorised financial review."
        )
    elif police_status == "rejected":
        if case.treatment.life_threatening:
            warnings.append(
                "Police rejected it as not a road accident: only the life-threatening treatment given before "
                "their decision is claimed, and the claim goes to authorised financial review."
            )
        else:
            missing.append("Police eDAR confirmation (rejected non-life-threatening case goes to authorised financial review)")
    elif case.police.confirmed_at is None:
        missing.append("Police eDAR confirmation within 24/48-hour window")

    if not case.claim.itemized_bills_attached:
        missing.append("Itemized hospital bills")
    if not case.claim.discharge_summary_attached:
        missing.append("Clinical / discharge summary")

    reimbursable, notes = claimable_amount(case)
    warnings.extend(notes)
    if reimbursable <= 0:
        missing.append("Positive treatment bill amount")

    return ClaimEligibilityResult(
        eligible=len(missing) == 0,
        reimbursable_inr=reimbursable if len(missing) == 0 else 0,
        missing_requirements=missing,
        warnings=warnings,
        citations=[
            "PM-RAHAT Cashless Treatment Scheme Guidelines §4.2 (₹1.5 lakh / 7-day cap)",
            "NHA TMS 2.0 & SHA Claim Settlement SOP §6.1 (10-day settlement & eDAR prerequisite)",
        ],
    )


def derive_police_status(case: AccidentCase, now: datetime | None = None) -> str:
    """not_requested | pending | confirmed | rejected | transferred | timed_out (clock ran out, no decision).

    transferred: sent on to another district's police, where it waits for their decision on the same window.

    A timeout is not a rejection: treatment already given in the window stays reimbursable, while a
    rejection goes to authorised financial review. Both stop further PM-RAHAT coverage.
    """
    police = case.police
    if police.decision in ("confirmed", "rejected"):
        return police.decision
    if police.confirmed_at is not None:
        return "confirmed"
    if police.edar_sent_at is None:
        return "not_requested"
    clock = compute_police_clock(police.edar_sent_at, police.confirmation_window_hours, None, now)
    if clock.is_expired:
        return "timed_out"
    return "transferred" if police.decision == "transferred" else "pending"


def compute_compensation_options(
    is_hit_and_run: bool,
    outcome_severity: Literal["death", "grievous_injury", "non_grievous"] = "grievous_injury",
) -> list[CompensationRoute]:
    routes: list[CompensationRoute] = []
    if is_hit_and_run:
        if outcome_severity == "death":
            amt = HIT_AND_RUN_DEATH_INR
            desc = (
                "MoRTH Hit-and-Run Compensation Scheme: ₹2,00,000 fixed relief for death. A separate scheme "
                "from PM-RAHAT treatment cover: the two are not added together, and the rules can adjust one "
                "against the other."
            )
        elif outcome_severity == "grievous_injury":
            amt = HIT_AND_RUN_GRIEVOUS_INR
            desc = (
                "MoRTH Hit-and-Run Compensation Scheme: ₹50,000 fixed relief for grievous hurt. A separate scheme "
                "from PM-RAHAT treatment cover: the two are not added together, and the rules can adjust one "
                "against the other."
            )
        else:
            amt = 0
            desc = "Hit-and-run Solatium relief applies to death (₹2,00,000) or grievous hurt (₹50,000)."
        routes.append(
            CompensationRoute(
                route_type="hit_and_run",
                eligible_amount_inr=amt,
                description=desc,
                required_documents=[
                    "FIR / Police eDAR report confirming hit-and-run",
                    "Hospital injury / post-mortem report",
                    "Claimant ID (Aadhaar) & bank passbook for DBT",
                    "Form I application to Claims Enquiry Officer (SDM/Tehsildar)",
                ],
                deadline_note="File with Claims Enquiry Officer promptly; GIC processes payout after SDM recommendation.",
                citations=[
                    "MoRTH Compensation to Victims of Hit and Run Motor Accidents Scheme, 2022 §3-§5",
                ],
            )
        )
    else:
        routes.append(
            CompensationRoute(
                route_type="mact",
                eligible_amount_inr=None,
                description="Motor Accident Claims Tribunal (MACT) third-party insurance / owner compensation claim (amount assessed by tribunal based on injury/income loss).",
                required_documents=[
                    "FIR & Detailed Accident Report (DAR / eDAR)",
                    "Hospital treatment records, bills & disability certificate (if any)",
                    "Vehicle & third-party insurance policy details",
                    "Victim/claimant identity, income proof & bank details",
                ],
                deadline_note="Under Motor Vehicles (Amendment) Act, MACT claims should be filed within 6 months of the accident (DAR is auto-transmitted to MACT).",
                citations=[
                    "Motor Vehicles Act §166 & §159 (eDAR to MACT fast-track transmission)",
                ],
            )
        )
    return routes


def compute_good_samaritan_eligibility(
    has_hospital_cert: bool,
    has_police_cert: bool,
    assisted_in_golden_hour: bool = True,
) -> GoodSamaritanEligibility:
    missing: list[str] = []
    if not assisted_in_golden_hour:
        missing.append("Verification of emergency hospital transport/assistance within golden hour")
    if not has_hospital_cert:
        missing.append("Hospital admission acknowledgment certificate")
    if not has_police_cert:
        missing.append("Police station Good Samaritan acknowledgment")

    return GoodSamaritanEligibility(
        eligible_for_filing=len(missing) == 0,
        reward_amount_inr=GOOD_SAMARITAN_REWARD_INR,
        missing_certificates=missing,
        citations=[
            "MoRTH Good Samaritan Protection Rules (Section 134A, MV Act)",
            "MoRTH Scheme for Grant of Award to the Good Samaritan (₹25,000 per incident)",
        ],
    )
