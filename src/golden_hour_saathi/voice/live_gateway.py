from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.auth.exceptions import GoogleAuthError
from google.genai import errors as genai_errors
from google.genai import types

from golden_hour_saathi.agents.orchestrator import AgentOrchestrator
from golden_hour_saathi.agents.role_agents import get_role_instruction
from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import LanguageCode, RoleAgent
from golden_hour_saathi.storage.repository import CaseRepository, VoiceTurnMetric

logger = logging.getLogger(__name__)


class LiveVoiceGateway:
    """Bidirectional voice-to-voice WebSocket gateway using Gemini Live API + simulator fallback."""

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

    async def handle_websocket(
        self,
        websocket: WebSocket,
        role: RoleAgent,
        case_id: str,
    ) -> None:
        await websocket.accept()
        client = self._build_live_client()
        if client is not None:
            try:
                await self._run_gemini_live_session(websocket, client, role, case_id)
                return
            except (genai_errors.APIError, GoogleAuthError, RuntimeError, ValueError, OSError) as exc:
                logger.warning("Gemini Live connection unavailable (%s); using simulator mode", exc)

        await self._run_simulator_session(websocket, role, case_id)

    async def _run_gemini_live_session(
        self,
        websocket: WebSocket,
        client: genai.Client,
        role: RoleAgent,
        case_id: str,
    ) -> None:
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=types.Content(
                parts=[types.Part.from_text(text=get_role_instruction(role))]
            ),
            enable_affective_dialog=True,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        async with client.aio.live.connect(model=self.settings.live_model, config=config) as session:
            await websocket.send_json(
                {
                    "type": "session_ready",
                    "mode": "gemini_live",
                    "model": self.settings.live_model,
                    "role": role.value,
                    "case_id": case_id,
                }
            )
            turn_start = time.perf_counter()

            async def receive_from_gemini() -> None:
                nonlocal turn_start
                async for msg in session.receive():
                    server_content = getattr(msg, "server_content", None)
                    if server_content is None:
                        continue
                    if getattr(server_content, "interrupted", False):
                        await websocket.send_json({"type": "interrupted", "reason": "barge_in"})
                        continue
                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn and model_turn.parts:
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                b64 = base64.b64encode(inline.data).decode("ascii")
                                await websocket.send_json(
                                    {"type": "audio_delta", "data_b64": b64, "sample_rate": 24000}
                                )
                            txt = getattr(part, "text", None)
                            if txt:
                                latency = round((time.perf_counter() - turn_start) * 1000, 1)
                                await websocket.send_json(
                                    {
                                        "type": "transcript",
                                        "speaker": "agent",
                                        "text": txt,
                                        "latency_ms": latency,
                                    }
                                )
                    out_tx = getattr(server_content, "output_transcription", None)
                    if out_tx and getattr(out_tx, "text", None):
                        latency = round((time.perf_counter() - turn_start) * 1000, 1)
                        await self.repo.record_voice_metric(
                            VoiceTurnMetric(
                                metric_id=f"MET-{uuid.uuid4().hex[:8].upper()}",
                                case_id=case_id,
                                role=role.value,
                                language="hi-en",
                                latency_ms=latency,
                                audio_minutes=0.25,
                                cost_inr=round(0.25 * self.settings.live_audio_cost_per_min_inr, 2),
                            )
                        )
                        await websocket.send_json(
                            {
                                "type": "transcript",
                                "speaker": "agent",
                                "text": out_tx.text,
                                "latency_ms": latency,
                            }
                        )

            recv_task = asyncio.create_task(receive_from_gemini())
            try:
                while True:
                    raw = await websocket.receive_text()
                    payload = json.loads(raw)
                    msg_type = payload.get("type")
                    if msg_type == "audio_chunk":
                        turn_start = time.perf_counter()
                        pcm_bytes = base64.b64decode(payload["data_b64"])
                        await session.send_realtime_input(
                            audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
                        )
                    elif msg_type == "user_text":
                        turn_start = time.perf_counter()
                        # Mirror through orchestrator tools to keep structured case state in sync
                        res = await self.orchestrator.handle_turn(
                            role=role,
                            case_id=case_id,
                            user_text=payload.get("text", ""),
                            language=payload.get("language"),
                            prefer_live_adk=False,
                        )
                        await session.send_client_content(
                            turns=types.Content(
                                role="user",
                                parts=[types.Part.from_text(text=payload.get("text", ""))],
                            ),
                            turn_complete=True,
                        )
                        await self._emit_orchestrator_side_effects(websocket, res)
                    elif msg_type == "barge_in":
                        await websocket.send_json({"type": "interrupted", "reason": "barge_in"})
                    elif msg_type == "confirm_action":
                        exec_res = await self.orchestrator.toolkit.confirm_pending_action(
                            case_id, payload.get("action_id")
                        )
                        await websocket.send_json({"type": "action_confirmed", "result": exec_res})
                        await self._send_case_snapshot(websocket, case_id)
            except WebSocketDisconnect:
                pass
            finally:
                recv_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await recv_task

    async def _run_simulator_session(
        self,
        websocket: WebSocket,
        role: RoleAgent,
        case_id: str,
    ) -> None:
        await websocket.send_json(
            {
                "type": "session_ready",
                "mode": "simulator",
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
                    exec_res = await self.orchestrator.toolkit.confirm_pending_action(
                        case_id, payload.get("action_id")
                    )
                    await websocket.send_json({"type": "action_confirmed", "result": exec_res})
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
