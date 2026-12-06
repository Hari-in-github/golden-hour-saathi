from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.auth.exceptions import GoogleAuthError
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from golden_hour_saathi.agents.a2a import A2AHandoffEnvelope
from golden_hour_saathi.agents.role_agents import build_adk_agents
from golden_hour_saathi.agents.tools import (
    CaseToolkit,
    _parse_language,
    is_affirmative_confirmation,
)
from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import AccidentCase, LanguageCode, PendingAction, RoleAgent
from golden_hour_saathi.storage.repository import CaseRepository, VoiceTurnMetric

logger = logging.getLogger(__name__)


class AgentTurnResult(BaseModel):
    case_id: str
    role: RoleAgent
    language: LanguageCode
    reply_text: str
    citations: list[str] = Field(default_factory=list)
    pending_action: PendingAction | None = None
    handoff: A2AHandoffEnvelope | None = None
    tool_events: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms: float
    mode_used: str


def _detect_language(text: str, fallback: LanguageCode = LanguageCode.HINGLISH) -> LanguageCode:
    if re.search(r"[\u0B80-\u0BFF]", text) or any(
        w in text.lower() for w in ("tamil", "vanakkam", "aama", "raththam", "hospital-ku")
    ):
        return LanguageCode.TAMIL
    if re.search(r"[\u0900-\u097F]", text):
        return LanguageCode.HINDI
    if any(w in text.lower() for w in ("hai", "nahi", "khoon", "behosh", "saans", "aadmi", "karo", "batao", "haan")):
        return LanguageCode.HINGLISH
    return fallback


_CORRECTION_OR_QUESTION = re.compile(
    r"\?|\b(but|par|lekin|magar|nahi|instead|change|update|correct|actually|wait|ruko)\b",
    re.IGNORECASE,
)


def _is_pure_confirmation(text: str) -> bool:
    return is_affirmative_confirmation(text) and not bool(_CORRECTION_OR_QUESTION.search(text))


