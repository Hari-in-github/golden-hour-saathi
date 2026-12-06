from __future__ import annotations

import random
import re
import uuid
from datetime import timedelta, timezone
from typing import Any, Literal

from golden_hour_saathi.agents.a2a import build_a2a_handoff
from golden_hour_saathi.domain.models import (
    AccidentCase,
    AuditEvent,
    BillLineItem,
    FunnelStage,
    HospitalInfo,
    LanguageCode,
    PendingAction,
    RoleAgent,
    utc_now,
)
from golden_hour_saathi.domain.rules import (
    claimable_amount,
    compute_claim_eligibility,
    compute_compensation_options,
    compute_golden_hour_status,
    compute_good_samaritan_eligibility,
    compute_police_clock,
    compute_sha_clock,
    compute_treatment_coverage,
    derive_police_status,
)
from golden_hour_saathi.domain.state_machine import advance_funnel_stage
from golden_hour_saathi.integrations import (
    HospitalLocator,
    MockEDARClient,
    MockSHAClient,
    MockTMSClient,
    NotificationService,
)
from golden_hour_saathi.integrations.edar_mock import TRANSFER_LIMIT_HOURS, officer_for_station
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


_KNOWN_LANGUAGES = {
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

LANGUAGE_NAMES = {
    LanguageCode.HINDI: "Hindi",
    LanguageCode.TAMIL: "Tamil",
    LanguageCode.HINGLISH: "Hinglish",
    LanguageCode.BHOJPURI: "Bhojpuri",
    LanguageCode.ENGLISH: "English",
}


def _known_language(lang: str | LanguageCode | None) -> LanguageCode | None:
    """The language named, or None when none was given or it is not one the family notice can be sent in."""
    if isinstance(lang, LanguageCode):
        return lang
    if not lang:
        return None
    return _KNOWN_LANGUAGES.get(lang.strip().lower())


def _build_random_discharge_package(
    case: AccidentCase,
    target_total_inr: int | None = None,
) -> tuple[int, list[BillLineItem], str]:
    """Build a randomized clinical discharge summary and itemized final bill summing to exact total INR."""
    total = (
        int(target_total_inr)
        if target_total_inr is not None and target_total_inr > 0
        else (random.randint(32, 118) * 1000 + random.choice([0, 200, 400, 650, 800]))
    )
    templates = [
        ("Emergency Trauma Resuscitation & Wound Care", "Emergency & Stabilization"),
        ("CT Brain / Digital X-Ray & Trauma Lab Panel", "Diagnostics & Lab"),
        ("Orthopedic Debridement, Reduction & Stabilization", "Surgery / Procedure"),
        ("Trauma ICU / High-Dependency Ward Monitoring", "ICU & Ward"),
        ("Emergency Pharmacy, IV Analgesics & Implants", "Pharmacy & Consumables"),
    ]
    weights = [random.randint(10, 35) for _ in templates]
    weight_sum = sum(weights)
    amounts: list[int] = []
    allocated = 0
    for idx, w in enumerate(weights):
        if idx == len(weights) - 1:
            amounts.append(max(0, total - allocated))
        else:
            amt = max(500, int((total * w) / weight_sum / 100) * 100)
            if allocated + amt > total:
                amt = max(0, total - allocated)
            amounts.append(amt)
            allocated += amt

    items = [
        BillLineItem(item_name=name, category=cat, amount_inr=amt)
        for (name, cat), amt in zip(templates, amounts, strict=True)
        if amt > 0
    ]

    injury = case.patient.injury_summary or random.choice([
        "Blunt road-traffic trauma with right lower-limb fracture and soft-tissue laceration",
        "Two-wheeler collision with mild head injury (GCS 15/15) and clavicular contusion",
        "Highway crash trauma with tibial fracture and superficial chest abrasions",
    ])
    procedures = random.choice([
        "Primary ATLS trauma survey, IV fluid resuscitation, wound debridement & closed orthopedic splinting.",
        "CT head & cervical spine clearance, hemostatic suturing, analgesics/tetanus prophylaxis & limb immobilization.",
        "Emergency surgical wound repair, tetanus/antibiotic cover, serial neuro-vascular monitoring & physiotherapy mobilization.",
    ])
    condition = random.choice([
        "Afebrile, hemodynamically stable (BP 118/76 mmHg, SpO2 99% on room air), pain controlled.",
        "Alert and oriented (GCS 15/15), vitals stable, surgical dressing dry and intact.",
        "Vitals stable, tolerating oral diet, neurovascularly intact distally; cleared for supervised home recovery.",
    ])
    follow_up = random.choice([
        "Ortho OPD review in 7 days; stitch/cast check and limb elevation.",
        "Trauma clinic follow-up in 5 days; repeat dressing and red-flag warning signs explained.",
        "Review with treating surgeon after 7 days; continue prescribed oral antibiotics and analgesics.",
    ])
    doctor = case.treatment.doctor_name or "Dr. Ananya Rao"
    hospital = case.hospital.name if case.hospital else "PM-RAHAT Designated Trauma Centre"
    tx = case.treatment.pm_rahat_tx_id or case.case_id
    summary = (
        f"DISCHARGE SUMMARY ({hospital} | TX: {tx})\n"
        f"Patient: {case.patient.name} | Attending: {doctor}\n"
        f"Diagnosis / Injury: {injury}\n"
        f"Course & Procedures: {procedures}\n"
        f"Condition at Discharge: {condition}\n"
        f"Follow-up Plan: {follow_up}\n"
        f"Final PM-RAHAT Bill: ₹{total:,} (Itemized bill & discharge summary attached; zero deposit charged)."
    )
    return total, items, summary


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

    @staticmethod
    def _replace_pending(case: AccidentCase, role: RoleAgent, tool_name: str, pending: PendingAction) -> None:
        case.pending_actions = [
            a
            for a in case.pending_actions
            if not (not a.confirmed and a.actor_role == role and a.tool_name == tool_name)
        ]
        case.pending_actions.append(pending)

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

    async def request_or_execute_call_112(
        self,
        case_id: str,
        location_query: str = "NH-44",
        what_happened: str = "",
        people_hurt: int | None = None,
        district: str = "Lucknow",
        lat: float | None = None,
        lng: float | None = None,
        confirm_immediately: bool = False,
        bystander_name: str | None = None,
        bystander_phone: str | None = None,
    ) -> dict[str, Any]:
        """A joint call: the agent dials 112 with the caller kept on the line and gives the summary; the nearest
        PM-RAHAT hospital is alerted at the same time. Nothing is dialled before the caller's 'haan'."""
        case = await self._get_or_create_case(case_id)
        hospital = await self.locator.find_nearest(location_query=location_query, district=district, lat=lat, lng=lng)
        people = f"{people_hurt} hurt" if people_hurt else "number hurt not known"
        summary = f"Road crash at {location_query}; {what_happened or 'injuries not described yet'}; {people}"
        params = {
            "location_query": location_query,
            "what_happened": what_happened,
            "summary": summary,
            "bystander_name": bystander_name,
            "bystander_phone": bystander_phone,
            "hospital": hospital.model_dump(mode="json"),
        }
        if not confirm_immediately:
            readback = (
                f"Read-back: I will call 112 now and keep you on the line. I will tell them: {summary}. "
                f"I will also alert {hospital.name} ({hospital.eta_minutes} min away). Say 'haan' to call."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="joint_call_112",
                actor_role=RoleAgent.BYSTANDER,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.BYSTANDER, "joint_call_112", pending)
            self._add_audit(case, RoleAgent.BYSTANDER, "readback_requested_call_112", readback)
            await self.repo.save_case(case)
            return {"status": "awaiting_confirmation", "action_id": pending.action_id, "readback_text": readback}
        return await self._execute_call_112(case, params)

    async def _execute_call_112(self, case: AccidentCase, params: dict[str, Any]) -> dict[str, Any]:
        hospital = HospitalInfo.model_validate(params["hospital"])
        case.emergency_112_connected = True
        case.hospital = hospital
        location = params.get("location_query") or ""
        if location:
            case.patient.crash_location = case.patient.crash_location or location
        what_happened = (params.get("what_happened") or "").strip()
        if what_happened and not case.patient.injury_summary:
            case.patient.injury_summary = what_happened
        if params.get("bystander_name"):
            case.good_samaritan.bystander_name = params["bystander_name"]
        if params.get("bystander_phone"):
            case.good_samaritan.bystander_phone = params["bystander_phone"]
        alert = self.notifier.send_hospital_pre_alert(
            hospital.phone,
            f"Case {case.case_id} at {location}; ETA {hospital.eta_minutes} min",
        )
        # Simulated: a real 112 operator answers in their own words and may ask the caller directly.
        reply_112 = "112 operator: details noted, an ambulance is being sent; stay with the patient."
        self._add_audit(
            case,
            RoleAgent.BYSTANDER,
            "joint_call_112",
            f"Joint call with 112, caller on the line: {params['summary']}. Alerted {hospital.name} "
            f"({hospital.eta_minutes} min away).",
            confirmed=True,
            citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)"],
        )
        handoff, _ = build_a2a_handoff(
            case,
            RoleAgent.BYSTANDER,
            RoleAgent.DESK_COPILOT,
            "Incoming golden-hour victim pre-alerted",
            {
                "hospital": hospital.name,
                "eta_minutes": hospital.eta_minutes,
                "injury_summary": case.patient.injury_summary,
            },
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "112 · hospital alert",
            "connected_112": True,
            "told_112": params["summary"],
            "reply_from_112": reply_112,
            "hospital": hospital.model_dump(mode="json"),
            "alert_message": alert.text,
            "handoff": handoff.model_dump(mode="json"),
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
        return {**gh.model_dump(mode="json"), "stage": case.stage.value, "simulated_system": "TMS 2.0"}

    async def add_treatment_spend(
        self,
        case_id: str,
        amount_inr: int,
        description: str = "",
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        if amount_inr <= 0:
            return {"status": "needs_information", "message": "Spend amount to add must be greater than zero."}
        new_total = self.tms.add_spend(case, amount_inr, description.strip())
        cov = compute_treatment_coverage(
            spend_inr=new_total,
            admitted_at=case.treatment.admitted_at,
            has_pmjay=case.patient.has_pmjay,
            has_private_insurance=case.patient.has_private_insurance,
        )
        note = f" ({description.strip()})" if description.strip() else ""
        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "treatment_spend_updated",
            f"Added ₹{amount_inr:,}{note}; total spend ₹{new_total:,} of ₹{cov.cap_inr:,}.",
            confirmed=True,
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "TMS 2.0",
            **cov.model_dump(mode="json"),
        }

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
            "police_status": derive_police_status(case),
            "case_summary": {
                "pm_rahat_treatment_id": case.treatment.pm_rahat_tx_id,
                "crash_location": case.patient.crash_location or case.patient.highway_or_road,
                "crash_time_ist": case.crash_time.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %I:%M %p IST"),
                "hospital": case.hospital.name if case.hospital else None,
                "admitted_at": case.treatment.admitted_at.isoformat() if case.treatment.admitted_at else None,
                "patient": case.patient.name if case.patient.identity_status == "identified" else "unidentified",
                "injury": case.patient.injury_summary,
                "life_threatening": bool(case.treatment.life_threatening),
            },
            "window_reason": (
                "48 h: declared life-threatening by " + (case.treatment.life_threatening_declared_by or "hospital")
                if case.treatment.life_threatening
                else "24 h: not declared life-threatening"
            ),
            "assigned_officer": case.police.assigned_officer or officer_for_station(case.police.station_name),
            "edar_alerts": self._edar_alerts(case),
            "simulated_system": "eDAR",
        }

    @staticmethod
    def _edar_alerts(case: AccidentCase) -> list[str]:
        """The alerts eDAR sends by itself (PM-RAHAT guidelines); nobody here escalates by hand."""
        police = case.police
        if police.edar_sent_at is None or derive_police_status(case) != "pending":
            return []
        clk = compute_police_clock(police.edar_sent_at, police.confirmation_window_hours, None)
        alerts = ["District Collector alerted when the request arrived"]
        if clk.elapsed_hours >= 24:
            alerts.append("Senior police officer (State Nodal Police Officer) alerted after 24 h")
        if clk.remaining_hours <= 3:
            alerts.append("District Collector alerted again: 3 h or less left")
        return alerts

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
        assisted_in_gh = True
        if case.treatment.admitted_at is not None:
            assisted_in_gh = compute_golden_hour_status(case.crash_time, case.treatment.admitted_at).within_golden_hour
        res = compute_good_samaritan_eligibility(
            has_hospital_cert=bool(case.good_samaritan.hospital_certificate_id),
            has_police_cert=bool(case.good_samaritan.police_certificate_id),
            assisted_in_golden_hour=assisted_in_gh,
        )
        return res.model_dump(mode="json")

    async def get_family_case_status(self, case_id: str) -> dict[str, Any]:
        """Full current status snapshot across roadside rescue, hospital treatment, police eDAR, claim, and Rah-Veer."""
        case = await self._get_or_create_case(case_id)
        now = utc_now()
        gh = compute_golden_hour_status(case.crash_time, case.treatment.admitted_at, now)
        cov = compute_treatment_coverage(
            case.treatment.spend_inr,
            case.treatment.admitted_at,
            now,
            case.patient.has_pmjay,
            case.patient.has_private_insurance,
        )
        police_status = derive_police_status(case, now)
        police_clk = compute_police_clock(
            case.police.edar_sent_at,
            case.police.confirmation_window_hours,
            case.police.confirmed_at,
            now,
        )
        sha_clk = compute_sha_clock(case.claim.submitted_at, case.claim.settled_at, now)
        claim_elig = compute_claim_eligibility(case)
        gs_elig = await self.check_good_samaritan_reward(case_id)
        routes = compute_compensation_options(is_hit_and_run=case.patient.is_hit_and_run)
        fam_lang = case.treatment.family_notice_language or case.patient.family_language
        return {
            "case_id": case.case_id,
            "stage": case.stage.value,
            "district": case.district,
            "crash_time_ist": case.crash_time.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime(
                "%d %b %Y, %I:%M %p IST"
            ),
            "emergency_112_connected": case.emergency_112_connected,
            "patient": {
                "name": case.patient.name if case.patient.identity_status == "identified" else "Unidentified patient",
                "identity_status": case.patient.identity_status,
                "age": case.patient.age,
                "age_is_estimate": case.patient.age_is_estimate,
                "gender": case.patient.gender,
                "injury_summary": case.patient.injury_summary,
                "crash_location": case.patient.crash_location or case.patient.highway_or_road,
                "is_hit_and_run": case.patient.is_hit_and_run,
                "family_language": LANGUAGE_NAMES.get(fam_lang) if fam_lang else None,
            },
            "hospital": {
                "name": case.hospital.name if case.hospital else None,
                "trauma_level": case.hospital.trauma_level if case.hospital else None,
                "pm_rahat_designated": case.hospital.is_pm_rahat_designated if case.hospital else None,
                "admitted": case.treatment.admitted_at is not None,
                "admitted_within_golden_hour": gh.within_golden_hour if case.treatment.admitted_at else None,
                "golden_hour_elapsed_minutes": gh.elapsed_minutes,
            },
            "treatment": {
                "pm_rahat_tx_id": case.treatment.pm_rahat_tx_id,
                "no_deposit_notified_family": case.treatment.no_deposit_notified_family,
                "life_threatening": case.treatment.life_threatening,
                "life_threatening_declared_by": case.treatment.life_threatening_declared_by,
                "doctor_handed_off": case.treatment.handed_off_to_doctor,
                "doctor_name": case.treatment.doctor_name,
                "spend_inr": cov.spend_inr,
                "cap_inr": cov.cap_inr,
                "remaining_inr": cov.remaining_inr,
                "day_of_treatment": cov.day_of_treatment,
                "days_remaining": cov.days_remaining,
                "discharge_ready": case.treatment.discharge_ready,
                "discharged_at": case.treatment.discharged_at.isoformat() if case.treatment.discharged_at else None,
            },
            "police": {
                "status": police_status,
                "edar_id": case.police.edar_id,
                "station_name": case.police.station_name,
                "officer_name": case.police.officer_name or case.police.assigned_officer,
                "remaining_hours": police_clk.remaining_hours
                if police_status in ("pending", "transferred", "info_requested")
                else None,
                "transferred_to": case.police.transferred_to,
                "decision_reason": case.police.decision_reason,
            },
            "claim": {
                "claim_id": case.claim.claim_id,
                "status": case.claim.status,
                "claimed_inr": case.claim.claimed_inr,
                "approved_inr": case.claim.approved_inr,
                "eligible_to_submit": claim_elig.eligible,
                "sha_remaining_days": round(sha_clk.remaining_hours / 24, 1)
                if case.claim.status == "submitted"
                else None,
            },
            "good_samaritan_rahveer": {
                "helper_name": case.good_samaritan.bystander_name,
                "status": case.good_samaritan.status,
                "reward_amount_inr": case.good_samaritan.reward_amount_inr,
                "hospital_certificate_id": case.good_samaritan.hospital_certificate_id,
                "police_certificate_id": case.good_samaritan.police_certificate_id,
                "eligibility": gs_elig,
            },
            "compensation_routes": [r.model_dump(mode="json") for r in routes],
            "citations": [
                "PM-RAHAT Cashless Treatment Scheme Guidelines §3-§4",
                "MoRTH Rah-Veer Scheme Guidelines 2025 §7",
            ],
        }

    # ------------------------------------------------------------------
    # State-Mutating Tools WITH Read-Back Confirmation Gate
    # ------------------------------------------------------------------

    async def request_or_execute_open_pm_rahat_and_edar(
        self,
        case_id: str,
        patient_name: str | None = None,
        age: int | None = None,
        injury_summary: str = "",
        station_name: str = "Station 14",
        family_language: str | None = None,
        initial_spend_inr: int = 18_400,
        confirm_immediately: bool = False,
        life_threatening: bool = False,
        life_threatening_declared_by: str | None = None,
        age_is_estimate: bool = False,
        gender: str | None = None,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        if case.treatment.pm_rahat_tx_id:
            return {
                "status": "already_registered",
                "tx_id": case.treatment.pm_rahat_tx_id,
                "edar_id": case.police.edar_id,
                "message": (
                    f"Case {case.case_id} is already registered on TMS 2.0 as {case.treatment.pm_rahat_tx_id} "
                    f"(eDAR {case.police.edar_id or 'pending'}). Use add_treatment_spend or finalize_discharge_and_bill to update."
                ),
            }
        lang = _known_language(family_language) or case.patient.family_language
        if lang is None:
            unknown = f" '{family_language}' is not a language the family notice can be sent in." if family_language else ""
            return {
                "status": "needs_information",
                "missing": ["family_language"],
                "message": (
                    f"The family's language is not known.{unknown} Ask the staff which language the family speaks "
                    "(Hindi, Tamil, Hinglish, Bhojpuri or English). If no one knows, use the language the staff "
                    "are speaking now; the read-back names it so they can correct it."
                ),
            }
        if life_threatening and not life_threatening_declared_by:
            return {
                "status": "needs_information",
                "message": (
                    "Life-threatening must be declared by the hospital administrator or treating doctor. "
                    "Ask who declared it, or open the case as not life-threatening (24 h police window)."
                ),
            }
        name = (patient_name or "").strip()
        unknown_words = ("unknown", "unidentified", "pata nahi", "nahi pata", "anjaan", "not known")
        identified = bool(name) and not any(w in name.lower() for w in unknown_words)
        params = {
            "patient_name": name if identified else None,
            "age": age,
            "age_is_estimate": age_is_estimate,
            "gender": gender,
            "injury_summary": injury_summary,
            "station_name": station_name,
            "family_language": lang.value,
            "initial_spend_inr": initial_spend_inr,
            "life_threatening": life_threatening,
            "life_threatening_declared_by": life_threatening_declared_by,
        }
        if not confirm_immediately:
            who = name if identified else "an unidentified patient"
            age_txt = f" (age {'about ' if age_is_estimate else ''}{age})" if age else ""
            window = 48 if life_threatening else 24
            severity = (
                f"life-threatening as declared by {life_threatening_declared_by}"
                if life_threatening
                else "not declared life-threatening"
            )
            readback = (
                f"Read-back: Register {who}{age_txt} on TMS 2.0, {severity}. TMS sends the police request to "
                f"{station_name} on eDAR ({window} h for the police). Tell the family in {LANGUAGE_NAMES[lang]}: no deposit, "
                "treatment is free up to ₹1.5 lakh for 7 days. Say 'haan' to register."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="open_pm_rahat_and_edar",
                actor_role=RoleAgent.DESK_COPILOT,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.DESK_COPILOT, "open_pm_rahat_and_edar", pending)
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
        if params.get("patient_name"):
            case.patient.name = params["patient_name"]
            case.patient.identity_status = "identified"
        if params.get("age") is not None:
            case.patient.age = int(params["age"])
            case.patient.age_is_estimate = bool(params.get("age_is_estimate"))
        if params.get("gender"):
            case.patient.gender = params["gender"]
        case.treatment.life_threatening = bool(params.get("life_threatening"))
        case.treatment.life_threatening_declared_by = params.get("life_threatening_declared_by")
        if params.get("injury_summary"):
            case.patient.injury_summary = params["injury_summary"]
        lang = _parse_language(params["family_language"])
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
                f"Registered on TMS 2.0 as {tms_res.tx_id}; TMS sent the police request to {edar_res.station_name} "
                f"on eDAR ({edar_res.edar_id}, {edar_res.window_hours} h); family told in {LANGUAGE_NAMES[lang]}: no deposit."
            ),
            confirmed=True,
            citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "TMS 2.0 – eDAR SOP §5.1-§5.4"],
        )
        handoff, _ = build_a2a_handoff(
            case,
            RoleAgent.DESK_COPILOT,
            RoleAgent.POLICE_CALLER,
            "Registered on TMS 2.0; TMS sent the request to the station on eDAR",
            {"tx_id": tms_res.tx_id, "edar_id": edar_res.edar_id},
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "TMS 2.0 → eDAR · family message",
            "tx_id": tms_res.tx_id,
            "edar_id": edar_res.edar_id,
            "window_hours": edar_res.window_hours,
            "family_notice": notice.text,
            "family_language": LANGUAGE_NAMES[lang],
            "stage": case.stage.value,
            "handoff": handoff.model_dump(mode="json"),
        }

    async def _execute_police_confirmation(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        if params.get("patient_name"):
            case.patient.name = params["patient_name"]
            case.patient.identity_status = "identified"
        if params.get("family_phone"):
            case.patient.family_phone = params["family_phone"]
        if params.get("is_hit_and_run") is not None:
            case.patient.is_hit_and_run = bool(params["is_hit_and_run"])
        if params.get("issue_good_samaritan_cert"):
            case.good_samaritan.police_certificate_id = (
                case.good_samaritan.police_certificate_id or f"CERT-POL-{case.case_id[-4:]}"
            )
            if case.good_samaritan.status == "not_started":
                case.good_samaritan.status = "pending_certs"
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
        handoff, _ = build_a2a_handoff(
            case,
            RoleAgent.POLICE_CALLER,
            RoleAgent.DESK_COPILOT,
            "Police accepted eDAR; full PM-RAHAT cover unlocked and claim unblocked",
            {
                "edar_id": res.edar_id,
                "tx_id": case.treatment.pm_rahat_tx_id,
                "is_hit_and_run": case.patient.is_hit_and_run,
                "police_certificate_id": case.good_samaritan.police_certificate_id,
            },
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "eDAR",
            **res.model_dump(mode="json"),
            "stage": case.stage.value,
            "handoff": handoff.model_dump(mode="json"),
        }

    async def request_or_execute_police_decision(
        self,
        case_id: str,
        decision: str,
        reason: str = "",
        to_district: str = "",
        confirm_immediately: bool = False,
        patient_name: str = "",
        family_phone: str = "",
        is_hit_and_run: bool | None = None,
        issue_good_samaritan_cert: bool = False,
    ) -> dict[str, Any]:
        """The signed-in officer's own decision in eDAR: accept, reject (with a reason) or send to another district.

        The agent never decides: it reads the decision back and records it after the officer's 'haan'.
        """
        case = await self._get_or_create_case(case_id)
        officer = case.police.assigned_officer or officer_for_station(case.police.station_name)
        decision = decision.strip().lower()
        aliases = {"accepted": "accept", "confirm": "accept", "confirmed": "accept", "rejected": "reject",
                   "transferred": "transfer", "send": "transfer"}
        decision = aliases.get(decision, decision)
        if decision not in ("accept", "reject", "transfer"):
            return {"status": "error", "error": "decision must be accept, reject or transfer"}
        if decision == "reject" and not reason.strip():
            return {"status": "needs_information", "message": "A rejection needs the officer's reason."}
        if issue_good_samaritan_cert and not case.good_samaritan.bystander_name:
            return {
                "status": "needs_information",
                "message": "No helper is recorded on this case yet; the hospital records the helper (with their "
                "consent) before the police certify them.",
            }
        if decision == "transfer":
            if not to_district.strip():
                return {"status": "needs_information", "message": "Which district should it go to?"}
            if case.police.edar_sent_at is not None:
                clk = compute_police_clock(case.police.edar_sent_at, case.police.confirmation_window_hours, None)
                if clk.elapsed_hours > TRANSFER_LIMIT_HOURS:
                    return {
                        "status": "not_allowed",
                        "message": f"A case can be sent to another district only within {TRANSFER_LIMIT_HOURS} h "
                        "of the request; the officer can accept or reject it.",
                    }
        params = {
            "officer_name": officer,
            "decision": decision,
            "reason": reason.strip(),
            "to_district": to_district.strip(),
            "patient_name": patient_name.strip(),
            "family_phone": family_phone.strip(),
            "is_hit_and_run": is_hit_and_run,
            "issue_good_samaritan_cert": issue_good_samaritan_cert,
        }
        if not confirm_immediately:
            what = {
                "accept": "accepts this as a road accident case",
                "reject": f"rejects it: {reason.strip()}",
                "transfer": f"sends it to {to_district.strip()} district police",
            }[decision]
            extras: list[str] = []
            if patient_name.strip():
                extras.append(f"identify patient as {patient_name.strip()}")
            if is_hit_and_run is True:
                extras.append("mark as hit-and-run")
            elif is_hit_and_run is False:
                extras.append("mark offending vehicle traced (MACT)")
            if issue_good_samaritan_cert:
                extras.append("issue police Good Samaritan acknowledgment")
            extra_txt = ("; " + ", ".join(extras)) if extras else ""
            readback = (
                f"Read-back: {officer} ({case.police.station_name}) {what}{extra_txt}, for eDAR "
                f"{case.police.edar_id or case.case_id}. Say 'haan' to record it in eDAR."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="record_police_decision",
                actor_role=RoleAgent.POLICE_CALLER,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.POLICE_CALLER, "record_police_decision", pending)
            self._add_audit(case, RoleAgent.POLICE_CALLER, "readback_requested_police_decision", readback)
            await self.repo.save_case(case)
            return {"status": "awaiting_confirmation", "action_id": pending.action_id, "readback_text": readback}
        return await self._execute_police_decision(case, params)

    async def _execute_police_decision(self, case: AccidentCase, params: dict[str, Any]) -> dict[str, Any]:
        decision = {"confirmed": "accept", "rejected": "reject"}.get(params["decision"], params["decision"])
        if decision == "accept":
            return await self._execute_police_confirmation(
                case,
                {
                    "officer_name": params["officer_name"],
                    "spoken_transcript": params.get("reason") or "accepted",
                    "patient_name": params.get("patient_name"),
                    "family_phone": params.get("family_phone"),
                    "is_hit_and_run": params.get("is_hit_and_run"),
                    "issue_good_samaritan_cert": params.get("issue_good_samaritan_cert"),
                },
            )
        now = utc_now()
        case.police.officer_name = params["officer_name"]
        case.police.decision_reason = params.get("reason") or None
        case.police.decided_at = now
        if decision == "reject":
            case.police.decision = "rejected"
            detail = (
                f"{params['officer_name']} rejected the case in eDAR ({params.get('reason') or 'no reason given'}). "
                "PM-RAHAT cover stops; the hospital is paid for stabilisation given before the decision."
            )
        elif decision == "transfer":
            case.police.decision = "transferred"
            case.police.transferred_to = params.get("to_district") or None
            if case.police.transferred_to:
                # The request now waits at the receiving district's police, on the same window: its officer
                # accepts or rejects it there.
                case.district = case.police.transferred_to
                case.police.station_name = f"{case.police.transferred_to} district police"
                case.police.assigned_officer = officer_for_station(case.police.station_name)
            detail = (
                f"{params['officer_name']} sent the case to {case.police.transferred_to} district police in eDAR; "
                "it waits there for their decision."
            )
        else:  # an older stored request for more information
            case.police.decision = "pending"
            detail = f"{params['officer_name']} asked for more information: {params.get('reason') or '-'}"
        self._add_audit(
            case, RoleAgent.POLICE_CALLER, f"police_{case.police.decision}", detail, confirmed=True,
            citations=["PM-RAHAT Guidelines §6.5-§7.7 (MoRTH S.O. 2489(E))"],
        )
        await self.repo.save_case(case)
        return {"status": "executed", "simulated_system": "eDAR", "decision": case.police.decision, "detail": detail}

    async def request_or_execute_discharge_and_bill(
        self,
        case_id: str,
        final_bill_inr: int | None = None,
        attach_bills: bool = False,
        attach_discharge_summary: bool = False,
        issue_hospital_gs_cert: bool = False,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        """Discharge with the final bill and the documents staff say are attached; nothing is attached or made up
        for them. The hospital's Rah-Veer certificate is issued only when staff ask for it and a helper is recorded."""
        case = await self._get_or_create_case(case_id)
        if not case.treatment.pm_rahat_tx_id:
            return {
                "status": "needs_information",
                "message": "Register the patient on TMS 2.0 before finalizing discharge and bill.",
            }
        bill = final_bill_inr if final_bill_inr is not None else case.treatment.spend_inr
        if bill <= 0:
            return {
                "status": "needs_information",
                "message": "Provide a positive final treatment bill amount before discharge.",
            }
        helper = case.good_samaritan.bystander_name
        if issue_hospital_gs_cert and not helper:
            return {
                "status": "needs_information",
                "message": "No helper is recorded on this case. Record the helper (with their consent) before the "
                "hospital issues its Rah-Veer certificate.",
            }
        params = {
            "final_bill_inr": bill,
            "attach_bills": attach_bills,
            "attach_discharge_summary": attach_discharge_summary,
            "issue_hospital_gs_cert": issue_hospital_gs_cert,
        }
        if not confirm_immediately:
            docs = [d for d, on in (("the itemized bills", attach_bills),
                                    ("the discharge summary", attach_discharge_summary)) if on]
            docs_txt = (
                f"attaching {' and '.join(docs)}" if docs
                else "with no documents attached yet (billing needs the itemized bills and discharge summary to claim)"
            )
            cert_txt = f", and issue the hospital's Rah-Veer certificate for {helper}" if issue_hospital_gs_cert else ""
            readback = (
                f"Read-back: Discharge {case.treatment.pm_rahat_tx_id} with a final bill of ₹{bill:,}, {docs_txt}"
                f"{cert_txt}; then billing can submit the claim. Say 'haan' to confirm."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="finalize_discharge_and_bill",
                actor_role=RoleAgent.DESK_COPILOT,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.DESK_COPILOT, "finalize_discharge_and_bill", pending)
            self._add_audit(
                case,
                RoleAgent.DESK_COPILOT,
                "readback_requested_discharge_and_bill",
                readback,
                confirmed=False,
            )
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_discharge_and_bill(case, params)

    async def _execute_discharge_and_bill(self, case: AccidentCase, params: dict[str, Any]) -> dict[str, Any]:
        total = int(params["final_bill_inr"])
        # The final bill as staff stated it; charges above what was already recorded are recorded now.
        if total > case.treatment.spend_inr:
            self.tms.add_spend(case, total - case.treatment.spend_inr, "final bill at discharge")
        case.claim.claimed_inr = total
        case.treatment.discharge_ready = True
        case.treatment.discharged_at = utc_now()
        if params.get("attach_bills"):
            case.claim.itemized_bills_attached = True
            case.claim.itemized_bill_id = case.claim.itemized_bill_id or f"BILL-{uuid.uuid4().hex[:6].upper()}"
        if params.get("attach_discharge_summary"):
            case.claim.discharge_summary_attached = True
            case.claim.discharge_summary_id = (
                case.claim.discharge_summary_id or f"DSUM-{uuid.uuid4().hex[:6].upper()}"
            )
        if params.get("issue_hospital_gs_cert"):
            case.good_samaritan.hospital_certificate_id = (
                case.good_samaritan.hospital_certificate_id or f"CERT-HOSP-{case.case_id[-4:]}"
            )
        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "finalize_discharge_and_bill",
            f"Discharge & final bill recorded on TMS 2.0 ({case.treatment.pm_rahat_tx_id}) for ₹{total:,}; ready for billing claim submission.",
            confirmed=True,
            citations=["NHA SHA Claim Settlement SOP §6.1-§6.3"],
        )
        handoff, _ = build_a2a_handoff(
            case,
            RoleAgent.DESK_COPILOT,
            RoleAgent.CLAIM_BILLING,
            "Patient discharged and final bill ready for SHA claim submission",
            {
                "tx_id": case.treatment.pm_rahat_tx_id,
                "claimed_inr": total,
                "bills_attached": case.claim.itemized_bills_attached,
                "discharge_summary_attached": case.claim.discharge_summary_attached,
            },
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "TMS 2.0",
            "claimed_inr": total,
            "discharge_ready": True,
            "bills_attached": case.claim.itemized_bills_attached,
            "discharge_summary_attached": case.claim.discharge_summary_attached,
            "discharge_summary_id": case.claim.discharge_summary_id,
            "itemized_bill_id": case.claim.itemized_bill_id,
            "hospital_certificate_id": case.good_samaritan.hospital_certificate_id,
            "handoff": handoff.model_dump(mode="json"),
        }

    async def generate_dummy_discharge(
        self,
        case_id: str,
        actor_role: RoleAgent = RoleAgent.SYSTEM,
    ) -> dict[str, Any]:
        """Demo control only (a person's click on the demo button; no agent has it): sample discharge papers so the
        claim can be shown. The bill totals the spend already recorded; with none recorded, a sample amount is
        recorded as a charge."""
        case = await self._get_or_create_case(case_id)
        recorded = case.treatment.spend_inr
        total, items, summary = _build_random_discharge_package(case, target_total_inr=recorded or None)
        if total > recorded:
            self.tms.add_spend(case, total - recorded, "demo: sample final bill")
        case.treatment.discharge_ready = True
        case.treatment.discharged_at = utc_now()
        case.treatment.final_bill_items = items
        case.treatment.discharge_summary_text = summary
        case.claim.claimed_inr = total
        case.claim.itemized_bills_attached = True
        case.claim.discharge_summary_attached = True
        case.claim.itemized_bill_id = f"BILL-{uuid.uuid4().hex[:6].upper()}"
        case.claim.discharge_summary_id = f"DSUM-{uuid.uuid4().hex[:6].upper()}"
        self._add_audit(
            case,
            actor_role,
            "dummy_discharge_generated",
            f"Demo: sample discharge summary ({case.claim.discharge_summary_id}) and itemized bill "
            f"({case.claim.itemized_bill_id}) for ₹{total:,}.",
            confirmed=True,
            citations=["NHA SHA Claim Settlement SOP §6.1-§6.3"],
        )
        await self.repo.save_case(case)
        return {
            "status": "generated",
            "simulated_system": "TMS 2.0 (dummy discharge generator)",
            "final_bill_inr": total,
            "discharge_summary_id": case.claim.discharge_summary_id,
            "itemized_bill_id": case.claim.itemized_bill_id,
            "discharge_summary_text": summary,
            "final_bill_items": [i.model_dump(mode="json") for i in items],
        }

    async def request_or_execute_submit_claim(
        self,
        case_id: str,
        settle_immediately: bool = False,
        attach_bills: bool = False,
        attach_discharge_summary: bool = False,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        """Billing's claim on TMS 2.0, with the documents billing says are attached (or already on the case)."""
        case = await self._get_or_create_case(case_id)
        params = {
            "settle_immediately": settle_immediately,
            "attach_bills": attach_bills,
            "attach_discharge_summary": attach_discharge_summary,
        }
        if not confirm_immediately:
            # The documents are billing's to attach: the claim goes only with what billing says is attached.
            missing = [
                name
                for name, attached in (
                    ("itemized hospital bills", attach_bills or case.claim.itemized_bills_attached),
                    ("discharge summary", attach_discharge_summary or case.claim.discharge_summary_attached),
                )
                if not attached
            ]
            if missing:
                return {
                    "status": "needs_information",
                    "missing": missing,
                    "message": "Not submitted. Billing has to attach: " + ", ".join(missing) + ".",
                }
            amt, notes = claimable_amount(case)
            why = f" ({' '.join(notes)})" if notes else ""
            readback = (
                f"Read-back: Submit the PM-RAHAT claim for {case.treatment.pm_rahat_tx_id or case.case_id} "
                f"of ₹{amt:,}{why} on TMS 2.0, with the itemized bills and discharge summary attached, for the State "
                "Health Agency to review. Say 'haan' to submit."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="submit_sha_claim",
                actor_role=RoleAgent.CLAIM_BILLING,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.CLAIM_BILLING, "submit_sha_claim", pending)
            self._add_audit(
                case,
                RoleAgent.CLAIM_BILLING,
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
        before = (case.claim.itemized_bills_attached, case.claim.discharge_summary_attached)
        if params.get("attach_bills"):
            case.claim.itemized_bills_attached = True
        if params.get("attach_discharge_summary"):
            case.claim.discharge_summary_attached = True
        try:
            res = self.sha.submit_claim(case, settle_immediately=bool(params.get("settle_immediately", False)))
        except ValueError as exc:
            case.claim.itemized_bills_attached, case.claim.discharge_summary_attached = before
            await self.repo.save_case(case)
            return {
                "status": "needs_information",
                "message": str(exc),
            }
        self._add_audit(
            case,
            RoleAgent.CLAIM_BILLING,
            "submit_sha_claim",
            f"Submitted claim {res.claim_id} on TMS 2.0 ({res.sha_reference_id}) for ₹{res.reimbursable_inr:,}; "
            f"the State Health Agency reviews it (status: {res.status}).",
            confirmed=True,
            citations=res.eligibility.citations,
        )
        handoff, _ = build_a2a_handoff(
            case,
            RoleAgent.CLAIM_BILLING,
            RoleAgent.FAMILY_SUPPORT,
            "PM-RAHAT claim submitted; guide family on compensation & Rah-Veer award",
            {"claim_id": res.claim_id, "reimbursable_inr": res.reimbursable_inr},
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "TMS 2.0 → State Health Agency",
            **res.model_dump(mode="json"),
            "stage": case.stage.value,
            "handoff": handoff.model_dump(mode="json"),
        }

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
        helper_consents: bool = False,
    ) -> dict[str, Any]:
        case = await self._get_or_create_case(case_id)
        bystander_name = (bystander_name or "").strip() or (case.good_samaritan.bystander_name or "")
        if not bystander_name:
            return {
                "status": "needs_information",
                "message": "The helper's name is not known. Ask the helper (or staff) for their name.",
            }
        params = {"bystander_name": bystander_name, "bystander_phone": bystander_phone}
        if not confirm_immediately and not helper_consents:
            # Rah-Veer guidelines: a helper who does not agree to share their details is not given the award.
            return {
                "status": "needs_information",
                "message": "Not recorded. Ask whether the helper agrees to share their name, phone and address "
                "with the police; the award is given only with their consent.",
            }
        if not confirm_immediately:
            readback = (
                f"Read-back: Record {bystander_name} as the helper (Rah-Veer) on case {case.case_id}, as they "
                "agreed, and send their details to the police. The District Magistrate's committee decides the "
                "₹25,000 award and pays it to their bank account. Say 'haan' to record."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="file_good_samaritan_reward",
                actor_role=RoleAgent.DESK_COPILOT,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.DESK_COPILOT, "file_good_samaritan_reward", pending)
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_good_samaritan_reward(case, params)

    async def request_or_execute_update_patient_details(
        self,
        case_id: str,
        patient_name: str | None = None,
        age: int | None = None,
        age_is_estimate: bool | None = None,
        gender: str | None = None,
        family_phone: str | None = None,
        family_language: str | None = None,
        has_pmjay: bool | None = None,
        has_private_insurance: bool | None = None,
        confirm_immediately: bool = False,
    ) -> dict[str, Any]:
        """Update the patient's name and personal details on the case (read-back + 'haan' gate)."""
        case = await self._get_or_create_case(case_id)

        raw_name = (patient_name or "").strip()
        unknown_words = ("unknown", "unidentified", "pata nahi", "nahi pata", "anjaan", "not known")
        clean_name = raw_name if raw_name and not any(w in raw_name.lower() for w in unknown_words) else None
        clean_gender = (gender or "").strip() or None
        clean_phone = (family_phone or "").strip() or None

        lang: LanguageCode | None = None
        if family_language is not None and family_language.strip():
            lang = _known_language(family_language)
            if lang is None:
                return {
                    "status": "needs_information",
                    "message": (
                        f"'{family_language}' is not a supported family language. "
                        "Use Hindi, Tamil, Hinglish, Bhojpuri, or English."
                    ),
                }

        if age is not None and age <= 0:
            return {"status": "needs_information", "message": "Age must be a positive number."}

        if (
            clean_name is None
            and age is None
            and age_is_estimate is None
            and clean_gender is None
            and clean_phone is None
            and lang is None
            and has_pmjay is None
            and has_private_insurance is None
        ):
            return {
                "status": "needs_information",
                "message": "Ask the family which details to update (name, age, gender, phone, language, or insurance).",
            }

        params = {
            "patient_name": clean_name,
            "age": age,
            "age_is_estimate": age_is_estimate,
            "gender": clean_gender,
            "family_phone": clean_phone,
            "family_language": lang.value if lang else None,
            "has_pmjay": has_pmjay,
            "has_private_insurance": has_private_insurance,
        }
        if not confirm_immediately:
            parts: list[str] = []
            if clean_name:
                parts.append(f"name {clean_name} (identified)")
            if age is not None:
                est = "about " if age_is_estimate else ""
                parts.append(f"age {est}{age}")
            if clean_gender:
                parts.append(f"gender {clean_gender}")
            if clean_phone:
                parts.append(f"family phone {clean_phone}")
            if lang is not None:
                parts.append(f"family language {LANGUAGE_NAMES[lang]}")
            if has_pmjay is not None:
                parts.append("PM-JAY cover: yes" if has_pmjay else "PM-JAY cover: no")
            if has_private_insurance is not None:
                parts.append("private insurance: yes" if has_private_insurance else "private insurance: no")
            readback = (
                f"Read-back: Update patient record on {case.case_id} with {', '.join(parts)}. "
                "Say 'haan' to save."
            )
            pending = PendingAction(
                action_id=f"ACT-{uuid.uuid4().hex[:6].upper()}",
                case_id=case.case_id,
                tool_name="update_patient_details",
                actor_role=RoleAgent.FAMILY_SUPPORT,
                readback_text=readback,
                parameters=params,
            )
            self._replace_pending(case, RoleAgent.FAMILY_SUPPORT, "update_patient_details", pending)
            self._add_audit(
                case,
                RoleAgent.FAMILY_SUPPORT,
                "readback_requested_update_patient_details",
                readback,
                confirmed=False,
            )
            await self.repo.save_case(case)
            return {
                "status": "awaiting_confirmation",
                "action_id": pending.action_id,
                "readback_text": readback,
            }
        return await self._execute_update_patient_details(case, params)

    async def _execute_update_patient_details(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        updated_fields: list[str] = []
        if params.get("patient_name"):
            case.patient.name = params["patient_name"]
            case.patient.identity_status = "identified"
            updated_fields.append(f"name={case.patient.name}")
        if params.get("age") is not None:
            case.patient.age = int(params["age"])
            if params.get("age_is_estimate") is not None:
                case.patient.age_is_estimate = bool(params["age_is_estimate"])
            else:
                case.patient.age_is_estimate = False
            updated_fields.append(f"age={case.patient.age}")
        elif params.get("age_is_estimate") is not None:
            case.patient.age_is_estimate = bool(params["age_is_estimate"])
        if params.get("gender"):
            case.patient.gender = params["gender"]
            updated_fields.append(f"gender={case.patient.gender}")
        if params.get("family_phone"):
            case.patient.family_phone = params["family_phone"]
            updated_fields.append(f"family_phone={case.patient.family_phone}")
        if params.get("family_language"):
            lang = _parse_language(params["family_language"])
            case.patient.family_language = lang
            if case.treatment.no_deposit_notified_family:
                case.treatment.family_notice_language = lang
            updated_fields.append(f"family_language={LANGUAGE_NAMES[lang]}")
        if params.get("has_pmjay") is not None:
            case.patient.has_pmjay = bool(params["has_pmjay"])
            updated_fields.append(f"has_pmjay={case.patient.has_pmjay}")
        if params.get("has_private_insurance") is not None:
            case.patient.has_private_insurance = bool(params["has_private_insurance"])
            updated_fields.append(f"has_private_insurance={case.patient.has_private_insurance}")

        self._add_audit(
            case,
            RoleAgent.FAMILY_SUPPORT,
            "update_patient_details",
            f"Updated patient details ({', '.join(updated_fields)}).",
            confirmed=True,
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "simulated_system": "TMS 2.0",
            "patient": case.patient.model_dump(mode="json"),
            "updated_fields": updated_fields,
        }

    async def _execute_good_samaritan_reward(
        self,
        case: AccidentCase,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        case.good_samaritan.bystander_name = params["bystander_name"]
        case.good_samaritan.bystander_phone = params.get("bystander_phone") or case.good_samaritan.bystander_phone
        case.good_samaritan.hospital_certificate_id = case.good_samaritan.hospital_certificate_id or f"CERT-HOSP-{case.case_id[-4:]}"
        case.good_samaritan.status = "nominated"
        case.good_samaritan.filed_at = utc_now()
        self._add_audit(
            case,
            RoleAgent.DESK_COPILOT,
            "file_good_samaritan_reward",
            f"Recorded {case.good_samaritan.bystander_name} as the helper and sent the details to the police for "
            "the District Magistrate's appraisal committee (₹25,000 Rah-Veer award).",
            confirmed=True,
            citations=["MoRTH Rah-Veer Scheme Guidelines 2025 §7"],
        )
        await self.repo.save_case(case)
        return {
            "status": "executed",
            "reward_amount_inr": case.good_samaritan.reward_amount_inr,
            "hospital_certificate_id": case.good_samaritan.hospital_certificate_id,
            "police_certificate_id": case.good_samaritan.police_certificate_id,
            "decided_by": "District Magistrate's appraisal committee",
            "simulated_system": "police · district committee",
        }

    async def confirm_pending_action(
        self,
        case_id: str,
        action_id: str | None = None,
        actor_role: RoleAgent | None = None,
    ) -> dict[str, Any]:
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
        elif actor_role is not None:
            role_pending = [a for a in unconfirmed if a.actor_role == actor_role]
            if not role_pending:
                return {"status": "no_pending_action"}
            target = role_pending[-1]
        else:
            target = unconfirmed[-1]

        if target is None:
            return {"status": "action_not_found", "action_id": action_id}

        target.confirmed = True
        if target.tool_name == "joint_call_112":
            res = await self._execute_call_112(case, target.parameters)
        elif target.tool_name == "open_pm_rahat_and_edar":
            res = await self._execute_open_pm_rahat_and_edar(case, target.parameters)
        elif target.tool_name == "record_police_confirmation":
            res = await self._execute_police_confirmation(case, target.parameters)
        elif target.tool_name == "record_police_decision":
            res = await self._execute_police_decision(case, target.parameters)
        elif target.tool_name == "finalize_discharge_and_bill":
            res = await self._execute_discharge_and_bill(case, target.parameters)
        elif target.tool_name == "submit_sha_claim":
            res = await self._execute_submit_claim(case, target.parameters)
        elif target.tool_name == "file_good_samaritan_reward":
            res = await self._execute_good_samaritan_reward(case, target.parameters)
        elif target.tool_name == "update_patient_details":
            res = await self._execute_update_patient_details(case, target.parameters)
        else:
            res = {"status": "unsupported_tool", "tool_name": target.tool_name}

        if res.get("status") in ("error", "needs_information", "not_allowed", "unsupported_tool"):
            target.confirmed = False
            await self.repo.save_case(case)

        return {"confirmed_action_id": target.action_id, "tool_name": target.tool_name, **res}
