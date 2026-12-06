# Golden Hour Saathi

Real-time voice agents for India's road-accident golden hour, built on the **Gemini Live API** and **Google ADK** for the **Build with Google Gemini** hackathon (PS 03: Customer & Frontline Voice Agents).

The multi-agent network carries every road-accident case from crash to free PM-RAHAT treatment (up to ₹1,50,000 for 7 days) to police confirmation to family compensation, in the caller's own language:

- **Bystander line**: non-diagnostic first aid from an approved protocol alongside `112`, Good Samaritan MV Act §134A protection & ₹25,000 award explained, nearest PM-RAHAT designated hospital found and pre-alerted.
- **Emergency-desk copilot**: hospital staff speak hands-free in Hinglish, Tamil, Hindi, or English; the agent reads back before acting, opens the PM-RAHAT case on mock TMS 2.0, sends the eDAR report to police, notifies the family "no deposit, treatment is free" in their language, tracks the ₹1.5 lakh / Day-7 limits deterministically in code, and hands off to the doctor.
- **Police caller**: tracks the 24/48 h eDAR confirmation window, calls the officer, records spoken confirmation, and escalates near-timeout cases to the District Collector.
- **Claim & family agent**: verifies bills/summaries/police confirmation against scheme rules, submits to mock SHA/GIC (10-day settlement tracker), guides hit-and-run (₹2,00,000 / ₹50,000) or MACT claims, and files ₹25,000 Good Samaritan awards.
- **Golden-Hour District Dashboard & Staff Copilot**: live 5-stage funnel, station timeout bottleneck alerts, natural-language Q&A with cited rules, and real-time latency & cost-per-case telemetry.

Government systems (`TMS 2.0`, `eDAR`, `SHA/GIC`) are **mocked** in this prototype.

## Run locally

Requires Python 3.12+ (3.13 recommended), [uv](https://docs.astral.sh/uv/), and Node.js 20+ (for frontend development).

### 1. Install dependencies & build the PWA

```powershell
uv sync
cd frontend
cmd /c "npm install --force rollup@npm:@rollup/wasm-node && npm run build"
cd ..
```

### 2. Start the backend (serves API + WebSockets + built PWA)

```powershell
uv run python -m golden_hour_saathi.cli
```

Open `http://127.0.0.1:8080` in your browser (override port with `$env:PORT = "8090"` if needed).

For live frontend hot-reload during development, run Vite in a second terminal:

```powershell
cd frontend
cmd /c npm run dev
```

### 3. Connect Gemini (required for the real voice agents)

The voice agents run on the **Gemini Live API** (`gemini-3.8-live`, Vertex AI, `us-central1`; verified on
project `gen-lang-client-0749070309`). Gemini calls the role's tools itself: opening the PM-RAHAT case,
sending eDAR, recording the police confirmation. Every change waits for a spoken "haan" (read-back first).

```powershell
# Option A: Application Default Credentials (preferred)
gcloud auth application-default login
# Option B: a service-account key kept OUTSIDE git
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\path	o\cred.json"
```

Without credentials the voice screens say **"Gemini unavailable"** in red; nothing is faked. For offline
rehearsal only, `$env:ALLOW_SIMULATOR = "true"` enables a scripted, rule-based simulator, shown as
**"SIMULATOR · not Gemini"**. Never record the demo in that mode.

Settings (environment variables or `.env`): `LIVE_MODEL`, `GOOGLE_CLOUD_LOCATION`, `END_OF_SPEECH_SILENCE_MS`
(default 500), `ALLOW_SIMULATOR` (default false).

Never commit service-account keys (`cred.json` and `.env*` are ignored by `.gitignore`).

## Verify & Evaluate

```powershell
uv run python -m pytest -v          # offline: never calls Gemini
uv run python -m ruff check src tests eval
uv run python eval/run_eval.py
```

Live end-to-end check with real speech (paid Gemini calls). Start the app with credentials, then:

```powershell
uv run python eval/live_e2e.py
```

Gemini speaks each scripted caller line (Hindi/Hinglish) and that audio is streamed into the bystander,
desk and police voice sessions. The script prints what each agent heard, said and did, the reply latency,
and checks the case state (112 + hospital alert, PM-RAHAT case, eDAR, Tamil no-deposit notice, police
confirmation). Agent replies are saved as WAV files in `eval/recordings/`.

**What is real and what is mocked:** Gemini Live voice, tool calling, the confirm-first gate, rules and
clocks are real. TMS 2.0, eDAR, SHA and the hospital list are mocks with the same shape as the real
systems. The agents are **not** registered in Gemini Enterprise: that needs a Gemini Enterprise Standard or
Plus app (a 30-day Plus trial exists); until then the agent cards say `registered_in_gemini_enterprise: false`.
Reply latency is measured from the end of the speaker's speech to the agent's first audio, including tool
calls.

## Cloud Run deployment

```bash
gcloud run deploy golden-hour-saathi   --source .   --region us-central1   --allow-unauthenticated   --timeout 3600 --session-affinity --min-instances 1
```

On Cloud Run the service account provides credentials (grant it the Vertex AI User role); no key file goes
into the image.

## Idea submission

- `Golden_Hour_Saathi_Idea_Submission.pdf`: the idea deck.
- `Golden_Hour_Saathi_Form_Answers.txt`: the submitted form answers.
