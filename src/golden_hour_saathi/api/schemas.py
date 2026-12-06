from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from golden_hour_saathi.domain.models import (
    AccidentCase,
    ClockStatus,
    CompensationRoute,
    DistrictFunnelStats,
    LanguageCode,
    RoleAgent,
)
from golden_hour_saathi.domain.rules import (
    ClaimEligibilityResult,
    GoldenHourCheck,
    GoodSamaritanEligibility,
    TreatmentCoverageCheck,
)
from golden_hour_saathi.voice.metrics import TelemetrySummary


class CreateCaseRequest(BaseModel):
    case_id: str | None = None
    district: str = "Lucknow"
    caller_language: LanguageCode = LanguageCode.HINGLISH
    crash_location: str = "NH-44 Km 18"
    patient_name: str = "Unidentified patient"
    is_hit_and_run: bool = False
    family_language: LanguageCode = LanguageCode.TAMIL


class AgentTurnRequest(BaseModel):
    role: RoleAgent
    text: str
    language: LanguageCode | str | None = None


class ConfirmActionRequest(BaseModel):
    action_id: str | None = None


class StaffCopilotRequest(BaseModel):
    question: str
    district: str | None = "Lucknow"


class AdvanceClockRequest(BaseModel):
    police_hours_elapsed: float | None = None
    treatment_days_elapsed: float | None = None
    add_spend_inr: int = 0


class CaseDetailResponse(BaseModel):
    case: AccidentCase
    golden_hour: GoldenHourCheck
    police_clock: ClockStatus
    police_status: str = "not_requested"
    treatment_coverage: TreatmentCoverageCheck
    sha_clock: ClockStatus
    claim_eligibility: ClaimEligibilityResult
    compensation_routes: list[CompensationRoute]
    good_samaritan_eligibility: GoodSamaritanEligibility


class DashboardOverviewResponse(BaseModel):
    funnel: DistrictFunnelStats
    telemetry: TelemetrySummary
    recent_cases: list[dict[str, Any]] = Field(default_factory=list)
