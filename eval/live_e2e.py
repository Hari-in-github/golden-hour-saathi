"""Live end-to-end check with real speech (makes paid Gemini calls; not part of the test suite).

1. Gemini Live speaks each scripted line (a real Hindi/Hinglish voice), which becomes the "caller" audio.
2. That audio is streamed, in real time, into the running app's voice WebSocket for each role.
3. The script records what the agent said and did (tool calls, read-backs, latency) and checks the case
   state through the REST API afterwards. Agent replies are saved as WAV files in eval/recordings/.

Usage (app running on http://127.0.0.1:8080 with Gemini credentials):
    uv run python eval/live_e2e.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
import uuid
import wave
from array import array
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8")
import websockets
from google import genai
from google.genai import types

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8080")
PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT")  # else taken from the credentials
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
LIVE_MODEL = os.environ.get("LIVE_MODEL", "gemini-3.8-live")
OUT = Path(__file__).parent / "recordings"

SCENES = [
    (
        "bystander",
        [
            "Hello! Highway pe accident hua hai, Lucknow mein NH-44 par. Ek aadmi behosh pada hai aur sir se khoon beh raha hai!",
            "Haan, 112 ko call karo.",  # 112 is called only after the caller's haan
        ],
    ),
    (
        "desk_copilot",
        [
            "Ek anjaan patient aaya hai, behosh hai, koi ID nahi hai. Lagbhag tees saal ka aadmi, NH-44 par bike accident, sir mein chot. Dr. Rao ne ise life-threatening declare kiya hai. PM-RAHAT case khol do.",
            "Family Tamil bolti hai.",  # the family's language is asked, never assumed
            "Haan, sab sahi hai, kar do.",
        ],
    ),
    (
        "police_caller",
        [
            "Main SI Vikram bol raha hoon, Station 14 se. Haan, NH-44 wala yeh accident maine verify kar liya hai, main confirm karta hoon.",
            "Haan, theek hai, record kar lijiye.",
        ],
    ),
]


async def speak(client: genai.Client, line: str) -> bytes:
    """Have Gemini Live say the line aloud; return 16 kHz 16-bit mono PCM."""
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction=types.Content(
            parts=[
                types.Part.from_text(
                    text=(
                        "You are a text-to-speech voice. You never answer, greet, help or add words. "
                        "When given a line in quotes, you read exactly that line aloud, word for word, "
                        "as an Indian speaker would say it, and then stop."
                    )
                )
            ]
        ),
    )
    pcm24 = bytearray()
    async with client.aio.live.connect(model=LIVE_MODEL, config=config) as s:
        await s.send_client_content(
            turns=types.Content(role="user", parts=[types.Part.from_text(text=f'Read aloud exactly: "{line}"')]),
            turn_complete=True,
        )
        async for m in s.receive():
            sc = m.server_content
            if sc and sc.model_turn:
                for p in sc.model_turn.parts:
                    if p.inline_data and p.inline_data.data:
                        pcm24 += p.inline_data.data
            if sc and sc.turn_complete:
                break
    src = array("h")
    src.frombytes(bytes(pcm24))
    out = array("h", (src[int(i * 1.5)] for i in range(int(len(src) / 1.5))))  # 24 kHz -> 16 kHz
    return out.tobytes()


def save_wav(path: Path, pcm: bytes, rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


async def run_scene(role: str, case_id: str, utterances: list[bytes]) -> dict:
    url = BASE.replace("http", "ws") + f"/ws/voice/{role}/{case_id}"
    log: dict = {"role": role, "tools": [], "latencies": [], "agent": [], "user": [], "errors": []}
    agent_audio = bytearray()
    async with websockets.connect(url, max_size=None) as ws:
        ready = json.loads(await ws.recv())
        if ready.get("type") != "session_ready" or ready.get("mode") != "gemini_live":
            log["errors"].append(f"not live: {ready}")
            return log
        log["model"] = ready.get("model")
        chunk = 3200  # 100 ms at 16 kHz
        for pcm in utterances:
            for i in range(0, len(pcm), chunk):
                await ws.send(json.dumps({"type": "audio_chunk", "data_b64": base64.b64encode(pcm[i : i + chunk]).decode()}))
                await asyncio.sleep(0.1)
            silence = b"\x00\x00" * 1600
            for _ in range(20):  # 2 s of silence so the model knows the speaker finished
                await ws.send(json.dumps({"type": "audio_chunk", "data_b64": base64.b64encode(silence).decode()}))
                await asyncio.sleep(0.1)
            last = time.monotonic()
            heard_agent = False
            while time.monotonic() - last < (4 if heard_agent else 20):
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except TimeoutError:
                    continue
                msg = json.loads(raw)
                t = msg.get("type")
                if t == "audio_delta":
                    heard_agent = True
                    agent_audio += base64.b64decode(msg["data_b64"])
                    last = time.monotonic()
                elif t == "transcript":
                    key = "agent" if msg["speaker"] == "agent" else "user"
                    if log[key] and log[key][-1][0] == msg.get("turn_id"):
                        log[key][-1][1] += msg["text"]
                    else:
                        log[key].append([msg.get("turn_id"), msg["text"]])
                    last = time.monotonic()
                elif t == "tool_call":
                    log["tools"].append(f"{msg['name']}({json.dumps(msg['args'], ensure_ascii=False)}) -> {msg['status']}")
                    last = time.monotonic()
                elif t == "latency":
                    log["latencies"].append(msg["latency_ms"])
                elif t == "session_error":
                    log["errors"].append(msg["message"])
                    break
    save_wav(OUT / f"{case_id}-{role}-agent.wav", bytes(agent_audio), 24000)
    return log


async def main() -> int:
    client = genai.Client(vertexai=True, project=PROJECT, location=LOCATION)
    case_id = f"CASE-E2E-{uuid.uuid4().hex[:4].upper()}"
    print(f"Case {case_id}  (app {BASE})\n")
    ok = True
    for role, lines in SCENES:
        audio = [await speak(client, line) for line in lines]
        for n, pcm in enumerate(audio):
            save_wav(OUT / f"{case_id}-{role}-caller-{n + 1}.wav", pcm, 16000)
        log = await run_scene(role, case_id, audio)
        print(f"== {role}  model={log.get('model')}")
        for _, text in log["user"]:
            print(f"  caller (as heard): {text.strip()}")
        for _, text in log["agent"]:
            print(f"  agent: {text.strip()}")
        for tool in log["tools"]:
            print(f"  tool: {tool}")
        print(f"  reply latency ms: {log['latencies']}")
        for err in log["errors"]:
            ok = False
            print(f"  ERROR: {err}")
        print()

    async with httpx.AsyncClient(timeout=30) as http:
        case = (await http.get(f"{BASE}/api/cases/{case_id}")).json()["case"]
    checks = {
        "112 connected + hospital alerted": bool(case.get("emergency_112_connected") and case.get("hospital")),
        "PM-RAHAT case opened (TMS treatment ID)": bool(case["treatment"].get("pm_rahat_tx_id")),
        "opened as unidentified patient": case["patient"].get("identity_status") == "unidentified",
        "life-threatening declared by staff, 48 h window": bool(
            case["treatment"].get("life_threatening") and case["police"].get("confirmation_window_hours") == 48
        ),
        "eDAR sent to police": bool(case["police"].get("edar_sent_at")),
        "family told 'no deposit' in Tamil, as staff said": bool(
            case["treatment"].get("no_deposit_notified_family") and case["treatment"].get("family_notice_language") == "ta"
        ),
        "police confirmation recorded": bool(case["police"].get("confirmed_at")),
    }
    print("== Case state after the calls")
    for name, passed in checks.items():
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
        ok = ok and passed
    print(f"\nRecordings: {OUT}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
