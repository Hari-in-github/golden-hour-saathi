from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import math
import time
import uuid
from array import array
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from golden_hour_saathi.agents.orchestrator import AgentOrchestrator, _detect_language
from golden_hour_saathi.agents.role_agents import build_live_tools, get_live_instruction
from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import LanguageCode, RoleAgent
from golden_hour_saathi.storage.repository import CaseRepository, VoiceTurnMetric

logger = logging.getLogger(__name__)

SPEECH_RMS_THRESHOLD = 600  # 16-bit PCM level above which a mic chunk counts as speech


class _TurnClock:
    """Measures one exchange: from the end of the speaker's speech to the agent's first audio."""

    def __init__(self) -> None:
        self.index = 0
        self.last_speech_at: float | None = None
        self.model_started = False
        self.latency_ms: float | None = None
        self.in_bytes = 0
        self.out_bytes = 0
        self.user_text = ""
        self.previous_turn_end: float | None = None

    def observe_mic(self, pcm: bytes) -> None:
        self.in_bytes += len(pcm)
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if samples and math.sqrt(sum(x * x for x in samples) / len(samples)) >= SPEECH_RMS_THRESHOLD:
            self.last_speech_at = time.perf_counter()

    def mark_speech_end(self) -> None:
        self.last_speech_at = time.perf_counter()

    def latency_since_speech(self) -> float | None:
        # Only a reply to new speech counts: an agent's follow-up without new speech has no latency.
        if self.last_speech_at is None:
            return None
        if self.previous_turn_end is not None and self.last_speech_at <= self.previous_turn_end:
            return None
        return round((time.perf_counter() - self.last_speech_at) * 1000, 1)

    def next(self) -> None:
        self.previous_turn_end = time.perf_counter()
        self.index += 1
        self.model_started = False
        self.latency_ms = None
        self.in_bytes = 0
        self.out_bytes = 0
        self.user_text = ""


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


