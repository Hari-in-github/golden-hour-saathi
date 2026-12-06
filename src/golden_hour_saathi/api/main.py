from __future__ import annotations

import contextlib
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from golden_hour_saathi.agents import (
    AgentOrchestrator,
    AgentTurnResult,
    StaffCopilot,
    StaffCopilotResponse,
    get_agent_registry,
)
from golden_hour_saathi.api.schemas import (
    AdvanceClockRequest,
    AgentTurnRequest,
    CaseDetailResponse,
    ConfirmActionRequest,
    CreateCaseRequest,
    DashboardOverviewResponse,
    StaffCopilotRequest,
)
from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import (
    AccidentCase,
    AuditEvent,
    FunnelStage,
    PatientInfo,
    RoleAgent,
    utc_now,
)
from golden_hour_saathi.domain.rules import (
    compute_claim_eligibility,
    compute_compensation_options,
    compute_golden_hour_status,
    compute_good_samaritan_eligibility,
    compute_police_clock,
    compute_sha_clock,
    compute_treatment_coverage,
    derive_police_status,
)
from golden_hour_saathi.domain.state_machine import advance_funnel_stage, compute_district_funnel
from golden_hour_saathi.kb import get_retriever
from golden_hour_saathi.storage import SQLiteCaseRepository
from golden_hour_saathi.storage.seed import build_seed_cases
from golden_hour_saathi.voice import LiveVoiceGateway, compute_telemetry_summary


class DashboardBroadcaster:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast(self, payload: dict) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(payload)
            except (WebSocketDisconnect, RuntimeError, OSError):
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


def _build_case_detail(case: AccidentCase) -> CaseDetailResponse:
    now = utc_now()
    return CaseDetailResponse(
        case=case,
        golden_hour=compute_golden_hour_status(case.crash_time, case.treatment.admitted_at, now),
        police_clock=compute_police_clock(
            case.police.edar_sent_at,
            case.police.confirmation_window_hours,
            case.police.confirmed_at,
            now,
        ),
        police_status=derive_police_status(case, now),
        treatment_coverage=compute_treatment_coverage(
            case.treatment.spend_inr,
            case.treatment.admitted_at,
            now,
            case.patient.has_pmjay,
            case.patient.has_private_insurance,
        ),
        sha_clock=compute_sha_clock(case.claim.submitted_at, case.claim.settled_at, now),
        claim_eligibility=compute_claim_eligibility(case),
        compensation_routes=compute_compensation_options(case.patient.is_hit_and_run),
        good_samaritan_eligibility=compute_good_samaritan_eligibility(
            bool(case.good_samaritan.hospital_certificate_id),
            bool(case.good_samaritan.police_certificate_id),
        ),
    )


