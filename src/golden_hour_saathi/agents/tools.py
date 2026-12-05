from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from golden_hour_saathi.domain.models import (
    AccidentCase,
    AuditEvent,
    FunnelStage,
    LanguageCode,
    PendingAction,
    RoleAgent,
    utc_now,
)
from golden_hour_saathi.domain.rules import (
    compute_compensation_options,
    compute_golden_hour_status,
    compute_good_samaritan_eligibility,
    compute_police_clock,
    compute_sha_clock,
    compute_treatment_coverage,
)
from golden_hour_saathi.domain.state_machine import advance_funnel_stage
from golden_hour_saathi.integrations import (
    HospitalLocator,
    MockEDARClient,
    MockSHAClient,
    MockTMSClient,
    NotificationService,
)
from golden_hour_saathi.kb.retriever import KnowledgeRetriever, get_retriever
from golden_hour_saathi.storage.repository import CaseRepository

_AFFIRMATIVE_PATTERNS = re.compile(
    r"\b(haan|han|hanji|ji|yes|yeah|yep|confirm|confirmed|ok|okay|theek|thik|kar\s*do|bhej\s*do|"
    r"aama|aamam|sari|proceed|go\s*ahead)\b|हाँ|हां|जी|ठीक|ஆமா|சரி",
    re.IGNORECASE,
)


def is_affirmative_confirmation(text: str) -> bool:
    return bool(_AFFIRMATIVE_PATTERNS.search(text.strip()))


def _parse_language(lang: str | LanguageCode) -> LanguageCode:
    if isinstance(lang, LanguageCode):
        return lang
    normalized = lang.strip().lower()
    mapping = {
        "hi": LanguageCode.HINDI,
        "hindi": LanguageCode.HINDI,
        "ta": LanguageCode.TAMIL,
        "tamil": LanguageCode.TAMIL,
        "hi-en": LanguageCode.HINGLISH,
        "hinglish": LanguageCode.HINGLISH,
        "bho": LanguageCode.BHOJPURI,
        "bhojpuri": LanguageCode.BHOJPURI,
        "en": LanguageCode.ENGLISH,
        "english": LanguageCode.ENGLISH,
    }
    return mapping.get(normalized, LanguageCode.HINGLISH)


