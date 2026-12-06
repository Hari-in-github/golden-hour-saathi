export type RoleAgent =
  | "bystander"
  | "desk_copilot"
  | "police_caller"
  | "claim_billing"
  | "family_support"
  | "staff_copilot"
  | "system";

export type LanguageCode = "hi" | "ta" | "hi-en" | "en" | "bho";

export type FunnelStage =
  | "crash_reported"
  | "in_hospital_60m"
  | "case_registered"
  | "police_confirmed"
  | "claim_settled";

export interface PatientInfo {
  name: string;
  identity_status: "unidentified" | "identified";
  age: number | null;
  age_is_estimate: boolean;
  gender: string | null;
  injury_summary: string;
  crash_location: string;
  highway_or_road: string;
  vehicle_type: string;
  is_hit_and_run: boolean;
  has_pmjay: boolean;
  has_private_insurance: boolean;
  family_phone: string | null;
  family_language: LanguageCode | null;
}

export interface HospitalInfo {
  hospital_id: string;
  name: string;
  district: string;
  city: string;
  address: string;
  distance_km: number | null;
  eta_minutes: number | null;
  is_pm_rahat_designated: boolean;
  trauma_level: string;
  phone: string;
  pre_alerted_at: string | null;
}

export interface PoliceRecord {
  station_name: string;
  officer_name: string | null;
  officer_phone: string | null;
  edar_id: string | null;
  edar_sent_at: string | null;
  confirmation_window_hours: number;
  confirmed_at: string | null;
  spoken_confirmation_transcript: string | null;
  escalated_to_collector: boolean;
  decision: "pending" | "confirmed" | "info_requested" | "rejected" | "transferred";
  assigned_officer: string | null;
  transferred_to: string | null;
  decision_reason: string | null;
  decided_at: string | null;
}

export interface BillLineItem {
  item_name: string;
  category: string;
  amount_inr: number;
}

export interface TreatmentLedger {
  pm_rahat_tx_id: string | null;
  registered_at: string | null;
  admitted_at: string | null;
  spend_inr: number;
  cap_inr: number;
  max_days: number;
  no_deposit_notified_family: boolean;
  no_deposit_notified_billing: boolean;
  family_notice_language: LanguageCode | null;
  handed_off_to_doctor: boolean;
  doctor_name: string | null;
  life_threatening: boolean | null;
  life_threatening_declared_by: string | null;
  discharge_ready?: boolean;
  discharged_at?: string | null;
  discharge_summary_text?: string | null;
  final_bill_items?: BillLineItem[];
}

export interface ClaimPack {
  claim_id: string | null;
  status: string;
  claimed_inr: number;
  approved_inr: number;
  itemized_bills_attached: boolean;
  discharge_summary_attached: boolean;
  discharge_summary_id?: string | null;
  itemized_bill_id?: string | null;
  police_confirmation_attached: boolean;
  sha_reference_id: string | null;
  validation_errors: string[];
}

export interface GoodSamaritanReward {
  bystander_name: string | null;
  hospital_certificate_id: string | null;
  police_certificate_id: string | null;
  reward_amount_inr: number;
  status: string;
}

export interface AuditEvent {
  event_id: string;
  case_id: string;
  timestamp: string;
  actor_role: RoleAgent;
  action: string;
  detail: string;
  confirmed_by_human: boolean;
  latency_ms: number | null;
  citations: string[];
}

export interface PendingAction {
  action_id: string;
  case_id: string;
  tool_name: string;
  actor_role: RoleAgent;
  readback_text: string;
  confirmed: boolean;
}

export interface AccidentCase {
  case_id: string;
  district: string;
  created_at: string;
  crash_time: string;
  stage: FunnelStage;
  caller_language: LanguageCode;
  emergency_112_connected: boolean;
  patient: PatientInfo;
  hospital: HospitalInfo | null;
  police: PoliceRecord;
  treatment: TreatmentLedger;
  claim: ClaimPack;
  good_samaritan: GoodSamaritanReward;
  pending_actions: PendingAction[];
  audit_log: AuditEvent[];
  audio_minutes_used: number;
  estimated_cost_inr: number;
}

export interface ClockStatus {
  name: string;
  elapsed_hours: number;
  remaining_hours: number;
  limit_hours: number;
  is_expired: boolean;
  is_near_timeout: boolean;
  status_label: "green" | "amber" | "red" | "completed";
}

export interface TreatmentCoverageCheck {
  spend_inr: number;
  cap_inr: number;
  remaining_inr: number;
  utilization_pct: number;
  day_of_treatment: number;
  days_remaining: number;
  cap_reached: boolean;
  day_limit_reached: boolean;
  handover_recommended: boolean;
  handover_target: string | null;
  alerts: string[];
}

export interface GoldenHourCheck {
  elapsed_minutes: number;
  within_golden_hour: boolean;
  remaining_minutes: number;
  status: string;
}

export interface ClaimEligibilityResult {
  eligible: boolean;
  reimbursable_inr: number;
  missing_requirements: string[];
  warnings: string[];
  citations: string[];
}

export interface CompensationRoute {
  route_type: string;
  eligible_amount_inr: number | null;
  description: string;
  required_documents: string[];
  deadline_note: string;
  citations: string[];
}

export interface CaseDetailResponse {
  case: AccidentCase;
  golden_hour: GoldenHourCheck;
  police_clock: ClockStatus;
  police_status: PoliceStatus;
  treatment_coverage: TreatmentCoverageCheck;
  sha_clock: ClockStatus;
  claim_eligibility: ClaimEligibilityResult;
  compensation_routes: CompensationRoute[];
}

export interface StationBottleneck {
  station_name: string;
  cases_near_timeout: number;
  cases_expired: number;
  case_ids: string[];
}

export interface DistrictFunnelStats {
  district: string;
  crashes_reported: number;
  in_hospital_60m: number;
  case_registered: number;
  police_confirmed: number;
  claim_settled: number;
  total_secured_inr: number;
  total_estimated_cost_inr: number;
  station_bottlenecks: StationBottleneck[];
}

export interface TelemetrySummary {
  live_turns: number;
  timed_turns: number;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  languages_heard: string[];
  live_cases: number;
  live_audio_minutes: number;
  live_cost_inr: number;
  avg_cost_per_live_case_inr: number | null;
  cost_rate_inr_per_min: number;
}

export interface DashboardCaseSummary {
  case_id: string;
  patient_name: string;
  stage: FunnelStage;
  tx_id: string | null;
  station: string;
  police_clock: ClockStatus;
  spend_inr: number;
  claim_status: string;
}

export interface DashboardOverviewResponse {
  funnel: DistrictFunnelStats;
  telemetry: TelemetrySummary;
  recent_cases: DashboardCaseSummary[];
}

export interface StaffCopilotResponse {
  answer: string;
  at_risk_case_ids: string[];
  citations: string[];
}

export interface AgentCard {
  agent_id: string;
  name: string;
  role: RoleAgent;
  description: string;
  languages: string[];
  capabilities: string[];
}

export interface TranscriptItem {
  id: string;
  speaker: "user" | "agent" | "system";
  text: string;
  language?: string;
  citations?: string[];
  latencyMs?: number;
  timestamp: string;
  turnId?: string;
  detail?: string;
  sources?: string[];
  system?: string;
}

export type PoliceStatus = "not_requested" | "pending" | "confirmed" | "info_requested" | "rejected" | "transferred" | "timed_out";