def create_app(db_path: Path | str | None = None, seed: bool = True) -> FastAPI:
    settings = get_settings()
    repo = SQLiteCaseRepository(db_path or settings.sqlite_path)
    orchestrator = AgentOrchestrator(repo)
    copilot = StaffCopilot(repo)
    broadcaster = DashboardBroadcaster()

    async def _build_overview(district: str | None = None) -> DashboardOverviewResponse:
        cases = await repo.list_cases(district=district)
        metrics = await repo.list_voice_metrics()
        funnel = compute_district_funnel(cases, district=district)
        telemetry = compute_telemetry_summary(metrics, cases, settings.live_audio_cost_per_min_inr)
        summaries = [
            {
                "case_id": c.case_id,
                "patient_name": c.patient.name,
                "stage": c.stage.value,
                "tx_id": c.treatment.pm_rahat_tx_id,
                "station": c.police.station_name,
                "police_clock": compute_police_clock(
                    c.police.edar_sent_at,
                    c.police.confirmation_window_hours,
                    c.police.confirmed_at,
                ).model_dump(mode="json"),
                "spend_inr": c.treatment.spend_inr,
                "claim_status": c.claim.status,
            }
            for c in cases
        ]
        return DashboardOverviewResponse(funnel=funnel, telemetry=telemetry, recent_cases=summaries)

    async def _notify_dashboard(case_id: str) -> None:
        overview = await _build_overview()
        await broadcaster.broadcast(
            {
                "type": "dashboard_update",
                "updated_case_id": case_id,
                "overview": overview.model_dump(mode="json"),
            }
        )

    voice_gateway = LiveVoiceGateway(repo, orchestrator, on_case_updated=_notify_dashboard)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await repo.init()
        if seed:
            await repo.seed_if_empty()
        yield

    application = FastAPI(title="Golden Hour Saathi API", version="0.1.0", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "app": settings.app_name,
            "ai_mode": settings.resolved_ai_mode(),
            "live_model": settings.live_model,
            "flash_model": settings.flash_model,
        }

    @application.get("/api/agents")
    async def list_agents() -> dict:
        return {"agents": [a.model_dump(mode="json") for a in get_agent_registry()]}

    @application.get("/api/cases", response_model=list[AccidentCase])
    async def list_cases(district: str | None = None) -> list[AccidentCase]:
        return await repo.list_cases(district=district)

    @application.post("/api/cases", response_model=CaseDetailResponse)
    async def create_case(req: CreateCaseRequest) -> CaseDetailResponse:
        cid = req.case_id or f"CASE-{uuid.uuid4().hex[:6].upper()}"
        case = AccidentCase(
            case_id=cid,
            district=req.district,
            caller_language=req.caller_language,
            patient=PatientInfo(
                name=req.patient_name,
                crash_location=req.crash_location,
                is_hit_and_run=req.is_hit_and_run,
                family_language=req.family_language,
            ),
        )
        await repo.save_case(case)
        await _notify_dashboard(cid)
        return _build_case_detail(case)

    @application.get("/api/cases/{case_id}", response_model=CaseDetailResponse)
    async def get_case(case_id: str) -> CaseDetailResponse:
        case = await repo.get_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        return _build_case_detail(case)

    @application.post("/api/cases/{case_id}/turn", response_model=AgentTurnResult)
    async def run_agent_turn(case_id: str, req: AgentTurnRequest) -> AgentTurnResult:
        res = await orchestrator.handle_turn(
            role=req.role,
            case_id=case_id,
            user_text=req.text,
            language=req.language,
        )
        await _notify_dashboard(case_id)
        return res

    @application.post("/api/cases/{case_id}/confirm")
    async def confirm_action(case_id: str, req: ConfirmActionRequest) -> dict:
        res = await orchestrator.toolkit.confirm_pending_action(case_id, req.action_id)
        await _notify_dashboard(case_id)
        return res

    @application.post("/api/cases/{case_id}/admit", response_model=CaseDetailResponse)
    async def mark_admitted(case_id: str) -> CaseDetailResponse:
        case = await repo.get_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        await orchestrator.toolkit.mark_hospital_admitted(case_id)
        await _notify_dashboard(case_id)
        updated = await repo.get_case(case_id) or case
        return _build_case_detail(updated)

    @application.post("/api/cases/{case_id}/advance-clock", response_model=CaseDetailResponse)
    async def advance_clock(case_id: str, req: AdvanceClockRequest) -> CaseDetailResponse:
        case = await repo.get_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        now = utc_now()
        if req.police_hours_elapsed is not None:
            new_sent = now - timedelta(hours=req.police_hours_elapsed)
            # Time passes for the whole case, not only the police request: charges and registration move with it,
            # so what was given before the police deadline stays before it.
            shift = (case.police.edar_sent_at or now) - new_sent
            case.police.edar_sent_at = new_sent
            if case.treatment.registered_at is not None:
                case.treatment.registered_at -= shift
            for entry in case.treatment.spend_entries:
                entry.at -= shift
        if req.treatment_days_elapsed is not None:
            case.treatment.admitted_at = now - timedelta(days=req.treatment_days_elapsed)
        if req.add_spend_inr > 0:
            orchestrator.toolkit.tms.add_spend(case, req.add_spend_inr, "demo: spend added")
        await repo.save_case(case)
        await _notify_dashboard(case_id)
        return _build_case_detail(case)

    @application.post("/api/cases/{case_id}/demo/dummy-discharge", response_model=CaseDetailResponse)
    async def generate_dummy_discharge(case_id: str) -> CaseDetailResponse:
        """Demo helper: generate a randomized clinical discharge summary and itemized final bill."""
        case = await repo.get_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        await orchestrator.toolkit.generate_dummy_discharge(case_id)
        await _notify_dashboard(case_id)
        updated = await repo.get_case(case_id) or case
        return _build_case_detail(updated)

    @application.post("/api/cases/{case_id}/demo/settle-claim", response_model=CaseDetailResponse)
    async def settle_claim(case_id: str) -> CaseDetailResponse:
        """Demo control: the State Health Agency's own decision, which no agent makes."""
        case = await repo.get_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
        if case.claim.status != "submitted":
            raise HTTPException(status_code=409, detail="Only a claim submitted on TMS 2.0 can be settled")
        case.claim.status = "settled"
        case.claim.settled_at = utc_now()
        advance_funnel_stage(case, FunnelStage.CLAIM_SETTLED)
        case.audit_log.append(
            AuditEvent(
                event_id=f"EVT-{uuid.uuid4().hex[:8].upper()}",
                case_id=case.case_id,
                actor_role=RoleAgent.SYSTEM,
                action="claim_settled_by_sha",
                detail=f"State Health Agency settled claim {case.claim.claim_id} (simulated).",
            )
        )
        await repo.save_case(case)
        await _notify_dashboard(case_id)
        return _build_case_detail(case)

    @application.post("/api/demo/reset-cases")
    async def reset_demo_cases() -> dict[str, int]:
        """Put the sample cases back as seeded, with times counted from now. Cases created in the
        app and live voice measurements are kept."""
        seeds = build_seed_cases()
        for c in seeds:
            await repo.save_case(c)
            await _notify_dashboard(c.case_id)
        return {"reset": len(seeds)}

    @application.get("/api/dashboard/funnel", response_model=DashboardOverviewResponse)
    async def dashboard_funnel(district: str | None = None) -> DashboardOverviewResponse:
        return await _build_overview(district=district)

    @application.post("/api/copilot/ask", response_model=StaffCopilotResponse)
    async def copilot_ask(req: StaffCopilotRequest) -> StaffCopilotResponse:
        return await copilot.answer_question(req.question, district=req.district)

    @application.get("/api/kb/search")
    async def kb_search(q: str, category: str | None = None) -> dict:
        hits = get_retriever().search(q, category=category, top_k=4)
        return {"hits": [h.model_dump(mode="json") for h in hits]}

    @application.websocket("/ws/voice/{role}/{case_id}")
    async def ws_voice(websocket: WebSocket, role: RoleAgent, case_id: str) -> None:
        await voice_gateway.handle_websocket(websocket, role, case_id)

    @application.websocket("/ws/dashboard")
    async def ws_dashboard(websocket: WebSocket) -> None:
        await broadcaster.connect(websocket)
        try:
            overview = await _build_overview()
            await websocket.send_json(
                {
                    "type": "dashboard_snapshot",
                    "overview": overview.model_dump(mode="json"),
                }
            )
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            broadcaster.disconnect(websocket)

    dist_dir = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if dist_dir.exists():
        application.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="pwa")

    return application


app = create_app()