class AgentOrchestrator:
    """Coordinates the 4 ADK role agents + A2A handoffs in live Gemini/ADK or offline mode."""

    def __init__(self, repo: CaseRepository) -> None:
        self.repo = repo
        self.toolkit = CaseToolkit(repo)
        self.settings = get_settings()
        self._session_service = InMemorySessionService()
        self._adk_agents = build_adk_agents(self.toolkit)

    async def handle_turn(
        self,
        role: RoleAgent,
        case_id: str,
        user_text: str,
        language: LanguageCode | str | None = None,
        prefer_live_adk: bool = True,
    ) -> AgentTurnResult:
        t0 = time.perf_counter()
        case = await self.toolkit._get_or_create_case(case_id)
        lang = _parse_language(language) if language else _detect_language(user_text, case.caller_language)
        case.caller_language = lang
        await self.repo.save_case(case)

        # 1. Check read-back confirmation gate first across all modes (scoped to this role)
        role_unconfirmed = [a for a in case.pending_actions if not a.confirmed and a.actor_role == role]
        if role_unconfirmed and _is_pure_confirmation(user_text):
            target = role_unconfirmed[-1]
            exec_res = await self.toolkit.confirm_pending_action(
                case.case_id, target.action_id, actor_role=role
            )
            handoff_raw = exec_res.get("handoff") if isinstance(exec_res, dict) else None
            handoff = A2AHandoffEnvelope.model_validate(handoff_raw) if isinstance(handoff_raw, dict) else None
            reply = self._format_confirmation_reply(target.tool_name, exec_res, lang)

            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            await self._record_metric(case.case_id, role, lang, latency_ms)
            return AgentTurnResult(
                case_id=case.case_id,
                role=role,
                language=lang,
                reply_text=reply,
                citations=["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "TMS 2.0 – eDAR SOP §5.1-§5.4"],
                handoff=handoff,
                tool_events=[exec_res],
                latency_ms=latency_ms,
                mode_used="confirmation_gate",
            )

        # 2. Try ADK Runner if live credentials are available
        ai_mode = self.settings.resolved_ai_mode()
        if prefer_live_adk and ai_mode in ("vertex", "gemini_api"):
            try:
                before_events = len(case.audit_log)
                adk_reply = await self._run_adk_turn(role, case.case_id, user_text)
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_after = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                new_events = refreshed.audit_log[before_events:]
                adk_citations = list(dict.fromkeys(c for ev in new_events for c in ev.citations))
                adk_handoff: A2AHandoffEnvelope | None = None
                for ev in reversed(new_events):
                    if ev.action.startswith("a2a_handoff_to_"):
                        to_val = ev.action.removeprefix("a2a_handoff_to_")
                        adk_handoff = A2AHandoffEnvelope(
                            handoff_id=str(ev.metadata.get("handoff_id") or f"A2A-{ev.event_id[-6:]}"),
                            case_id=case.case_id,
                            from_agent=ev.actor_role,
                            to_agent=RoleAgent(to_val),
                            reason=ev.detail,
                            payload=ev.metadata.get("payload") or {},
                        )
                        break
                await self._record_metric(case.case_id, role, lang, latency_ms)
                return AgentTurnResult(
                    case_id=case.case_id,
                    role=role,
                    language=lang,
                    reply_text=adk_reply,
                    citations=adk_citations,
                    pending_action=pending_after,
                    handoff=adk_handoff,
                    tool_events=[{"action": ev.action, "detail": ev.detail} for ev in new_events],
                    latency_ms=latency_ms,
                    mode_used=f"adk_{ai_mode}",
                )
            except (genai_errors.APIError, GoogleAuthError, RuntimeError, ValueError, OSError) as exc:
                logger.warning("ADK live turn failed (%s); falling back to local orchestrator", exc)

        # 3. Deterministic multilingual orchestrator executing real CaseToolkit tools
        result = await self._run_deterministic_turn(role, case, user_text, lang)
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        result.latency_ms = latency_ms
        await self._record_metric(case.case_id, role, lang, latency_ms)
        return result

    async def _run_adk_turn(self, role: RoleAgent, case_id: str, user_text: str) -> str:
        agent = self._adk_agents.get(role, self._adk_agents[RoleAgent.DESK_COPILOT])
        session_id = f"{case_id}-{role.value}"
        existing = await self._session_service.get_session(
            app_name="golden_hour_saathi",
            user_id="frontline",
            session_id=session_id,
        )
        if existing is None:
            await self._session_service.create_session(
                app_name="golden_hour_saathi",
                user_id="frontline",
                session_id=session_id,
            )

        runner = Runner(
            agent=agent,
            app_name="golden_hour_saathi",
            session_service=self._session_service,
        )
        prompt = f"[case_id={case_id}] {user_text}"
        chunks: list[str] = []
        async for event in runner.run_async(
            user_id="frontline",
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part.from_text(text=prompt)]),
        ):
            if event.content and event.content.parts:
                for p in event.content.parts:
                    if getattr(p, "text", None):
                        chunks.append(p.text)
        return "\n".join(chunks).strip() or "Action processed."

    async def _run_deterministic_turn(
        self,
        role: RoleAgent,
        case: AccidentCase,
        user_text: str,
        lang: LanguageCode,
    ) -> AgentTurnResult:
        lower = user_text.lower()
        tool_events: list[dict[str, Any]] = []
        citations: list[str] = []
        pending_action: PendingAction | None = None
        handoff: A2AHandoffEnvelope | None = None

        if role == RoleAgent.BYSTANDER:
            if any(w in lower for w in ("police", "dar", "case", "phas", "jail", "witness", "reward")):
                gs = self.toolkit.explain_good_samaritan_rights()
                tool_events.append(gs)
                citations.extend(gs["citations"])
                if lang == LanguageCode.TAMIL:
                    reply = (
                        "கவலைப்பட வேண்டாம். மோட்டார் வாகன சட்டம் பிரிவு 134A கீழ் உங்களுக்கு முழு சட்ட பாதுகாப்பு உள்ளது — "
                        "போலீஸ் உங்களை தடுக்கவோ, கட்டணம் கேட்கவோ முடியாது, ₹25,000 வெகுமதியும் உண்டு."
                    )
                elif lang == LanguageCode.HINDI:
                    reply = (
                        "घबराइए मत। मोटर वाहन अधिनियम धारा 134A के तहत आपको पूरी कानूनी सुरक्षा है — "
                        "पुलिस आपको रोक नहीं सकती, कोई पैसा नहीं लगेगा, और ₹25,000 का गुड समैरिटन इनाम भी मिलता है।"
                    )
                else:
                    reply = (
                        "Ghabraiye mat. Motor Vehicles Act Section 134A ke tahat aapko poori legal protection hai — "
                        "police aapko rok nahi sakti, hospital deposit nahi maang sakta, aur ₹25,000 Good Samaritan reward milta hai."
                    )
            else:
                fa = self.toolkit.get_first_aid_guidance(user_text)
                call_req = await self.toolkit.request_or_execute_call_112(
                    case.case_id,
                    location_query=case.patient.crash_location or "NH-44",
                    what_happened=user_text,
                    district=case.district,
                )
                tool_events.extend([fa, call_req])
                citations.extend(fa["citations"])
                is_bleeding = any(w in lower for w in ("khoon", "blood", "bleed", "raththam", "रक्त", "खून"))
                if lang == LanguageCode.TAMIL:
                    step = (
                        "சுத்தமான துணியால் காயத்தை அழுத்திப் பிடியுங்கள்."
                        if is_bleeding
                        else "மூச்சு விடுகிறாரா என்று பாருங்கள், கழுத்தை திருப்ப வேண்டாம்."
                    )
                elif is_bleeding:
                    step = "Saaf kapde se ghaav ko zor se dabaiye."
                else:
                    step = "Dekhiye kya woh saans le rahe hain; helmet mat utariye, paani mat dijiye."
                reply = f"{step} {call_req['readback_text']}"
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)

        elif role == RoleAgent.DESK_COPILOT:
            if any(w in lower for w in ("admit", "arrived", "arrival", "pahunch")):
                adm = await self.toolkit.mark_hospital_admitted(case.case_id)
                tool_events.append(adm)
                reply = (
                    f"Admission recorded ({adm['elapsed_minutes']} min post-crash; status: {adm['status']})."
                )
            elif any(w in lower for w in ("dummy discharge", "generate discharge", "random summary", "sample discharge")):
                gen = await self.toolkit.generate_dummy_discharge(case.case_id, actor_role=role)
                tool_events.append(gen)
                citations.append("NHA SHA Claim Settlement SOP §6.1-§6.3")
                reply = (
                    f"Generated dummy discharge summary ({gen['discharge_summary_id']}) and itemized final bill "
                    f"({gen['itemized_bill_id']}) for ₹{gen['final_bill_inr']:,}."
                )
            elif any(w in lower for w in ("discharge", "final bill", "finalize")):
                bill_match = re.search(r"(\d[\d,]{2,})", user_text)
                bill_amt = int(bill_match.group(1).replace(",", "")) if bill_match else None
                req = await self.toolkit.request_or_execute_discharge_and_bill(
                    case.case_id, final_bill_inr=bill_amt, confirm_immediately=False
                )
                tool_events.append(req)
                citations.append("NHA SHA Claim Settlement SOP §6.1-§6.3")
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                reply = req.get("readback_text") or req.get("message", "")
            elif any(w in lower for w in ("add spend", "add rs", "add ₹", "icu", "surgery")):
                amt_match = re.search(r"(\d[\d,]{2,})", user_text)
                amt = int(amt_match.group(1).replace(",", "")) if amt_match else 25_000
                cov = await self.toolkit.add_treatment_spend(case.case_id, amt, user_text)
                tool_events.append(cov)
                citations.append("PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)")
                reply = (
                    f"Updated spend: ₹{cov['spend_inr']:,} of ₹{cov['cap_inr']:,} "
                    f"(₹{cov['remaining_inr']:,} left, Day {cov['day_of_treatment']} of 7)."
                )
                if cov.get("handover_recommended"):
                    reply += f" Handover advised -> {cov['handover_target']}."
            elif any(w in lower for w in ("police clock", "edar")):
                clk_res = await self.toolkit.check_police_clock(case.case_id)
                tool_events.append(clk_res)
                citations.append("TMS 2.0 – eDAR SOP §5.1-§5.4")
                clk = clk_res["clock"]
                reply = (
                    f"Police eDAR ({clk_res.get('edar_id') or 'pending'}): status {clk_res['police_status']}, "
                    f"{clk['remaining_hours']} h left of {int(clk['limit_hours'])} h."
                )
            elif any(w in lower for w in ("doctor", "handoff", "hand off", "handover")):
                h_res = await self.toolkit.handoff_to_doctor(case.case_id, "Dr. Ananya Rao")
                tool_events.append(h_res)
                reply = (
                    f"Done: case {case.case_id} (TX {case.treatment.pm_rahat_tx_id or 'registered'}) "
                    f"handed off to {h_res['doctor_name']}."
                )
            elif any(w in lower for w in ("limit", "spend", "budget", "day", "1.5", "cap", "pm-jay")):
                lim = await self.toolkit.check_treatment_limits(case.case_id)
                tool_events.append(lim)
                citations.append("SC Trauma Care Order (May 2026) & NHA Circular §5.3")
                reply = (
                    f"PM-RAHAT status: ₹{lim['spend_inr']:,} used of ₹{lim['cap_inr']:,} "
                    f"(₹{lim['remaining_inr']:,} left, Day {lim['day_of_treatment']} of 7)."
                )
                if lim["handover_recommended"]:
                    reply += f" Handover advised -> {lim['handover_target']}."
            else:
                name_match = re.search(r"(?:name|patient)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", user_text)
                age_match = re.search(r"\b(\d{2})\b", user_text)
                patient_name = name_match.group(1) if name_match else None
                age = int(age_match.group(1)) if age_match else (case.patient.age or 35)
                # The family's language as staff said it; otherwise the one already on the case; otherwise the
                # staff's own language. The read-back names it, so staff can correct it.
                fam_lang = (
                    "ta" if "tamil" in lower
                    else "hi" if "hindi" in lower
                    else "en" if "english" in lower
                    else (case.patient.family_language or case.caller_language).value
                )
                req = await self.toolkit.request_or_execute_open_pm_rahat_and_edar(
                    case_id=case.case_id,
                    patient_name=patient_name,
                    age=age,
                    injury_summary=user_text,
                    station_name=case.police.station_name,
                    family_language=fam_lang,
                    confirm_immediately=False,
                )
                tool_events.append(req)
                citations.extend(["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)", "TMS 2.0 – eDAR SOP §5.1-§5.4"])
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                reply = req.get("readback_text") or req.get("message", "")

        elif role == RoleAgent.POLICE_CALLER:
            clk_res = await self.toolkit.check_police_clock(case.case_id)
            tool_events.append(clk_res)
            citations.append("TMS 2.0 – eDAR SOP §5.1-§5.4")
            decision = (
                "reject" if any(w in lower for w in ("reject", "nahi tha", "not a road"))
                else "accept" if any(w in lower for w in ("accept", "confirm", "verify"))
                else None
            )
            if decision is not None:
                req = await self.toolkit.request_or_execute_police_decision(
                    case_id=case.case_id, decision=decision, reason=user_text if decision == "reject" else "",
                )
                tool_events.append(req)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                reply = req.get("readback_text") or req.get("message", "")
            else:
                clk = clk_res["clock"]
                summary = clk_res["case_summary"]
                reply = (
                    f"eDAR {case.police.edar_id or case.case_id} (treatment {summary['pm_rahat_treatment_id'] or 'pending'}): "
                    f"crash at {summary['crash_location']}, {summary['crash_time_ist']}; {summary['hospital']}. "
                    f"{clk['remaining_hours']} h left of {int(clk['limit_hours'])} h. "
                    "You can accept it, reject it with a reason, or send it to another district."
                )

        elif role == RoleAgent.CLAIM_BILLING:
            if any(w in lower for w in ("dummy", "generate", "random", "sample discharge")):
                gen = await self.toolkit.generate_dummy_discharge(case.case_id, actor_role=role)
                tool_events.append(gen)
                citations.append("NHA SHA Claim Settlement SOP §6.1-§6.3")
                reply = (
                    f"Generated dummy discharge summary ({gen['discharge_summary_id']}) and itemized final bill "
                    f"({gen['itemized_bill_id']}) for ₹{gen['final_bill_inr']:,}. Ready to check and submit on TMS 2.0."
                )
            elif any(w in lower for w in ("limit", "cap", "cover", "spend")):
                lim = await self.toolkit.check_treatment_limits(case.case_id)
                tool_events.append(lim)
                citations.append("PM-RAHAT Cashless Treatment Scheme Guidelines §4.2 (₹1.5 lakh / 7-day cap)")
                reply = (
                    f"PM-RAHAT hospital cover: ₹{lim['spend_inr']:,} used of ₹{lim['cap_inr']:,} "
                    f"(₹{lim['remaining_inr']:,} left, Day {lim['day_of_treatment']} of 7)."
                )
            else:
                chk = await self.toolkit.check_claim_pack(case.case_id)
                tool_events.append(chk)
                elig = chk["eligibility"]
                citations.extend(elig["citations"])
                req = await self.toolkit.request_or_execute_submit_claim(
                    case_id=case.case_id,
                    confirm_immediately=False,
                )
                tool_events.append(req)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                reply = req.get("readback_text") or req.get("message", "")

        else:  # RoleAgent.FAMILY_SUPPORT
            if any(w in lower for w in ("good samaritan", "rah-veer", "rahveer", "reward", "25000", "25,000", "bystander", "helper")):
                gs_res = await self.toolkit.file_good_samaritan_reward(
                    case_id=case.case_id,
                    bystander_name=case.good_samaritan.bystander_name or "Arjun Verma",
                    confirm_immediately=False,
                    helper_consents=any(w in lower for w in ("agree", "consent", "raazi", "razi", "taiyar", "yes")),
                )
                tool_events.append(gs_res)
                citations.append("MoRTH Rah-Veer Scheme Guidelines 2025 §7")
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                reply = gs_res.get("readback_text") or gs_res["message"]
            elif re.search(
                r"\b(naam|patient\s+name|name|phone|mobile|gender|age|umar|saal|male|female|pmjay|pm-jay|insurance|identify|personal\s+details?|update\s+patient)\b",
                lower,
            ):
                name_match = re.search(
                    r"(?:patient\s+name|naam|name)\s+(?:is|hai|:)?\s*([A-Za-z]+(?:\s+[A-Za-z]+){0,2})",
                    user_text,
                    re.IGNORECASE,
                )
                extracted_name = None
                if name_match:
                    raw_nm = re.split(
                        r"\b(?:hai|is|age|umar|gender|male|female|phone|mobile|family|update|kar|ko)\b",
                        name_match.group(1),
                        maxsplit=1,
                        flags=re.IGNORECASE,
                    )[0].strip(" ,.-")
                    if raw_nm:
                        extracted_name = raw_nm
                age_match = re.search(
                    r"(?:age|umar)\s*(?:is|hai|:)?\s*(\d{1,3})\b|\b(\d{1,3})\s*(?:yrs?|years?|saal)\b",
                    user_text,
                    re.IGNORECASE,
                )
                extracted_age = int(age_match.group(1) or age_match.group(2)) if age_match else None
                gender_val = (
                    "female"
                    if re.search(r"\b(female|woman|mahila|aurat|girl)\b", lower)
                    else "male"
                    if re.search(r"\b(male|man|aadmi|boy)\b", lower)
                    else None
                )
                phone_match = re.search(r"(\+?\d[\d\s-]{8,14}\d)", user_text)
                extracted_phone = re.sub(r"\s+", "", phone_match.group(1)) if phone_match else None
                fam_lang = None
                for w in ("tamil", "hindi", "hinglish", "bhojpuri", "english"):
                    if re.search(rf"\b{w}\b", lower):
                        fam_lang = w
                        break
                has_pmjay = True if re.search(r"\b(pmjay|pm-jay|ayushman)\b", lower) else None
                has_priv = True if "private insurance" in lower else None
                upd = await self.toolkit.request_or_execute_update_patient_details(
                    case_id=case.case_id,
                    patient_name=extracted_name,
                    age=extracted_age,
                    gender=gender_val,
                    family_phone=extracted_phone,
                    family_language=fam_lang,
                    has_pmjay=has_pmjay,
                    has_private_insurance=has_priv,
                    confirm_immediately=False,
                )
                tool_events.append(upd)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next(
                    (a for a in reversed(refreshed.pending_actions) if not a.confirmed and a.actor_role == role),
                    None,
                )
                reply = upd.get("readback_text") or upd.get("message", "")
            elif any(
                w in lower
                for w in (
                    "status",
                    "update",
                    "haal",
                    "kya hua",
                    "stage",
                    "summary",
                    "progress",
                    "case detail",
                    "all detail",
                    "current detail",
                )
            ):
                st = await self.toolkit.get_family_case_status(case.case_id)
                tool_events.append(st)
                citations.extend(st["citations"])
                p = st["patient"]
                h = st["hospital"]
                t = st["treatment"]
                pol = st["police"]
                clm = st["claim"]
                gs = st["good_samaritan_rahveer"]
                hosp_txt = h["name"] or "not assigned yet"
                admit_txt = "admitted" if h["admitted"] else "not admitted yet"
                doc_txt = f"under {t['doctor_name']}" if t["doctor_handed_off"] and t["doctor_name"] else "awaiting doctor handoff"
                disch_txt = "discharge ready" if t["discharge_ready"] else "in treatment"
                pol_txt = f"{pol['status']}" + (f" ({pol['edar_id']})" if pol["edar_id"] else "")
                clm_txt = f"{clm['status']}" + (f" ({clm['claim_id']})" if clm["claim_id"] else "")
                gs_txt = f"{gs['helper_name']} ({gs['status']})" if gs["helper_name"] else gs["status"]
                reply = (
                    f"Case {st['case_id']} ({st['stage']}): Patient {p['name']}"
                    f"{' — ' + p['injury_summary'] if p['injury_summary'] else ''}. "
                    f"Hospital: {hosp_txt} ({admit_txt}, {doc_txt}, {disch_txt}). "
                    f"PM-RAHAT: {t['pm_rahat_tx_id'] or 'not opened yet'}, ₹{t['spend_inr']:,} of ₹{t['cap_inr']:,} used (Day {t['day_of_treatment']} of 7, zero deposit). "
                    f"Police eDAR: {pol_txt}. Hospital claim: {clm_txt}. Rah-Veer helper: {gs_txt}."
                )
            else:
                severity = "death" if any(w in lower for w in ("death", "died", "maut", "fatal")) else "grievous_injury"
                comp = await self.toolkit.get_family_compensation_guidance(case.case_id, outcome_severity=severity)
                tool_events.append(comp)
                route = comp["routes"][0]
                citations.extend(route["citations"])
                note = ""
                if any(w in lower for w in ("1.5", "lakh", "account", "cash", "paisa", "paise")):
                    note = "PM-RAHAT's ₹1.5 lakh is cashless hospital treatment cover, never cash to the family. "
                reply = f"{note}{route['description']} Required: {', '.join(route['required_documents'])}. {route['deadline_note']}"

        return AgentTurnResult(
            case_id=case.case_id,
            role=role,
            language=lang,
            reply_text=reply,
            citations=list(dict.fromkeys(citations)),
            pending_action=pending_action,
            handoff=handoff,
            tool_events=tool_events,
            latency_ms=0.0,
            mode_used="deterministic_orchestrator",
        )

    def _format_confirmation_reply(
        self,
        tool_name: str,
        exec_res: dict[str, Any],
        lang: LanguageCode,
    ) -> str:
        if tool_name == "joint_call_112":
            hosp = exec_res.get("hospital") or {}
            return (
                f"112 is on the line with you and has the details: {exec_res.get('reply_from_112')} "
                f"{hosp.get('name')} ({hosp.get('eta_minutes')} min) is alerted."
            )
        if tool_name == "open_pm_rahat_and_edar":
            return (
                f"Done. Registered on TMS 2.0 as {exec_res.get('tx_id')}; TMS sent the police request on eDAR "
                f"({exec_res.get('window_hours')} h). Family told: {exec_res.get('family_notice')}"
            )
        if tool_name == "finalize_discharge_and_bill":
            return (
                f"Done. Discharge recorded on TMS 2.0 for ₹{exec_res.get('claimed_inr', 0):,}; "
                "handed off to billing for SHA claim submission."
            )
        if tool_name in ("record_police_confirmation", "record_police_decision"):
            if exec_res.get("decision") in ("rejected", "transferred"):
                return f"Recorded in eDAR. {exec_res.get('detail')}"
            return f"Recorded in eDAR: {exec_res.get('officer_name')} accepted {exec_res.get('edar_id')}."
        if tool_name == "submit_sha_claim":
            if exec_res.get("status") == "needs_information":
                return exec_res.get("message") or "Claim cannot be submitted yet."
            return (
                f"Submitted on TMS 2.0: claim {exec_res.get('claim_id')} for ₹{exec_res.get('reimbursable_inr', 0):,}. "
                "The State Health Agency reviews it."
            )
        if tool_name == "file_good_samaritan_reward":
            return (
                "Recorded the helper's details and sent them to the police. The District Magistrate's committee "
                f"decides the ₹{exec_res.get('reward_amount_inr', 25000):,} award."
            )
        return f"Confirmed and executed {tool_name}."

    async def _record_metric(
        self,
        case_id: str,
        role: RoleAgent,
        lang: LanguageCode,
        latency_ms: float,
    ) -> None:
        await self.repo.record_voice_metric(
            VoiceTurnMetric(
                metric_id=f"MET-{uuid.uuid4().hex[:8].upper()}",
                case_id=case_id,
                role=role.value,
                language=lang.value,
                latency_ms=latency_ms,
                audio_minutes=0.25,
                cost_inr=round(0.25 * self.settings.live_audio_cost_per_min_inr, 2),
                task_completed=True,
            )
        )
