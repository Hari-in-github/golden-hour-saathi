from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from golden_hour_saathi.api.main import create_app
from golden_hour_saathi.config import get_settings

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@pytest.fixture(autouse=True)
def offline_settings(monkeypatch: pytest.MonkeyPatch):
    """Tests never call the model: no credentials, scripted simulator allowed."""
    monkeypatch.setenv("AI_MODE", "mock")
    monkeypatch.setenv("ALLOW_SIMULATOR", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_rest_lifecycle_and_dashboard(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "api.db", seed=True)
    with TestClient(app) as client:
        if DIST.exists():  # the web app is served only once it has been built
            index = client.get("/")
            assert index.status_code == 200
            assert "Golden Hour Saathi" in index.text

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        agents = client.get("/api/agents")
        assert agents.status_code == 200
        assert len(agents.json()["agents"]) == 6

        funnel = client.get("/api/dashboard/funnel?district=Lucknow")
        assert funnel.status_code == 200
        data = funnel.json()
        assert data["funnel"]["crashes_reported"] >= 9
        assert len(data["funnel"]["station_bottlenecks"]) >= 1

        # Create fresh case & advance through read-back gate
        created = client.post(
            "/api/cases",
            json={
                "case_id": "CASE-API-1",
                "district": "Lucknow",
                "crash_location": "NH-44 Km 18",
                "patient_name": "Ramesh Kumar",
                "family_language": "ta",
            },
        )
        assert created.status_code == 200

        turn = client.post(
            "/api/cases/CASE-API-1/turn",
            json={"role": "desk_copilot", "text": "Patient Ramesh Kumar age 35 bike crash, family speaks Tamil"},
        )
        assert turn.status_code == 200
        assert turn.json()["pending_action"] is not None
        action_id = turn.json()["pending_action"]["action_id"]

        conf = client.post("/api/cases/CASE-API-1/confirm", json={"action_id": action_id})
        assert conf.status_code == 200
        assert conf.json()["status"] == "executed"
        assert conf.json()["tx_id"].startswith("TX-")

        # Fast-forward police clock to 45h elapsed -> near timeout
        # Not declared life-threatening: 24 h window, so 21 h elapsed is near timeout.
        adv = client.post("/api/cases/CASE-API-1/advance-clock", json={"police_hours_elapsed": 21.0})
        assert adv.status_code == 200
        assert adv.json()["police_clock"]["is_near_timeout"] is True
        assert adv.json()["police_status"] == "pending"

        # Staff Copilot Q&A
        ask = client.post(
            "/api/copilot/ask",
            json={"question": "Which cases in my district may time out today?", "district": "Lucknow"},
        )
        assert ask.status_code == 200
        assert "CASE-API-1" in ask.json()["at_risk_case_ids"]
        assert len(ask.json()["citations"]) >= 1


def test_voice_and_dashboard_websockets(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "ws.db", seed=True)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/dashboard") as dash_ws:
            snap = dash_ws.receive_json()
            assert snap["type"] == "dashboard_snapshot"
            assert snap["overview"]["funnel"]["district"] == "Lucknow"

        with client.websocket_connect("/ws/voice/bystander/CASE-WS-1") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"
            assert ready["role"] == "bystander"

            ws.send_json(
                {
                    "type": "user_text",
                    "text": "Highway pe accident hua hai, khoon beh raha hai!",
                    "language": "hi-en",
                }
            )
            user_tx = ws.receive_json()
            assert user_tx["type"] == "transcript" and user_tx["speaker"] == "user"
            agent_tx = ws.receive_json()
            assert agent_tx["type"] == "transcript" and agent_tx["speaker"] == "agent"
            assert "112" in agent_tx["text"]
            pending = ws.receive_json()  # 112 waits for the caller's haan
            assert pending["type"] == "pending_confirmation"
            assert ws.receive_json()["type"] == "case_updated"
            ws.send_json({"type": "user_text", "text": "Haan, call karo"})
            _ = ws.receive_json()  # user
            _ = ws.receive_json()  # agent: 112 is on the line
            handoff_msg = ws.receive_json()
            assert handoff_msg["type"] == "a2a_handoff"
            case_msg = ws.receive_json()
            assert case_msg["type"] == "case_updated"

            # Barge-in interrupt
            ws.send_json({"type": "barge_in"})
            interrupted = ws.receive_json()
            assert interrupted["type"] == "interrupted"

            # Simulated audio chunk + end_turn
            pcm = b"\x00\x01" * 160
            ws.send_json({"type": "audio_chunk", "data_b64": base64.b64encode(pcm).decode("ascii")})
            ws.send_json({"type": "end_turn", "fallback_text": "Police case se dar lag raha hai"})
            u2 = ws.receive_json()
            assert u2["audio_bytes"] == len(pcm)
            a2 = ws.receive_json()
            assert "134A" in a2["text"]
            _ = ws.receive_json()  # case_updated

        with client.websocket_connect("/ws/voice/desk_copilot/CASE-WS-1") as desk_ws:
            _ = desk_ws.receive_json()  # session_ready
            desk_ws.send_json(
                {"type": "user_text", "text": "Patient Arjun age 29 NH-44 crash family speaks Tamil"}
            )
            _ = desk_ws.receive_json()  # user
            _ = desk_ws.receive_json()  # agent readback
            pending_msg = desk_ws.receive_json()
            assert pending_msg["type"] == "pending_confirmation"
            action_id = pending_msg["action"]["action_id"]
            _ = desk_ws.receive_json()  # case_updated

            desk_ws.send_json({"type": "confirm_action", "action_id": action_id})
            confirmed = desk_ws.receive_json()
            assert confirmed["type"] == "action_confirmed"
            assert confirmed["result"]["tx_id"].startswith("TX-")
            _ = desk_ws.receive_json()  # case_updated


def test_failed_gemini_is_reported_not_simulated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_SIMULATOR", "false")
    get_settings.cache_clear()
    app = create_app(db_path=tmp_path / "nosim.db", seed=True)
    with TestClient(app) as client, client.websocket_connect("/ws/voice/desk_copilot/CASE-X") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "session_error"
        assert "credentials" in msg["message"]


def test_police_timeout_is_not_rejection(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "timeout.db", seed=True)
    with TestClient(app) as client:
        client.post("/api/cases", json={"case_id": "CASE-T1", "district": "Lucknow", "patient_name": "Ravi"})
        pending = client.post(
            "/api/cases/CASE-T1/turn",
            json={"role": "desk_copilot", "text": "Patient Ravi age 40 NH-44 crash, family speaks Hindi"},
        ).json()["pending_action"]
        client.post("/api/cases/CASE-T1/confirm", json={"action_id": pending["action_id"]})
        late = client.post("/api/cases/CASE-T1/advance-clock", json={"police_hours_elapsed": 25.0}).json()
        assert late["police_status"] == "timed_out"


def test_sample_cases_follow_the_police_window_rule_and_reset(tmp_path: Path) -> None:
    """48 h only where the hospital declared the case life-threatening; a reset restores sample cases, keeps new ones."""
    from golden_hour_saathi.storage.seed import build_seed_cases

    for case in build_seed_cases():
        if case.police.edar_id:
            expected = 48 if case.treatment.life_threatening else 24
            assert case.police.confirmation_window_hours == expected, case.case_id
        if case.treatment.life_threatening:
            assert case.treatment.life_threatening_declared_by, case.case_id

    app = create_app(db_path=tmp_path / "reset.db", seed=True)
    with TestClient(app) as client:
        new_case = client.post("/api/cases", json={"district": "Lucknow"}).json()["case"]
        assert new_case["patient"]["crash_location"] == ""
        new_id = new_case["case_id"]
        client.post("/api/cases/CASE-TX-0098/advance-clock", json={"police_hours_elapsed": 30})
        assert client.get("/api/cases/CASE-TX-0098").json()["police_status"] == "timed_out"
        assert client.post("/api/demo/reset-cases").json()["reset"] == len(build_seed_cases())
        assert client.get("/api/cases/CASE-TX-0098").json()["police_status"] == "pending"
        assert client.get(f"/api/cases/{new_id}").status_code == 200


class _FakeLiveSession:
    def __init__(self, messages: list, then_wait: bool) -> None:
        self.messages = messages
        self.then_wait = then_wait
        self.sent: list[str] = []
        self.tool_responses: list[dict] = []

    async def receive(self):
        import asyncio

        for m in self.messages:
            yield m
        self.messages = []
        if self.then_wait:
            await asyncio.Event().wait()

    async def send_client_content(self, turns, turn_complete=True) -> None:
        self.sent.append(turns.parts[0].text)

    async def send_realtime_input(self, audio=None) -> None:
        pass

    async def send_tool_response(self, function_responses=None) -> None:
        if function_responses:
            for fr in function_responses:
                self.tool_responses.append({"name": fr.name, "response": fr.response})


class _FakeLiveClient:
    """Gemini Live stand-in: the first connection gives a resumption handle and then goes away."""

    def __init__(self) -> None:
        from google.genai import types

        self.handles: list[str | None] = []
        self.sessions = [
            _FakeLiveSession(
                [
                    types.LiveServerMessage(
                        session_resumption_update=types.LiveServerSessionResumptionUpdate(
                            new_handle="h1", resumable=True
                        )
                    ),
                    types.LiveServerMessage(go_away=types.LiveServerGoAway()),
                ],
                then_wait=True,
            ),
            _FakeLiveSession([], then_wait=True),
        ]
        outer = self

        class _Live:
            def connect(self, model, config):
                import contextlib

                outer.handles.append(config.session_resumption.handle)
                session = outer.sessions[len(outer.handles) - 1]

                @contextlib.asynccontextmanager
                async def cm():
                    yield session

                return cm()

        class _Aio:
            live = _Live()

        self.aio = _Aio()


def test_voice_session_reconnects_when_gemini_goes_away(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from golden_hour_saathi.voice.live_gateway import LiveVoiceGateway

    fake = _FakeLiveClient()
    monkeypatch.setattr(LiveVoiceGateway, "_build_live_client", lambda self: fake)
    app = create_app(db_path=tmp_path / "resume.db", seed=True)
    with TestClient(app) as client, client.websocket_connect("/ws/voice/bystander/CASE-R") as ws:
        first = ws.receive_json()
        assert first["type"] == "session_ready" and first["resumed"] is False
        assert ws.receive_json()["type"] == "session_reconnecting"
        again = ws.receive_json()
        assert again["type"] == "session_ready" and again["resumed"] is True
        ws.send_json({"type": "user_text", "text": "Still there?"})
        assert ws.receive_json()["speaker"] == "user"
    # The second connection carried on the same conversation, and the line reached it.
    assert fake.handles == [None, "h1"]
    assert fake.sessions[1].sent == ["Still there?"]


def test_only_a_submitted_claim_can_be_settled(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "settle.db", seed=True)
    with TestClient(app) as client:
        assert client.post("/api/cases/CASE-TX-0098/demo/settle-claim").status_code == 409


def test_a_reply_after_an_interruption_is_a_new_bubble(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from google.genai import types

    from golden_hour_saathi.voice.live_gateway import LiveVoiceGateway

    def said(text: str) -> types.LiveServerMessage:
        return types.LiveServerMessage(
            server_content=types.LiveServerContent(output_transcription=types.Transcription(text=text))
        )

    fake = _FakeLiveClient()
    fake.sessions[0] = _FakeLiveSession(
        [said("Read-back: say haan"), types.LiveServerMessage(server_content=types.LiveServerContent(interrupted=True)),
         said("Recorded.")],
        then_wait=True,
    )
    monkeypatch.setattr(LiveVoiceGateway, "_build_live_client", lambda self: fake)
    app = create_app(db_path=tmp_path / "int.db", seed=True)
    with TestClient(app) as client, client.websocket_connect("/ws/voice/police_caller/CASE-I") as ws:
        assert ws.receive_json()["type"] == "session_ready"
        first = ws.receive_json()
        assert ws.receive_json()["type"] == "interrupted"
        second = ws.receive_json()
        assert first["speaker"] == second["speaker"] == "agent"
        assert first["turn_id"] != second["turn_id"]


def test_admit_endpoint_and_full_claim_settlement(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "admit.db", seed=True)
    with TestClient(app) as client:
        created = client.post("/api/cases", json={"district": "Lucknow", "crash_location": "NH-44 Km 22"})
        assert created.status_code == 200
        cid = created.json()["case"]["case_id"]

        admitted = client.post(f"/api/cases/{cid}/admit")
        assert admitted.status_code == 200
        assert admitted.json()["case"]["treatment"]["admitted_at"] is not None
        assert admitted.json()["case"]["stage"] == "in_hospital_60m"

        # Register PM-RAHAT + confirm
        client.post(f"/api/cases/{cid}/turn", json={"role": "desk_copilot", "text": "Patient Asha age 29 NH-44"})
        client.post(f"/api/cases/{cid}/turn", json={"role": "desk_copilot", "text": "Haan"})

        # Police accepts + confirms
        client.post(f"/api/cases/{cid}/turn", json={"role": "police_caller", "text": "Verified, accept kar do"})
        client.post(f"/api/cases/{cid}/turn", json={"role": "police_caller", "text": "Haan"})

        # Generate dummy discharge & summary via demo endpoint
        dummy = client.post(f"/api/cases/{cid}/demo/dummy-discharge")
        assert dummy.status_code == 200
        d_json = dummy.json()["case"]
        assert d_json["treatment"]["discharge_ready"] is True
        assert d_json["treatment"]["discharge_summary_text"]
        assert len(d_json["treatment"]["final_bill_items"]) >= 4
        assert d_json["claim"]["itemized_bills_attached"] is True
        assert d_json["claim"]["discharge_summary_attached"] is True

        # Discharge & final bill + confirm (explicit amount)
        client.post(f"/api/cases/{cid}/turn", json={"role": "desk_copilot", "text": "Finalize discharge and bill for 52000"})
        client.post(f"/api/cases/{cid}/turn", json={"role": "desk_copilot", "text": "Haan"})

        # Submit claim + confirm + SHA settle
        client.post(f"/api/cases/{cid}/turn", json={"role": "claim_billing", "text": "Check and submit claim"})
        client.post(f"/api/cases/{cid}/turn", json={"role": "claim_billing", "text": "Haan"})
        settled = client.post(f"/api/cases/{cid}/demo/settle-claim")
        assert settled.status_code == 200
        assert settled.json()["case"]["claim"]["status"] == "settled"
        assert settled.json()["case"]["stage"] == "claim_settled"


def test_live_gateway_blocks_same_turn_self_confirmation_and_allows_next_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from google.genai import types

    from golden_hour_saathi.voice.live_gateway import LiveVoiceGateway

    fake = _FakeLiveClient()
    fake.sessions[0] = _FakeLiveSession(
        [
            # 1) Same batch: register_patient_on_tms + confirm_pending_action -> second must be blocked
            types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(
                    function_calls=[
                        types.FunctionCall(
                            id="fc-1",
                            name="register_patient_on_tms",
                            args={"patient_name": "Ramesh", "age": 35, "family_language": "hindi"},
                        ),
                        types.FunctionCall(
                            id="fc-2",
                            name="confirm_pending_action",
                            args={},
                        ),
                    ]
                )
            ),
            # 2) Same turn before any readback/turn_complete or user speech -> still blocked
            types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(
                    function_calls=[
                        types.FunctionCall(
                            id="fc-3",
                            name="confirm_pending_action",
                            args={},
                        )
                    ]
                )
            ),
            # 3) Model reads back and finishes its turn, then next turn confirms
            types.LiveServerMessage(
                server_content=types.LiveServerContent(
                    output_transcription=types.Transcription(text="Read-back: say haan"),
                    turn_complete=True,
                )
            ),
            types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(
                    function_calls=[
                        types.FunctionCall(
                            id="fc-4",
                            name="confirm_pending_action",
                            args={},
                        )
                    ]
                )
            ),
        ],
        then_wait=True,
    )
    monkeypatch.setattr(LiveVoiceGateway, "_build_live_client", lambda self: fake)
    app = create_app(db_path=tmp_path / "selfconfirm.db", seed=True)
    with TestClient(app) as client, client.websocket_connect("/ws/voice/desk_copilot/CASE-SELF-1") as ws:
        assert ws.receive_json()["type"] == "session_ready"

        # fc-1: awaiting_confirmation -> tool_call, pending_confirmation, case_updated
        tc1 = ws.receive_json()
        assert tc1["type"] == "tool_call" and tc1["name"] == "register_patient_on_tms"
        assert tc1["status"] == "awaiting_confirmation"
        pending = ws.receive_json()
        assert pending["type"] == "pending_confirmation"
        snap1 = ws.receive_json()
        assert snap1["type"] == "case_updated"
        assert snap1["case"]["treatment"]["pm_rahat_tx_id"] is None

        # fc-2 (same batch): blocked with not_allowed, NO action_confirmed
        tc2 = ws.receive_json()
        assert tc2["type"] == "tool_call" and tc2["name"] == "confirm_pending_action"
        assert tc2["status"] == "not_allowed"
        snap2 = ws.receive_json()
        assert snap2["type"] == "case_updated"
        assert snap2["case"]["treatment"]["pm_rahat_tx_id"] is None

        # fc-3 (same turn before readback/turn_complete): still blocked
        tc3 = ws.receive_json()
        assert tc3["type"] == "tool_call" and tc3["name"] == "confirm_pending_action"
        assert tc3["status"] == "not_allowed"
        snap3 = ws.receive_json()
        assert snap3["type"] == "case_updated"
        assert snap3["case"]["treatment"]["pm_rahat_tx_id"] is None

        # Model speaks readback and completes turn
        tx_readback = ws.receive_json()
        assert tx_readback["type"] == "transcript" and tx_readback["speaker"] == "agent"

        # fc-4 (after readback + turn_complete): allowed and executed
        tc4 = ws.receive_json()
        assert tc4["type"] == "tool_call" and tc4["name"] == "confirm_pending_action"
        assert tc4["status"] == "executed"
        confirmed = ws.receive_json()
        assert confirmed["type"] == "action_confirmed"
        assert confirmed["result"]["tx_id"].startswith("TX-")
        handoff = ws.receive_json()
        assert handoff["type"] == "a2a_handoff"
        snap4 = ws.receive_json()
        assert snap4["type"] == "case_updated"
        assert snap4["case"]["treatment"]["pm_rahat_tx_id"].startswith("TX-")

    assert [r["response"]["result"]["status"] for r in fake.sessions[0].tool_responses] == [
        "awaiting_confirmation",
        "not_allowed",
        "not_allowed",
        "executed",
    ]


