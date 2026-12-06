from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class FunnelStage(StrEnum):
    CRASH_REPORTED = "crash_reported"
    IN_HOSPITAL_GOLDEN_HOUR = "in_hospital_60m"
    CASE_REGISTERED = "case_registered"
    POLICE_CONFIRMED = "police_confirmed"
    CLAIM_SETTLED = "claim_settled"


class RoleAgent(StrEnum):
    BYSTANDER = "bystander"
    DESK_COPILOT = "desk_copilot"
    POLICE_CALLER = "police_caller"
    CLAIM_BILLING = "claim_billing"
    FAMILY_SUPPORT = "family_support"
    STAFF_COPILOT = "staff_copilot"
    SYSTEM = "system"


class LanguageCode(StrEnum):
    HINDI = "hi"
    TAMIL = "ta"
    HINGLISH = "hi-en"
    ENGLISH = "en"
    BHOJPURI = "bho"


class PatientInfo(BaseModel):
    name: str = "Unidentified patient"
    # Treatment never waits for identity: a case may stay "unidentified" until police or family identify them.
    identity_status: str = "unidentified"  # unidentified | identified
    age: int | None = None
    age_is_estimate: bool = False
    gender: str | None = None
    injury_summary: str = ""
    crash_location: str = ""
    highway_or_road: str = ""
    vehicle_type: str = ""
    is_hit_and_run: bool = False
    has_pmjay: bool = False
    has_private_insurance: bool = False
    family_phone: str | None = None
    family_language: LanguageCode | None = None  # unknown until staff say it


class HospitalInfo(BaseModel):
    hospital_id: str
    name: str
    district: str
    city: str
    address: str
    lat: float
    lng: float
    distance_km: float | None = None
    eta_minutes: int | None = None
    is_pm_rahat_designated: bool = True
    trauma_level: str = "Level 2 Trauma"
    phone: str = "+91-11-26588500"
    pre_alerted_at: datetime | None = None


class PoliceRecord(BaseModel):
    station_name: str = "Station 14"
    officer_name: str | None = None
    officer_phone: str | None = None
    edar_id: str | None = None
    edar_sent_at: datetime | None = None
    # 24 h normally; 48 h only when the hospital administrator classifies the case as life-threatening.
    confirmation_window_hours: int = 24
    confirmed_at: datetime | None = None
    # The officer's decision. "timed_out" is derived from the clock, never recorded by a person.
    decision: str = "pending"  # pending | confirmed | rejected | transferred (info_requested: older cases)
    # The station officer eDAR routes the request to; the officer decides, signed in to eDAR.
    assigned_officer: str | None = None
    transferred_to: str | None = None  # another district's police, when the officer sends the case on
    decision_reason: str | None = None
    decided_at: datetime | None = None
    spoken_confirmation_transcript: str | None = None
    escalated_to_collector: bool = False  # kept for stored cases: escalated to senior police / nodal officer
    escalated_at: datetime | None = None


class SpendEntry(BaseModel):
    """One treatment charge recorded on TMS, with when it was recorded: what was given before the police deadline
    (or decision) is what stays payable when the police time out or reject the case."""

    amount_inr: int
    at: datetime
    description: str = ""


class BillLineItem(BaseModel):
    item_name: str
    category: str
    amount_inr: int


class TreatmentLedger(BaseModel):
    pm_rahat_tx_id: str | None = None
    registered_at: datetime | None = None
    admitted_at: datetime | None = None
    spend_inr: int = 0
    cap_inr: int = 150_000
    max_days: int = 7
    no_deposit_notified_family: bool = False
    no_deposit_notified_billing: bool = False
    family_notice_language: LanguageCode | None = None
    # Clinical severity is the hospital's decision (administrator), never the agent's.
    life_threatening: bool | None = None
    life_threatening_declared_by: str | None = None
    handed_off_to_doctor: bool = False
    doctor_name: str | None = None
    handover_plan: str | None = None
    spend_entries: list[SpendEntry] = Field(default_factory=list)
    discharge_ready: bool = False
    discharged_at: datetime | None = None
    discharge_summary_text: str | None = None
    final_bill_items: list[BillLineItem] = Field(default_factory=list)


