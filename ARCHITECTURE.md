# Golden Hour Saathi — Project Structure & Developer/Agent Guide

This document maps the codebase layout, key modules, invariants, and exact test/build commands so any developer or coding agent can safely update and verify **Golden Hour Saathi**.

## 1. Directory Layout

```text
golden-hour-saathi/
├── pyproject.toml                       # Python >=3.12 deps (google-adk, google-genai, fastapi, aiosqlite, pytest, ruff)
├── Dockerfile                           # Multi-stage Cloud Run build (Node 24 PWA + Python 3.13 uvicorn)
├── README.md                            # Quickstart & Cloud Run deploy notes
├── ARCHITECTURE.md                      # This guide
├── Golden_Hour_Saathi_Form_Answers.txt  # Hackathon submission answers
├── Golden_Hour_Saathi_Idea_Submission.pdf
│
├── src/
│   ├── with_google_gemini/              # Original starter package stub
│   │   └── __init__.py
│   └── golden_hour_saathi/              # Main application package
│       ├── __init__.py
│       ├── cli.py                       # Entrypoint (`uv run python -m golden_hour_saathi.cli`, default port 8080)
│       ├── config.py                    # Settings (AI_MODE=auto|vertex|gemini_api|mock, GCP project, SQLite path)
│       │
│       ├── domain/                      # PURE DETERMINISTIC LOGIC (No LLM calls, no I/O)
│       │   ├── models.py                # Pydantic schemas: AccidentCase, PatientInfo, PoliceRecord, TreatmentLedger, ClaimPack, AuditEvent, PendingAction
│       │   ├── rules.py                 # Code-computed limits & clocks: 60m golden hour, 24/48h eDAR, ₹1.5L/7d cap, 10d SHA, ₹2L/₹50k hit-and-run, ₹25k Good Samaritan
│       │   └── state_machine.py         # 5-stage funnel transitions & District/Station bottleneck aggregation
│       │
│       ├── kb/                          # Grounded policy & medical corpus (every answer carries citations)
│       │   ├── corpus/guidelines.json   # PM-RAHAT, Good Samaritan MV Act §134A, TMS/eDAR, SHA, Hit-and-Run/MACT, non-diagnostic First Aid
│       │   └── retriever.py             # Keyword + token KnowledgeRetriever
│       │
│       ├── integrations/                # External & mocked government APIs
│       │   ├── tms_mock.py              # Mock PM-RAHAT TMS 2.0 (issues TX-XXXX, tracks spend)
│       │   ├── edar_mock.py             # Mock MoRTH eDAR (issues EDAR-*, records spoken police confirmation)
│       │   ├── sha_mock.py              # Mock SHA/GIC claim eligibility checker & 10-day settlement
│       │   ├── maps.py                  # Google Maps Places API adapter + curated PM-RAHAT hospital fallback
│       │   └── notify.py                # Multilingual "no deposit" notices (ta, hi, hi-en, bho, en) + hospital pre-alerts
│       │
│       ├── storage/                     # Persistence abstraction (SQLite default, Firestore-ready interface)
│       │   ├── repository.py            # CaseRepository ABC & VoiceTurnMetric model
│       │   ├── sqlite_store.py          # SQLiteCaseRepository (`data/golden_hour_saathi.db`)
│       │   └── seed.py                  # Realistic Lucknow district seed (incl. CASE-TX-0098 & Station 14 near-timeout cases)
│       │
│       ├── agents/                      # 4 ADK role agents + A2A handoffs + safety gates + Staff Copilot
│       │   ├── a2a.py                   # AgentCard registry & A2AHandoffEnvelope builder
│       │   ├── tools.py                 # CaseToolkit: read tools + read-back confirmation gate (`PendingAction`) for all mutations
│       │   ├── role_agents.py           # 4 google.adk.agents.LlmAgent instances + root coordinator
│       │   ├── orchestrator.py          # AgentOrchestrator: dual mode (live ADK Runner or deterministic multilingual fallback)
│       │   └── staff_copilot.py         # District/Hospital Staff Copilot Q&A with live case checks & citations
│       │
│       ├── voice/                       # Gemini Live API voice gateway & telemetry
│       │   ├── live_gateway.py          # Bidirectional WS handler (google-genai LiveConnectConfig AUDIO + barge-in + simulator fallback)
│       │   └── metrics.py               # p50/p95 latency, <1s rate, cost-per-case INR vs rupees secured ROI
│       │
│       └── api/                         # FastAPI HTTP + WebSocket server
│           ├── schemas.py               # Request/response models (CaseDetailResponse, DashboardOverviewResponse, etc.)
│           └── main.py                  # `create_app()` factory, REST routes, `/ws/voice/{role}/{case_id}`, `/ws/dashboard`, mounts `frontend/dist`
│
├── frontend/                            # React 19 + TypeScript + Vite PWA
│   ├── package.json                     # Uses `rollup@npm:@rollup/wasm-node` (Windows Application Control safe)
│   ├── vite.config.ts                   # Dev proxy `/api` and `/ws` -> `127.0.0.1:8080`
│   ├── public/manifest.webmanifest
│   └── src/
│       ├── types.ts                     # Mirrors backend API schemas
│       ├── api.ts                       # Typed REST client
│       ├── audio/useVoiceSession.ts     # WebSocket voice hook (16kHz PCM capture, 24kHz playback, barge-in cancel)
│       ├── screens/
│       │   ├── BystanderScreen.tsx      # Screen 1: Crash-site voice line, 112 & nearest hospital, Good Samaritan rights
│       │   ├── DeskCopilotScreen.tsx    # Screen 2: Desk/Police/Claim copilot, read-back banner, ₹1.5L/Day-7 meter, audit log
│       │   └── DashboardScreen.tsx      # Screen 3: 5-stage funnel, bottleneck alerts, Staff Copilot Q&A, telemetry
│       ├── App.tsx                      # Tab shell + `/ws/dashboard` subscription
│       └── styles.css
│
├── tests/                               # Pytest unit, integration, API & WebSocket tests
│   ├── test_rules.py
│   ├── test_state_machine.py
│   ├── test_kb.py
│   ├── test_integrations_and_storage.py
│   ├── test_agents_and_tools.py
│   └── test_api_and_ws.py
│
└── eval/                                # Multi-language voice-agent evaluation suite
    ├── scenarios.json                   # Hindi, Tamil, Hinglish scenarios + barge-in + hit-and-run
    └── run_eval.py                      # Reports step completion %, p50/p95 latency, cost/case, rupees secured
```