class LiveVoiceGateway:
    """Voice-to-voice WebSocket gateway: browser audio <-> Gemini Live, with the role's tools.

    The simulator runs only when explicitly allowed (ALLOW_SIMULATOR=true); otherwise a failed
    Gemini connection is reported to the page, never replaced by scripted replies.
    """

    def __init__(
        self,
        repo: CaseRepository,
        orchestrator: AgentOrchestrator,
        on_case_updated: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.repo = repo
        self.orchestrator = orchestrator
        self.settings = get_settings()
        self.on_case_updated = on_case_updated

    def _build_live_client(self) -> genai.Client | None:
        mode = self.settings.resolved_ai_mode()
        if mode == "vertex":
            return genai.Client(
                vertexai=True,
                project=self.settings.google_cloud_project,
                location=self.settings.google_cloud_location,
            )
        if mode == "gemini_api":
            return genai.Client(api_key=self.settings.gemini_api_key)
        return None

    async def handle_websocket(self, websocket: WebSocket, role: RoleAgent, case_id: str) -> None:
        await websocket.accept()
        client = self._build_live_client()
        reason = (
            "No Google credentials found: set GOOGLE_APPLICATION_CREDENTIALS or run "
            "'gcloud auth application-default login'."
        )
        if client is not None:
            try:
                await self._run_gemini_live_session(websocket, client, role, case_id)
                return
            except WebSocketDisconnect:
                return
            except Exception as exc:  # any failure must be visible, never silently replaced
                logger.exception("Gemini Live session failed")
                reason = f"Gemini Live unavailable: {type(exc).__name__}: {str(exc)[:200]}"

        if self.settings.allow_simulator:
            await self._run_simulator_session(websocket, role, case_id, reason)
            return
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "session_error", "message": reason})
            await websocket.close()

    async def _run_gemini_live_session(
        self,
        websocket: WebSocket,
        client: genai.Client,
        role: RoleAgent,
        case_id: str,
    ) -> None:
        toolkit = self.orchestrator.toolkit
        tools = build_live_tools(toolkit, role, case_id)
        tools_by_name = {fn.__name__: fn for fn in tools}
        api_option = "VERTEX_AI" if self.settings.resolved_ai_mode() == "vertex" else "GEMINI_API"
        declarations = [
            types.FunctionDeclaration.from_callable_with_api_option(callable=fn, api_option=api_option)
            for fn in tools
        ]
        def live_config(resume_handle: str | None) -> types.LiveConnectConfig:
            return types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                system_instruction=types.Content(
                    parts=[types.Part.from_text(text=get_live_instruction(role, case_id))]
                ),
                tools=[types.Tool(function_declarations=declarations)],
                # End the speaker's turn after a short pause so replies start quickly.
                realtime_input_config=types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                        silence_duration_ms=self.settings.end_of_speech_silence_ms,
                    )
                ),
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
                # Gemini ends a Live connection after its time limit; the handle lets the next one
                # carry on the same conversation, and the sliding window keeps a long call within limits.
                session_resumption=types.SessionResumptionConfig(handle=resume_handle),
                context_window_compression=types.ContextWindowCompressionConfig(
                    sliding_window=types.SlidingWindow()
                ),
            )

        turn = _TurnClock()
        state: dict[str, Any] = {"handle": None, "browser_rx": None}
        connected_once = False
        failures = 0
        try:
            while True:
                try:
                    async with client.aio.live.connect(
                        model=self.settings.live_model, config=live_config(state["handle"])
                    ) as session:
                        await websocket.send_json(
                            {
                                "type": "session_ready",
                                "mode": "gemini_live",
                                "model": self.settings.live_model,
                                "role": role.value,
                                "case_id": case_id,
                                "tools": list(tools_by_name),
                                "resumed": connected_once,
                            }
                        )
                        connected_once = True
                        failures = 0
                        browser_left = await self._pump_live_session(
                            websocket, session, toolkit, tools_by_name, role, case_id, turn, state
                        )
                    if browser_left:
                        return
                    logger.info("Gemini Live session ended; reconnecting (resumable=%s)", bool(state["handle"]))
                except WebSocketDisconnect:
                    raise
                except Exception:
                    if not connected_once:
                        raise  # the first connection failing is reported to the page by the caller
                    failures += 1
                    logger.exception("Gemini Live session lost (attempt %s)", failures)
                    if failures >= 2:
                        state["handle"] = None  # a stale handle must not block a fresh session
                    if failures > 4:
                        raise
                turn.model_started = False
                await websocket.send_json({"type": "session_reconnecting"})
                if failures:
                    await asyncio.sleep(min(failures, 3))
        finally:
            browser_rx = state["browser_rx"]
            if browser_rx is not None:
                browser_rx.cancel()

    async def _pump_live_session(
        self,
        websocket: WebSocket,
        session: Any,
        toolkit: Any,
        tools_by_name: dict[str, Callable[..., Any]],
        role: RoleAgent,
        case_id: str,
        turn: _TurnClock,
        state: dict[str, Any],
    ) -> bool:
        """Carries one Gemini Live connection. True: the browser left; False: Gemini ended the connection."""
        state["pending_created_this_turn"] = False
        state["model_spoke_since_pending"] = False

        async def run_tool(fc: types.FunctionCall) -> None:
            name = fc.name or ""
            args = dict(fc.args or {})
            started = time.perf_counter()
            if name == "confirm_pending_action" and state.get("pending_created_this_turn"):
                safe: Any = {
                    "status": "not_allowed",
                    "error": (
                        "Cannot confirm a pending action in the same turn it was created. "
                        "Read back the details to the user and wait for their explicit confirmation."
                    ),
                }
            else:
                try:
                    safe = _json_safe(await tools_by_name[name](**args))
                except Exception as exc:  # report the failure to the model and to the screen
                    logger.exception("Tool %s failed", name)
                    safe = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            await session.send_tool_response(
                function_responses=[
                    types.FunctionResponse(id=fc.id, name=name, response={"result": safe})
                ]
            )
            status = safe.get("status") if isinstance(safe, dict) else None
            if status == "awaiting_confirmation":
                state["pending_created_this_turn"] = True
                state["model_spoke_since_pending"] = False
            cited = safe.get("citations") if isinstance(safe, dict) else None
            await websocket.send_json(
                {
                    "type": "tool_call",
                    "name": name,
                    "args": _json_safe(args),
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                    "citations": [c for c in cited if isinstance(c, str)] if isinstance(cited, list) else [],
                    # The government system a step stands in for (all simulated in this demo).
                    "system": safe.get("simulated_system") if isinstance(safe, dict) else None,
                }
            )
            if status == "awaiting_confirmation":
                case = await self.repo.get_case(case_id)
                pending = [a for a in (case.pending_actions if case else []) if not a.confirmed]
                if pending:
                    await websocket.send_json(
                        {"type": "pending_confirmation", "action": pending[-1].model_dump(mode="json")}
                    )
            elif name == "confirm_pending_action" and status not in (
                "no_pending_action",
                "error",
                "needs_information",
                "not_allowed",
            ):
                await websocket.send_json({"type": "action_confirmed", "result": safe, "via": "voice"})
                if isinstance(safe, dict) and safe.get("handoff"):
                    await websocket.send_json({"type": "a2a_handoff", "handoff": safe["handoff"]})
            await self._send_case_snapshot(websocket, case_id)

        async def receive_from_gemini() -> None:
            going_away = False
            # session.receive() ends after each completed turn, so keep reading turn after turn.
            while True:
                got_any = False
                async for msg in session.receive():
                    got_any = True
                    update = msg.session_resumption_update
                    if update and update.resumable and update.new_handle:
                        state["handle"] = update.new_handle
                    if msg.go_away is not None:
                        # Gemini is about to close this connection: move to a new one between replies.
                        going_away = True
                        if not turn.model_started:
                            return
                    if msg.tool_call and msg.tool_call.function_calls:
                        for fc in msg.tool_call.function_calls:
                            await run_tool(fc)
                    sc = msg.server_content
                    if sc is None:
                        continue
                    if sc.interrupted:
                        state["pending_created_this_turn"] = False
                        state["model_spoke_since_pending"] = False
                        # The cut-off reply is over: the next one is a new exchange with its own turn id, so the
                        # page never joins the two.
                        if turn.model_started:
                            await self._record_turn_metric(case_id, role, turn)
                            turn.next()
                        else:
                            turn.index += 1
                        await websocket.send_json({"type": "interrupted", "reason": "barge_in"})
                        if going_away:
                            return
                        continue
                    if sc.input_transcription and sc.input_transcription.text:
                        state["pending_created_this_turn"] = False
                        state["model_spoke_since_pending"] = False
                        turn.user_text += sc.input_transcription.text
                        await websocket.send_json(
                            {
                                "type": "transcript",
                                "speaker": "user",
                                "turn_id": f"u{turn.index}",
                                "text": sc.input_transcription.text,
                            }
                        )
                    if sc.model_turn and sc.model_turn.parts:
                        for part in sc.model_turn.parts:
                            inline = part.inline_data
                            if not (inline and inline.data):
                                continue
                            if state.get("pending_created_this_turn"):
                                state["model_spoke_since_pending"] = True
                            if not turn.model_started:
                                turn.model_started = True
                                turn.latency_ms = turn.latency_since_speech()
                                if turn.latency_ms is not None:
                                    await websocket.send_json(
                                        {"type": "latency", "latency_ms": turn.latency_ms}
                                    )
                            turn.out_bytes += len(inline.data)
                            await websocket.send_json(
                                {
                                    "type": "audio_delta",
                                    "data_b64": base64.b64encode(inline.data).decode("ascii"),
                                    "sample_rate": 24000,
                                }
                            )
                    if sc.output_transcription and sc.output_transcription.text:
                        if state.get("pending_created_this_turn"):
                            state["model_spoke_since_pending"] = True
                        await websocket.send_json(
                            {
                                "type": "transcript",
                                "speaker": "agent",
                                "turn_id": f"a{turn.index}",
                                "text": sc.output_transcription.text,
                                "latency_ms": turn.latency_ms,
                            }
                        )
                    # An empty turn (no agent audio yet, e.g. around a tool call) does not end the exchange.
                    if sc.turn_complete and (turn.model_started or state.get("model_spoke_since_pending")):
                        state["pending_created_this_turn"] = False
                        state["model_spoke_since_pending"] = False
                    if sc.turn_complete and turn.model_started:
                        await self._record_turn_metric(case_id, role, turn)
                        turn.next()
                    if sc.turn_complete and going_away:
                        return
                if not got_any:
                    return

        recv_task = asyncio.create_task(receive_from_gemini())
        try:
            while True:
                # The browser's next message is awaited across Gemini connections, so none is lost.
                if state["browser_rx"] is None:
                    state["browser_rx"] = asyncio.create_task(websocket.receive_text())
                receive: asyncio.Task[str] = state["browser_rx"]
                done, _ = await asyncio.wait({receive, recv_task}, return_when=asyncio.FIRST_COMPLETED)
                if receive in done:
                    state["browser_rx"] = None
                    try:
                        raw = receive.result()
                    except WebSocketDisconnect:
                        return True
                    await self._forward_browser_message(websocket, session, toolkit, role, case_id, turn, state, raw)
                    continue
                recv_task.result()  # a Gemini-side failure is raised to the reconnecting caller
                return False
        finally:
            if not recv_task.done():
                recv_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await recv_task

    async def _forward_browser_message(
        self,
        websocket: WebSocket,
        session: Any,
        toolkit: Any,
        role: RoleAgent,
        case_id: str,
        turn: _TurnClock,
        state: dict[str, Any],
        raw: str,
    ) -> None:
        payload = json.loads(raw)
        msg_type = payload.get("type")
        if msg_type == "audio_chunk":
            pcm_bytes = base64.b64decode(payload["data_b64"])
            prev_speech = turn.last_speech_at
            turn.observe_mic(pcm_bytes)
            if turn.last_speech_at != prev_speech:
                state["pending_created_this_turn"] = False
                state["model_spoke_since_pending"] = False
            await session.send_realtime_input(
                audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
            )
        elif msg_type == "user_text":
            text = payload.get("text", "")
            state["pending_created_this_turn"] = False
            state["model_spoke_since_pending"] = False
            turn.mark_speech_end()
            turn.user_text += text
            await websocket.send_json(
                {
                    "type": "transcript",
                    "speaker": "user",
                    "turn_id": f"t{time.time_ns()}",
                    "text": text,
                }
            )
            await session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part.from_text(text=text)]),
                turn_complete=True,
            )
        elif msg_type == "barge_in":
            await websocket.send_json({"type": "interrupted", "reason": "barge_in"})
        elif msg_type == "confirm_action":
            state["pending_created_this_turn"] = False
            state["model_spoke_since_pending"] = False
            safe = _json_safe(
                await toolkit.confirm_pending_action(case_id, payload.get("action_id"), actor_role=role)
            )
            await websocket.send_json({"type": "action_confirmed", "result": safe, "via": "screen"})
            if isinstance(safe, dict) and safe.get("handoff"):
                await websocket.send_json({"type": "a2a_handoff", "handoff": safe["handoff"]})
            await self._send_case_snapshot(websocket, case_id)
            turn.mark_speech_end()
            note = (
                "(Confirmed on screen; the action was executed with this result: "
                f"{json.dumps(safe)[:1500]}. Tell me briefly that it is done.)"
            )
            await session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part.from_text(text=note)]),
                turn_complete=True,
            )

    async def _record_turn_metric(self, case_id: str, role: RoleAgent, turn: _TurnClock) -> None:
        if turn.latency_ms is None and turn.out_bytes == 0:
            return
        minutes = turn.in_bytes / (16000 * 2 * 60) + turn.out_bytes / (24000 * 2 * 60)
        await self.repo.record_voice_metric(
            VoiceTurnMetric(
                metric_id=f"MET-{uuid.uuid4().hex[:8].upper()}",
                case_id=case_id,
                role=role.value,
                language=_detect_language(turn.user_text).value,
                latency_ms=turn.latency_ms or 0.0,
                source="gemini_live" if turn.latency_ms is not None else "gemini_live_untimed",
                audio_minutes=round(minutes, 4),
                cost_inr=round(minutes * self.settings.live_audio_cost_per_min_inr, 4),
            )
        )

    async def _run_simulator_session(
        self,
        websocket: WebSocket,
        role: RoleAgent,
        case_id: str,
        reason: str = "",
    ) -> None:
        """Offline rehearsal mode (ALLOW_SIMULATOR=true only): scripted, rule-based, not Gemini."""
        await websocket.send_json(
            {
                "type": "session_ready",
                "mode": "simulator",
                "reason": reason,
                "role": role.value,
                "case_id": case_id,
            }
        )
        audio_bytes_buffered = 0
        try:
            while True:
                raw = await websocket.receive_text()
                payload = json.loads(raw)
                msg_type = payload.get("type")

                if msg_type == "barge_in":
                    audio_bytes_buffered = 0
                    await websocket.send_json({"type": "interrupted", "reason": "barge_in"})
                    continue

                if msg_type == "audio_chunk":
                    chunk = base64.b64decode(payload.get("data_b64", ""))
                    audio_bytes_buffered += len(chunk)
                    continue

                if msg_type == "end_turn":
                    text = payload.get("fallback_text") or (
                        "Highway pe accident hua hai, khoon beh raha hai!"
                        if role == RoleAgent.BYSTANDER
                        else "Patient Ramesh Kumar age 35 NH-44 bike crash, family speaks Tamil"
                    )
                    buffered = audio_bytes_buffered
                    audio_bytes_buffered = 0
                    res = await self.orchestrator.handle_turn(
                        role=role,
                        case_id=case_id,
                        user_text=text,
                        language=payload.get("language"),
                        prefer_live_adk=False,
                    )
                    await websocket.send_json(
                        {
                            "type": "transcript",
                            "speaker": "user",
                            "text": text,
                            "language": res.language.value,
                            "audio_bytes": buffered,
                        }
                    )
                    await self._emit_orchestrator_side_effects(websocket, res)
                    continue

                if msg_type == "user_text":
                    user_text = payload.get("text", "").strip()
                    lang = payload.get("language")
                    await websocket.send_json(
                        {
                            "type": "transcript",
                            "speaker": "user",
                            "text": user_text,
                            "language": lang or LanguageCode.HINGLISH.value,
                        }
                    )
                    res = await self.orchestrator.handle_turn(
                        role=role,
                        case_id=case_id,
                        user_text=user_text,
                        language=lang,
                    )
                    await self._emit_orchestrator_side_effects(websocket, res)
                    continue

                if msg_type == "confirm_action":
                    exec_res = _json_safe(
                        await self.orchestrator.toolkit.confirm_pending_action(
                            case_id, payload.get("action_id"), actor_role=role
                        )
                    )
                    await websocket.send_json({"type": "action_confirmed", "result": exec_res, "via": "screen"})
                    if isinstance(exec_res, dict) and exec_res.get("handoff"):
                        await websocket.send_json({"type": "a2a_handoff", "handoff": exec_res["handoff"]})
                    await self._send_case_snapshot(websocket, case_id)
        except WebSocketDisconnect:
            return

    async def _emit_orchestrator_side_effects(self, websocket: WebSocket, res: Any) -> None:
        await websocket.send_json(
            {
                "type": "transcript",
                "speaker": "agent",
                "text": res.reply_text,
                "language": res.language.value,
                "citations": res.citations,
                "latency_ms": res.latency_ms,
                "mode_used": res.mode_used,
            }
        )
        if res.pending_action is not None:
            await websocket.send_json(
                {
                    "type": "pending_confirmation",
                    "action": res.pending_action.model_dump(mode="json"),
                }
            )
        if res.handoff is not None:
            await websocket.send_json(
                {
                    "type": "a2a_handoff",
                    "handoff": res.handoff.model_dump(mode="json"),
                }
            )
        await self._send_case_snapshot(websocket, res.case_id)

    async def _send_case_snapshot(self, websocket: WebSocket, case_id: str) -> None:
        case = await self.repo.get_case(case_id)
        if case is not None:
            await websocket.send_json({"type": "case_updated", "case": case.model_dump(mode="json")})
        if self.on_case_updated is not None:
            await self.on_case_updated(case_id)