class ClaimPack(BaseModel):
    claim_id: str | None = None
    status: str = "not_started"  # not_started | draft | checked | submitted | settled | rejected
    claimed_inr: int = 0
    approved_inr: int = 0
    itemized_bills_attached: bool = False
    discharge_summary_attached: bool = False
    discharge_summary_id: str | None = None
    itemized_bill_id: str | None = None
    police_confirmation_attached: bool = False
    flash_audit_summary: str | None = None
    validation_errors: list[str] = Field(default_factory=list)
    submitted_at: datetime | None = None
    settled_at: datetime | None = None
    sha_reference_id: str | None = None


class GoodSamaritanReward(BaseModel):
    bystander_name: str | None = None
    bystander_phone: str | None = None
    hospital_certificate_id: str | None = None
    police_certificate_id: str | None = None
    reward_amount_inr: int = 25_000
    status: str = "not_started"  # not_started | pending_certs | nominated (details sent to police) | approved
    filed_at: datetime | None = None


class CompensationRoute(BaseModel):
    route_type: str  # hit_and_run | mact
    eligible_amount_inr: int | None = None
    description: str
    required_documents: list[str]
    deadline_note: str
    citations: list[str] = Field(default_factory=list)


class ConsentRecord(BaseModel):
    granted: bool = True
    purpose: str = "emergency_trauma_care_and_pm_rahat_claim"
    language: LanguageCode = LanguageCode.HINDI
    recorded_at: datetime = Field(default_factory=utc_now)


def _normalize_legacy_role(value: Any) -> Any:
    if value == "claim_family":
        return RoleAgent.CLAIM_BILLING
    return value


class AuditEvent(BaseModel):
    event_id: str
    case_id: str
    timestamp: datetime = Field(default_factory=utc_now)
    actor_role: RoleAgent
    action: str
    detail: str
    confirmed_by_human: bool = False
    latency_ms: float | None = None
    citations: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("actor_role", mode="before")
    @classmethod
    def _coerce_role(cls, v: Any) -> Any:
        return _normalize_legacy_role(v)


class PendingAction(BaseModel):
    action_id: str
    case_id: str
    tool_name: str
    actor_role: RoleAgent
    readback_text: str
    parameters: dict[str, Any]
    created_at: datetime = Field(default_factory=utc_now)
    confirmed: bool = False

    @field_validator("actor_role", mode="before")
    @classmethod
    def _coerce_role(cls, v: Any) -> Any:
        return _normalize_legacy_role(v)


class ClockStatus(BaseModel):
    name: str
    elapsed_hours: float
    remaining_hours: float
    limit_hours: float
    is_expired: bool
    is_near_timeout: bool
    status_label: str  # green | amber | red | completed


class AccidentCase(BaseModel):
    case_id: str
    district: str = "Lucknow"
    created_at: datetime = Field(default_factory=utc_now)
    crash_time: datetime = Field(default_factory=utc_now)
    stage: FunnelStage = FunnelStage.CRASH_REPORTED
    caller_language: LanguageCode = LanguageCode.HINGLISH
    emergency_112_connected: bool = False
    patient: PatientInfo = Field(default_factory=PatientInfo)
    hospital: HospitalInfo | None = None
    police: PoliceRecord = Field(default_factory=PoliceRecord)
    treatment: TreatmentLedger = Field(default_factory=TreatmentLedger)
    claim: ClaimPack = Field(default_factory=ClaimPack)
    good_samaritan: GoodSamaritanReward = Field(default_factory=GoodSamaritanReward)
    consent: ConsentRecord = Field(default_factory=ConsentRecord)
    pending_actions: list[PendingAction] = Field(default_factory=list)
    audit_log: list[AuditEvent] = Field(default_factory=list)
    audio_minutes_used: float = 0.0
    estimated_cost_inr: float = 0.0


class StationBottleneck(BaseModel):
    station_name: str
    cases_near_timeout: int
    cases_expired: int
    case_ids: list[str]


class DistrictFunnelStats(BaseModel):
    district: str
    crashes_reported: int
    in_hospital_60m: int
    case_registered: int
    police_confirmed: int
    claim_settled: int
    total_secured_inr: int
    total_estimated_cost_inr: float
    station_bottlenecks: list[StationBottleneck]