---

## 2. Core Invariants (Preserve When Editing)

1. **Deterministic Money & Clocks**: All financial caps (`₹1,50,000`), durations (`60 min`, `24/48 h`, `7 days`, `10 days`), hit-and-run payouts (`₹2,00,000` / `₹50,000`), and Good Samaritan rewards (`₹25,000`) live in `src/golden_hour_saathi/domain/rules.py`. Never move arithmetic into LLM prompts.
2. **Read-Back Confirmation Gate**: Every state-mutating action in `agents/tools.py` (`open_pm_rahat_and_edar`, `record_police_confirmation`, `submit_sha_claim`, `file_good_samaritan_reward`) must create a `PendingAction` when `confirm_immediately=False` and execute only after `confirm_pending_action()` or affirmative confirmation (`is_affirmative_confirmation`).
3. **Medical & Policy Citations**: Bystander first aid (`kb/corpus/guidelines.json`) must remain strictly non-diagnostic alongside `112`. Policy/scheme responses should attach citations from `KnowledgeRetriever`.
4. **Offline-Safe Dual Mode**: `Settings.resolved_ai_mode()` defaults to `"mock"` when no `GEMINI_API_KEY` or Vertex ADC/service-account credentials exist so tests, CI, and local demos always work without cloud keys.

---

## 3. Common Extension Points

- **Add a new scheme rule or first-aid protocol**: Add an entry to `src/golden_hour_saathi/kb/corpus/guidelines.json` (with `citation` and `keywords`) and test in `tests/test_kb.py`.
- **Add a new deterministic check**: Add pure functions in `src/golden_hour_saathi/domain/rules.py`, expose them via `CaseDetailResponse` in `api/schemas.py` and `api/main.py`, and add unit tests in `tests/test_rules.py`.
- **Swap SQLite for Firestore / Cloud SQL**: Implement `CaseRepository` from `src/golden_hour_saathi/storage/repository.py` and wire it in `api/main.py` based on `settings.storage_backend`.
- **Swap Mock TMS 2.0 / eDAR / SHA for Real APIs**: Keep method signatures on `MockTMSClient`, `MockEDARClient`, and `MockSHAClient` in `src/golden_hour_saathi/integrations/`.
- **Add a new eval scenario**: Append a scenario to `eval/scenarios.json` and run `uv run python eval/run_eval.py`.

---

## 4. Verification & Run Commands

> **Windows Environment Notes:**
> - Invoke Python tools via `uv run python -m ...` (direct `.venv\Scripts\pytest.exe` may be blocked by Windows Application Control).
> - Invoke npm via `cmd /c ...` if PowerShell execution policy blocks `npm.ps1`.
> - Keep `rollup@npm:@rollup/wasm-node` in `frontend/` so Vite builds without native `.node` binaries.
> - Default server port is **`8080`** (override with `$env:PORT`) to avoid conflicting with local proxy services on port `8000`.

### Backend tests, lint, and evals
```powershell
uv run python -m pytest -v
uv run python -m ruff check src tests eval
uv run python eval/run_eval.py
```

### Frontend typecheck & production build
```powershell
cd frontend
cmd /c "npx tsc --noEmit && npm run build"
```

### Run locally (serves API + WebSockets + built PWA on port 8080)
```powershell
uv run python -m golden_hour_saathi.cli
```
Then open `http://127.0.0.1:8080`.
