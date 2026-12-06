# To Be Done — Workflow & Architecture Faults

Tracked faults across the **Bystander → Hospital → Police → Claim** flow, safety gates, and voice/UI session handling.

---

## 1. Bystander (`bystander`) → Hospital (`desk_copilot`)

- [x] **Persist bystander injury description on `PatientInfo`**
  - **Resolved:** `_execute_call_112` now persists `injury_summary`, `bystander_name`, and `bystander_phone`.

- [x] **Wire `mark_hospital_admitted` into the workflow so `IN_HOSPITAL_GOLDEN_HOUR` is reachable**
  - **Resolved:** Exposed in `CaseToolkit`, `build_live_tools`, `build_adk_agents`, `POST /api/cases/{case_id}/admit`, and `"Mark patient arrived"` in `CaseStatusPanel`.

- [x] **Capture Good Samaritan identity & validate the 60-minute condition**
  - **Resolved:** `bystander_name`/`bystander_phone` captured on 112 call; `check_good_samaritan_reward` checks `admitted_at` vs `crash_time` and `orchestrator.py` no longer hardcodes `"Arjun Verma"`.

---

## 2. Hospital (`desk_copilot`) → Police (`police_caller`)

- [x] **Expose real treatment spend & discharge updates (while preserving `initial_spend_inr=18_400` default for initial package)**
  - **Resolved:** Added `add_treatment_spend` and `finalize_discharge_and_bill` tools, ADK/live bindings, and UI prompts/status display. Discharge records the final bill and only the documents staff say are attached; no agent can generate discharge papers (the sample papers are a demo button).

- [x] **Guard `register_patient_on_tms` against duplicate registration**
  - **Resolved:** `request_or_execute_open_pm_rahat_and_edar` returns `already_registered` when `pm_rahat_tx_id` is already set.

- [x] **Fix ADK text-mode `tool_open_pm_rahat` signature mismatch**
  - **Resolved:** `tool_open_pm_rahat` now accepts optional `patient_name`, `age_is_estimate`, `gender`, `life_threatening`, and `life_threatening_declared_by`.

- [x] **Provide `check_police_clock` to `DESK_COPILOT`**
  - **Resolved:** Bound in both `build_live_tools` and `build_adk_agents` for `DESK_COPILOT`.

---

## 3. Police (`police_caller`) → Transfer, Rejection & Timeout

- [x] **Handle district `transfer` without dead-ending the case or keeping false bottleneck alerts**
  - **Resolved:** a transfer moves the request to the receiving district's police (district, station, officer), where it waits on the same window and counts in that district's bottleneck alerts until their officer decides; `rejected` is excluded.

- [x] **Allow eligible pre-timeout / pre-decision stabilization claims on `timed_out` and `rejected` cases**
  - **Resolved:** charges are recorded with their time (`spend_entries`); after a timeout only treatment given before the police deadline is claimed, after a rejection of a life-threatening case only what came before the decision (`claimable_amount`), and both go to authorised financial review.

---

## 4. Claim & Family (`claim_billing`, `family_support`)

- [x] **Validate full claim eligibility before the read-back confirmation gate**
  - **Resolved:** `confirm_pending_action` validates and keeps `target.confirmed = False` on `needs_information`/`not_allowed`/`error`; `_execute_submit_claim` catches `ValueError` cleanly.

- [x] **Expose `get_family_compensation_guidance` to the `FAMILY_SUPPORT` live voice agent**
  - **Resolved:** Split `claim_family` into `CLAIM_BILLING` and `FAMILY_SUPPORT` and bound `get_family_compensation_guidance` to `FAMILY_SUPPORT` live tools. The Rah-Veer helper is recorded by the hospital desk (with consent, never a made-up name); the police certify only a recorded helper.

---

## 5. Confirmation Gate (`PendingAction`) Safety Bugs

- [x] **Scope `confirm_pending_action` to `actor_role` and support cancellation/replacement**
  - **Resolved:** `confirm_pending_action` accepts `actor_role`, `_replace_pending` supersedes unconfirmed actions of the same role/tool, and `live_gateway.py` / `orchestrator.py` pass `role`.

- [x] **Stop over-eager affirmative regex interception in `AgentOrchestrator.handle_turn`**
  - **Resolved:** `_is_pure_confirmation` ignores utterances containing correction/question markers (`but`, `par`, `lekin`, `?`, etc.).

- [x] **Prevent same-turn self-confirmation in Gemini Live tool execution**
  - **Resolved:** `LiveVoiceGateway._pump_live_session` tracks `pending_created_this_turn` (and `model_spoke_since_pending`) across `run_tool`, blocking `confirm_pending_action` with `not_allowed` in the same batch or before the read-back completes / the user responds; covered in `tests/test_api_and_ws.py`.

---

## 6. Concurrency, Persistence & Frontend Audio/UI Faults

- [x] **Serialize `SQLiteCaseRepository` mutations and enable WAL**
  - **Resolved:** Added `asyncio.Lock`, `timeout=10.0`, and `PRAGMA journal_mode=WAL` in `sqlite_store.py`.

- [x] **Separate mic (16 kHz) and playback (24 kHz) `AudioContext` instances**
  - **Resolved:** Split `micCtxRef` and `playbackCtxRef` in `frontend/src/audio/useVoiceSession.ts` with proper cleanup on stop/unmount.

- [x] **Disable or warn on text inputs/chips when voice WebSocket is in `error` state**
  - **Resolved:** `BystanderScreen.tsx` and `DeskCopilotScreen.tsx` disable inputs/chips and show an unavailable placeholder when `mode === "error"`.

- [x] **Complete ADK text-turn metadata (`citations`, `tool_events`, `handoff`) and remove unused `genai.Client`**
  - **Resolved:** `AgentOrchestrator._run_adk_turn` / `handle_turn` now extracts citations, tool events, and A2A handoffs from newly recorded audit events.

- [x] **Preserve transcripts across tab switches**
  - **Resolved:** Added `TranscriptCacheProvider` (keyed by `${caseId}::${role}`) in `frontend/src/audio/useVoiceSession.ts` and wrapped `AppContent` in `frontend/src/App.tsx` (clearing cache on demo reset), preserving per-role/per-case transcripts and avoiding duplicate simulator/error banners across tab switches.