class CaseToolkit:
    """Safety-gated tools shared by ADK agents, Voice Live gateway, and REST endpoints."""

    def __init__(
        self,
        repo: CaseRepository,
        retriever: KnowledgeRetriever | None = None,
    ) -> None:
        self.repo = repo
        self.retriever = retriever or get_retriever()
        self.tms = MockTMSClient()
        self.edar = MockEDARClient()
        self.sha = MockSHAClient()
        self.locator = HospitalLocator()
        self.notifier = NotificationService()

    async def _get_or_create_case(self, case_id: str) -> AccidentCase:
        case = await self.repo.get_case(case_id)
        if case is None:
            case = AccidentCase(case_id=case_id)
            await self.repo.save_case(case)
        return case

    def _add_audit(
        self,
        case: AccidentCase,
        role: RoleAgent,
        action: str,
        detail: str,
        confirmed: bool = False,
        citations: list[str] | None = None,
        latency_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        evt = AuditEvent(
            event_id=f"EVT-{uuid.uuid4().hex[:8].upper()}",
            case_id=case.case_id,
            actor_role=role,
            action=action,
            detail=detail,
            confirmed_by_human=confirmed,
            latency_ms=latency_ms,
            citations=citations or [],
            metadata=metadata or {},
        )
        case.audit_log.append(evt)
        return evt

    # ------------------------------------------------------------------
    # Grounded Read & Guidance Tools (non-mutating / safe immediate exec)
    # ------------------------------------------------------------------

    def lookup_grounded_rule(self, query: str, category: str | None = None) -> dict[str, Any]:
        hits = self.retriever.search(query=query, category=category, top_k=3)
        return {
            "passages": [
                {
                    "id": h.entry.id,
                    "title": h.entry.title,
                    "content": h.entry.content,
                    "citation": h.entry.citation,
                }
                for h in hits
            ],
            "citations": [h.entry.citation for h in hits],
        }

    def get_first_aid_guidance(self, symptoms_description: str) -> dict[str, Any]:
        hits = self.retriever.search(query=symptoms_description, category="first_aid", top_k=2)
        return {
            "non_diagnostic_notice": (
                "Non-diagnostic bystander guidance only. Always coordinate with 112 and trauma doctors."
            ),
            "steps": [h.entry.content for h in hits],
            "citations": [h.entry.citation for h in hits],
        }

    def explain_good_samaritan_rights(self) -> dict[str, Any]:
        hits = self.retriever.search("good samaritan protection 134a reward", category="good_samaritan", top_k=2)
        return {
            "rights": [h.entry.content for h in hits],
            "reward_inr": 25_000,
            "citations": [h.entry.citation for h in hits],
        }

    async def connect_112_and_alert_hospital(
        self,
        case_id: str,
        location_query: str = "NH-44",
        district: str = "Lucknow",
        lat: float | None = None,
        lng: float | None = None,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        hospital = await self.locator.find_nearest(
            location_query=location_query,
            district=district,
            lat=lat,
            lng=lng,
        )
        case.emergency_112_connected = True
        case.hospital = hospital
        if location_query:
            case.patient.crash_location = case.patient.crash_location or location_query
        alert = self.notifier.send_hospital_pre_alert(
            hospital.phone,
            f"Case {case.case_id} at {location_query}; ETA {hospital.eta_minutes} min",
        )
        self._add_audit(
            case,
            RoleAgent.BYSTANDER,
            "connect_112_and_alert_hospital",
            f"Connected 112 and pre-alerted {hospital.name} ({hospital.eta_minutes} min away).",
            confirmed=True,
            citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "MV Act §134A & MoRTH Good Samaritan Rules 2020"],
        )
        await self.repo.save_case(case)
        return {
            "case_id": case.case_id,
            "connected_112": True,
            "hospital": hospital.model_dump(mode="json"),
            "alert_message": alert.text,
        }

    async def mark_hospital_admitted(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        case.treatment.admitted_at = case.treatment.admitted_at or utc_now()
        advance_funnel_stage(case, FunnelStage.IN_HOSPITAL_GOLDEN_HOUR)
        gh = compute_golden_hour_status(case.crash_time, case.treatment.admitted_at)
        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "hospital_admission_recorded",
            f"Victim admitted ({gh.elapsed_minutes} min post-crash; status={gh.status}).",
            confirmed=True,
        )
        await self.repo.save_case(case)
        return gh.model_dump(mode="json")

    async def check_treatment_limits(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        cov = compute_treatment_coverage(
            spend_inr=case.treatment.spend_inr,
            admitted_at=case.treatment.admitted_at,
            has_pmjay=case.patient.has_pmjay,
            has_private_insurance=case.patient.has_private_insurance,
        )
        return cov.model_dump(mode="json")

    async def check_police_clock(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        clk = compute_police_clock(
            edar_sent_at=case.police.edar_sent_at,
            window_hours=case.police.confirmation_window_hours,
            confirmed_at=case.police.confirmed_at,
        )
        return {
            "case_id": case.case_id,
            "station_name": case.police.station_name,
            "edar_id": case.police.edar_id,
            "clock": clk.model_dump(mode="json"),
            "escalate_to_collector": clk.is_expired or clk.is_near_timeout,
        }

    async def check_claim_pack(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        res = self.sha.check_claim_pack(case)
        sha_clk = compute_sha_clock(case.claim.submitted_at, case.claim.settled_at)
        await self.repo.save_case(case)
        return {
            "eligibility": res.model_dump(mode="json"),
            "sha_clock": sha_clk.model_dump(mode="json"),
        }

    async def get_family_compensation_guidance(
        self,
        case_id: str,
        outcome_severity: Literal["death", "grievous_injury", "non_grievous"] = "grievous_injury",
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        routes = compute_compensation_options(
            is_hit_and_run=case.patient.is_hit_and_run,
            outcome_severity=outcome_severity,
        )
        return {
            "case_id": case.case_id,
            "is_hit_and_run": case.patient.is_hit_and_run,
            "routes": [r.model_dump(mode="json") for r in routes],
        }

    async def check_good_samaritan_reward(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        res = compute_good_samaritan_eligibility(
            has_hospital_cert=bool(case.good_samaritan.hospital_certificate_id),
            has_police_cert=bool(case.good_samaritan.police_certificate_id),
        )
        return res.model_dump(mode="json")

    # ------------------------------------------------------------------
    # State-Mutating Tools WITH Read-Back Confirmation Gate
    # ------------------------------------------------------------------

    async def request_or_execute_open_pm_rahat_and_edar(
        self,
        case_id: str,
        patient_name: str,
        age: int | None = None,
        injury_summary: str = "",
        station_name: str = "Station 14",
        family_language: str = "ta",
        initial_spend_inr: int = 18_400,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        lang = _parse_language(family_language)
        params = {
            "patient_name": patient_name,
            "age": age,
            "injury_summary": injury_summary,
            "station_name": station_name,
            "family_language": lang.value,
            "initial_spend_inr": initial_spend_inr,
        }
        if not confirm_immediately:
            readback = (
                f"Read-back: Open PM-RAHAT case for {patient_name}"
                f"{f' (age {age})' if age else ''}, send eDAR to {station_name}, "
                f"and tell family in {lang.value}: 'no deposit, treatment is free up to ₹1.5 lakh'. "
                "Please say 'haan' / confirm to execute."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="open_pm_rahat_and_edar",
                actor_role=RoleAgent.DESK_COPILOT,
                readback_text=readback,
                parameters=params,
            )
            case.pending_actions.append(pending)
            self._add_audit(
                case,
                RoleAgent.DESK_COPILOT,
                "readback_requested_open_pm_rahat",
                readback,
                confirmed=False,
            )
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }

        return await self._execute_open_pm_rahat_and_edar(case, params)

    async def _execute_open_pm_rahat_and_edar(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        case.patient.name = params.get("patient_name") or case.patient.name
        if params.get("age") is not None:
            case.patient.age = int(params["age"])
        if params.get("injury_summary"):
            case.patient.injury_summary = params["injury_summary"]
        lang = _parse_language(params.get("family_language", "ta"))
        case.patient.family_language = lang

        if case.hospital is None:
            case.hospital = await self.locator.find_nearest(district=case.district)

        tms_res = self.tms.open_case(case, initial_spend_inr=int(params.get("initial_spend_inr", 0)))
        edar_res = self.edar.send_edar(case, station_name=params.get("station_name") or case.police.station_name)

        notice = self.notifier.send_family_no_deposit_notice(
            case.patient.family_phone or "+91-9000000000",
            lang,
            tms_res.tx_id,
        )
        case.treatment.no_deposit_notified_family = True
        case.treatment.family_notice_language = lang

        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "open_pm_rahat_and_edar",
            (
                f"Opened PM-RAHAT {tms_res.tx_id}, sent eDAR {edar_res.edar_id} to {edar_res.station_name} "
                f"({edar_res.window_hours}h window), notified family in {lang.value}: no deposit."
            ),
            confirmed=True,
            citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "TMS 2.0 – eDAR SOP §5.1-§5.4"],
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "tx_id": tms_res.tx_id,
            "edar_id": edar_res.edar_id,
            "window_hours": edar_res.window_hours,
            "family_notice": notice.text,
            "stage": case.stage.value,
        }

    async def request_or_execute_police_confirmation(
        self,
        case_id: str,
        officer_name: str,
        spoken_transcript: str,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        params = {
            "officer_name": officer_name,
            "spoken_transcript": spoken_transcript,
        }
        if not confirm_immediately:
            readback = (
                f"Read-back: Record spoken eDAR confirmation from {officer_name} "
                f"({case.police.station_name}) for {case.police.edar_id or case.case_id}? "
                "Say 'haan' / confirm to lock confirmation."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="record_police_confirmation",
                actor_role=RoleAgent.POLICE_CALLER,
                readback_text=readback,
                parameters=params,
            )
            case.pending_actions.append(pending)
            self._add_audit(
                case,
                RoleAgent.POLICE_CALLER,
                "readback_requested_police_confirm",
                readback,
                confirmed=False,
            )
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_police_confirmation(case, params)

    async def _execute_police_confirmation(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        res = self.edar.record_confirmation(
            case,
            officer_name=params["officer_name"],
            spoken_transcript=params["spoken_transcript"],
        )
        self._add_audit(
            case,
            RoleAgent.POLICE_CALLER,
            "police_confirmation_recorded",
            f"Recorded spoken confirmation from {res.officer_name} ({res.edar_id}): '{res.transcript}'",
            confirmed=True,
            citations=["TMS 2.0 – eDAR SOP §5.1-§5.4"],
        )
        await self.repo.save_case(case)
        return {"status": "executed", **res.model_dump(mode="json"), "stage": case.stage.value}

    async def escalate_police_timeout(self, case_id: str) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        case.police.escalated_to_collector = True
        case.police.escalated_at = utc_now()
        self._add_audit(
            case,
            RoleAgent.POLICE_CALLER,
            "escalate_to_collector",
            f"Escalated {case.case_id} ({case.police.station_name}) to District Collector / Nodal Officer.",
            confirmed=True,
            citations=["TMS 2.0 – eDAR SOP §5.1-§5.4"],
        )
        await self.repo.save_case(case)
        return {"status": "escalated", "case_id": case.case_id, "escalated_at": case.police.escalated_at.isoformat()}

    async def request_or_execute_submit_claim(
        self,
        case_id: str,
        settle_immediately: bool = True,
        attach_bills: bool = True,
        attach_discharge_summary: bool = True,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        params = {
            "settle_immediately": settle_immediately,
            "attach_bills": attach_bills,
            "attach_discharge_summary": attach_discharge_summary,
        }
        if not confirm_immediately:
            amt = min(case.claim.claimed_inr or case.treatment.spend_inr, 150_000)
            readback = (
                f"Read-back: Verify and submit PM-RAHAT claim for {case.treatment.pm_rahat_tx_id or case.case_id} "
                f"of ₹{amt:,} to SHA/GIC? Say 'haan' / confirm to submit."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="submit_sha_claim",
                actor_role=RoleAgent.CLAIM_FAMILY,
                readback_text=readback,
                parameters=params,
            )
            case.pending_actions.append(pending)
            self._add_audit(
                case,
                RoleAgent.CLAIM_FAMILY,
                "readback_requested_submit_claim",
                readback,
                confirmed=False,
            )
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_submit_claim(case, params)

    async def _execute_submit_claim(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        if params.get("attach_bills", True):
            case.claim.itemized_bills_attached = True
        if params.get("attach_discharge_summary", True):
            case.claim.discharge_summary_attached = True
        res = self.sha.submit_claim(case, settle_immediately=bool(params.get("settle_immediately", True)))
        self._add_audit(
            case,
            RoleAgent.CLAIM_FAMILY,
            "submit_sha_claim",
            f"Submitted claim {res.claim_id} ({res.sha_reference_id}) for ₹{res.reimbursable_inr:,}; status={res.status}.",
            confirmed=True,
            citations=res.eligibility.citations,
        )
        await self.repo.save_case(case)
        return {"status": "executed", **res.model_dump(mode="json"), "stage": case.stage.value}

    async def handoff_to_doctor(self, case_id: str, doctor_name: str = "Dr. On-Duty Trauma") -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        case.treatment.handed_off_to_doctor = True
        case.treatment.doctor_name = doctor_name
        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "handoff_to_doctor",
            f"Handed off clinical care decisions to {doctor_name} with PM-RAHAT TX {case.treatment.pm_rahat_tx_id}.",
            confirmed=True,
        )
        await self.repo.save_case(case)
        return {"status": "handed_off", "doctor_name": doctor_name, "case_id": case.case_id}

    async def file_good_samaritan_reward(
        self,
        case_id: str,
        bystander_name: str,
        bystander_phone: str = "",
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        params = {"bystander_name": bystander_name, "bystander_phone": bystander_phone}
        if not confirm_immediately:
            readback = (
                f"Read-back: File ₹25,000 Good Samaritan award for {bystander_name} on case {case.case_id}? "
                "Say 'haan' / confirm to submit."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="file_good_samaritan_reward",
                actor_role=RoleAgent.CLAIM_FAMILY,
                readback_text=readback,
                parameters=params,
            )
            case.pending_actions.append(pending)
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_good_samaritan_reward(case, params)

    async def _execute_good_samaritan_reward(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        case.good_samaritan.bystander_name = params["bystander_name"]
        case.good_samaritan.bystander_phone = params.get("bystander_phone") or case.good_samaritan.bystander_phone
        case.good_samaritan.hospital_certificate_id = case.good_samaritan.hospital_certificate_id or f"CERT-HOSP-{case.case_id[-4:]}"
        case.good_samaritan.police_certificate_id = case.good_samaritan.police_certificate_id or f"CERT-POL-{case.case_id[-4:]}"
        case.good_samaritan.status = "filed"
        case.good_samaritan.filed_at = utc_now()
        self._add_audit(
            case,
            RoleAgent.CLAIM_FAMILY,
            "file_good_samaritan_reward",
            f"Filed ₹25,000 Good Samaritan reward for {case.good_samaritan.bystander_name}.",
            confirmed=True,
            citations=["MoRTH Good Samaritan Award Scheme §4"],
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "reward_amount_inr": case.good_samaritan.reward_amount_inr,
            "hospital_certificate_id": case.good_samaritan.hospital_certificate_id,
            "police_certificate_id": case.good_samaritan.police_certificate_id,
        }

    async def confirm_pending_action(self, case_id: str, action_id: str | None = None) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        unconfirmed = [a for a in case.pending_actions if not a.confirmed]
        if not unconfirmed:
            return {"status": "no_pending_action"}

        target = None
        if action_id:
            for a in unconfirmed:
                if a.action_id == action_id:
                    target = a
                    break
        else:
            target = unconfirmed[-1]

        if target is None:
            return {"status": "action_not_found", "action_id": action_id}

        target.confirmed = True
        if target.tool_name == "open_pm_rahat_and_edar":
            res = await self._execute_open_pm_rahat_and_edar(case, target.parameters)
        elif target.tool_name == "record_police_confirmation":
            res = await self._execute_police_confirmation(case, target.parameters)
        elif target.tool_name == "submit_sha_claim":
            res = await self._execute_submit_claim(case, target.parameters)
        elif target.tool_name == "file_good_samaritan_reward":
            res = await self._execute_good_samaritan_reward(case, target.parameters)
        else:
            res = {"status": "unsupported_tool", "tool_name": target.tool_name}

        return {"confirmed_action_id": target.action_id, "tool_name": target.tool_name, **res}
