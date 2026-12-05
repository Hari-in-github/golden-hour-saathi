from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from google import genai
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.auth.exceptions import GoogleAuthError
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field

from golden_hour_saathi.agents.a2a import A2AHandoffEnvelope, build_a2a_handoff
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

        # 1. Check read-back confirmation gate first across all modes
        unconfirmed = [a for a in case.pending_actions if not a.confirmed]
        if unconfirmed and is_affirmative_confirmation(user_text):
            exec_res = await self.toolkit.confirm_pending_action(case.case_id, unconfirmed[-1].action_id)
            updated_case = await self.repo.get_case(case.case_id) or case
            handoff: A2AHandoffEnvelope | None = None
            reply = self._format_confirmation_reply(unconfirmed[-1].tool_name, exec_res, lang)

            if unconfirmed[-1].tool_name == "open_pm_rahat_and_edar":
                handoff, _ = build_a2a_handoff(
                    updated_case,
                    RoleAgent.DESK_COPILOT,
                    RoleAgent.POLICE_CALLER,
                    "eDAR sent; schedule 24/48h police confirmation call",
                    {"tx_id": exec_res.get("tx_id"), "edar_id": exec_res.get("edar_id")},
                )
                await self.repo.save_case(updated_case)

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
                adk_reply = await self._run_adk_turn(role, case.case_id, user_text)
                latency_ms = round((time.perf_counter() - t0) * 1000, 1)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_after = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                await self._record_metric(case.case_id, role, lang, latency_ms)
                return AgentTurnResult(
                    case_id=case.case_id,
                    role=role,
                    language=lang,
                    reply_text=adk_reply,
                    pending_action=pending_after,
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

        # Ensure google-genai client defaults pick up Vertex config when needed
        if self.settings.resolved_ai_mode() == "vertex":
            _ = genai.Client(
                vertexai=True,
                project=self.settings.google_cloud_project,
                location=self.settings.google_cloud_location,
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
                hosp_res = await self.toolkit.connect_112_and_alert_hospital(
                    case.case_id,
                    location_query=case.patient.crash_location or "NH-44",
                    district=case.district,
                )
                tool_events.extend([fa, hosp_res])
                citations.extend(fa["citations"])
                hosp = hosp_res["hospital"]
                is_bleeding = any(w in lower for w in ("khoon", "blood", "bleed", "raththam", "रक्त", "खून"))
                is_unconscious = any(w in lower for w in ("behosh", "unconscious", "saans", "breath", "மயக்கம்"))
                if lang == LanguageCode.TAMIL:
                    step = (
                        "சுத்தமான துணியால் காயத்தை அழுத்திப் பிடியுங்கள், கழற்ற வேண்டாம்."
                        if is_bleeding
                        else "மூச்சு விடுகிறாரா என்று பாருங்கள், ஹெல்மெட் அல்லது கழுத்தை வலுக்கட்டாயமாக திருப்ப வேண்டாம்."
                    )
                    reply = (
                        f"நான் உதவுகிறேன். 112 உடன் இணைக்கப்பட்டு {hosp['name']} ({hosp['eta_minutes']} நிமிடம்) "
                        f"தயாராக உள்ளது. {step}"
                    )
                elif is_bleeding:
                    reply = (
                        f"Main madad karti hoon. 112 connect ho gaya hai aur {hosp['name']} "
                        f"({hosp['eta_minutes']} min door) ko alert kar diya hai. "
                        "Saaf kapde se ghaav ko zor se dabaiye, bheegne par upar ek aur kapda rakhiye. Kya woh saans le rahe hain?"
                    )
                elif is_unconscious:
                    reply = (
                        f"Main saath hoon. 112 connected hai aur {hosp['name']} ({hosp['eta_minutes']} min door) alerted hai. "
                        "Dekhiye kya chhati uth rahi hai (saans chal rahi hai), helmet mat utariye aur paani mat dijiye."
                    )
                else:
                    reply = (
                        f"112 connect kar diya hai aur {hosp['name']} ({hosp['eta_minutes']} min door) ko PM-RAHAT alert bhej diya hai. "
                        "Victim ko safe side mein rakhiye aur bataiye: kya woh behosh hain ya khoon beh raha hai?"
                    )

                refreshed = await self.repo.get_case(case.case_id) or case
                handoff, _ = build_a2a_handoff(
                    refreshed,
                    RoleAgent.BYSTANDER,
                    RoleAgent.DESK_COPILOT,
                    "Incoming golden-hour victim pre-alerted",
                    {"hospital": hosp["name"], "eta_minutes": hosp["eta_minutes"]},
                )
                await self.repo.save_case(refreshed)

        elif role == RoleAgent.DESK_COPILOT:
            if any(w in lower for w in ("doctor", "handoff", "hand off", "handover")):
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
                patient_name = name_match.group(1) if name_match else (case.patient.name if case.patient.name != "Unknown Accident Victim" else "Ramesh Kumar")
                age = int(age_match.group(1)) if age_match else (case.patient.age or 35)
                fam_lang = "ta" if "tamil" in lower else ("hi" if "hindi" in lower else case.patient.family_language.value)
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
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                reply = req["readback_text"]

        elif role == RoleAgent.POLICE_CALLER:
            clk_res = await self.toolkit.check_police_clock(case.case_id)
            tool_events.append(clk_res)
            citations.append("TMS 2.0 – eDAR SOP §5.1-§5.4")
            if any(w in lower for w in ("escalate", "timeout", "collector", "no answer")):
                esc = await self.toolkit.escalate_police_timeout(case.case_id)
                tool_events.append(esc)
                reply = f"Escalated {case.case_id} ({case.police.station_name}) to District Collector / Nodal Officer."
            elif any(w in lower for w in ("verify", "confirmed", "record", "officer", "si ")):
                req = await self.toolkit.request_or_execute_police_confirmation(
                    case_id=case.case_id,
                    officer_name=case.police.officer_name or "SI Vikram Singh",
                    spoken_transcript=user_text,
                    confirm_immediately=False,
                )
                tool_events.append(req)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                reply = req["readback_text"]
            else:
                clk = clk_res["clock"]
                reply = (
                    f"Calling {case.police.station_name} for eDAR {case.police.edar_id or case.case_id} "
                    f"(PM-RAHAT {case.treatment.pm_rahat_tx_id or 'pending'}). "
                    f"Clock: {clk['remaining_hours']}h left of {int(clk['limit_hours'])}h window. "
                    "Officer, please speak your confirmation to verify this accident case."
                )

        else:  # RoleAgent.CLAIM_FAMILY
            if any(w in lower for w in ("good samaritan", "reward", "25000", "25,000", "bystander")):
                gs_res = await self.toolkit.file_good_samaritan_reward(
                    case_id=case.case_id,
                    bystander_name=case.good_samaritan.bystander_name or "Arjun Verma",
                    confirm_immediately=False,
                )
                tool_events.append(gs_res)
                citations.append("MoRTH Good Samaritan Award Scheme §4")
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                reply = gs_res["readback_text"]
            elif any(w in lower for w in ("hit", "mact", "compensation", "family", "muawza")):
                comp = await self.toolkit.get_family_compensation_guidance(case.case_id)
                tool_events.append(comp)
                route = comp["routes"][0]
                citations.extend(route["citations"])
                reply = f"{route['description']} Required: {', '.join(route['required_documents'])}. {route['deadline_note']}"
            else:
                chk = await self.toolkit.check_claim_pack(case.case_id)
                tool_events.append(chk)
                elig = chk["eligibility"]
                citations.extend(elig["citations"])
                req = await self.toolkit.request_or_execute_submit_claim(
                    case_id=case.case_id,
                    settle_immediately=True,
                    confirm_immediately=False,
                )
                tool_events.append(req)
                refreshed = await self.repo.get_case(case.case_id) or case
                pending_action = next((a for a in reversed(refreshed.pending_actions) if not a.confirmed), None)
                reply = req["readback_text"]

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
        if tool_name == "open_pm_rahat_and_edar":
            return (
                f"Confirmed! PM-RAHAT case {exec_res.get('tx_id')} opened, eDAR {exec_res.get('edar_id')} "
                f"sent ({exec_res.get('window_hours')}h police clock started), and family notified: {exec_res.get('family_notice')}"
            )
        if tool_name == "record_police_confirmation":
            return (
                f"Confirmed! Police confirmation locked for {exec_res.get('edar_id')} by "
                f"{exec_res.get('officer_name')}. Case turned green (police_confirmed)."
            )
        if tool_name == "submit_sha_claim":
            return (
                f"Confirmed! Claim {exec_res.get('claim_id')} ({exec_res.get('sha_reference_id')}) "
                f"submitted for ₹{exec_res.get('reimbursable_inr', 0):,} — status: {exec_res.get('status')}."
            )
        if tool_name == "file_good_samaritan_reward":
            return (
                f"Confirmed! ₹{exec_res.get('reward_amount_inr', 25000):,} Good Samaritan reward filed "
                f"(certs: {exec_res.get('hospital_certificate_id')}, {exec_res.get('police_certificate_id')})."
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