def test_live_gateway_empty_turn_complete_does_not_bypass_self_confirm_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from google.genai import types

    from golden_hour_saathi.voice.live_gateway import LiveVoiceGateway

    fake = _FakeLiveClient()
    fake.sessions[0] = _FakeLiveSession(
        [
            types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(
                    function_calls=[
                        types.FunctionCall(
                            id="fc-1",
                            name="call_112_with_caller",
                            args={"location_query": "NH-44 Km 18", "what_happened": "bike crash"},
                        )
                    ]
                )
            ),
            # Empty turn_complete (no model audio or output_transcription) must NOT unlock self-confirmation
            types.LiveServerMessage(server_content=types.LiveServerContent(turn_complete=True)),
            types.LiveServerMessage(
                tool_call=types.LiveServerToolCall(
                    function_calls=[types.FunctionCall(id="fc-2", name="confirm_pending_action", args={})]
                )
            ),
        ],
        then_wait=True,
    )
    monkeypatch.setattr(LiveVoiceGateway, "_build_live_client", lambda self: fake)
    app = create_app(db_path=tmp_path / "emptyturn.db", seed=True)
    with TestClient(app) as client, client.websocket_connect("/ws/voice/bystander/CASE-EMPTY-1") as ws:
        assert ws.receive_json()["type"] == "session_ready"
        assert ws.receive_json()["status"] == "awaiting_confirmation"
        assert ws.receive_json()["type"] == "pending_confirmation"
        assert ws.receive_json()["type"] == "case_updated"
        blocked = ws.receive_json()
        assert blocked["type"] == "tool_call" and blocked["name"] == "confirm_pending_action"
        assert blocked["status"] == "not_allowed"
        snap = ws.receive_json()
        assert snap["case"]["emergency_112_connected"] is False
