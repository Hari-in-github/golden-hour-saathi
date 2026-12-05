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

### 3. Optional: Enable live Vertex AI / Gemini Live API audio

By default (`AI_MODE=auto`), if no credentials are configured locally, Golden Hour Saathi runs in **Simulator + Deterministic ADK mode** so every workflow, WebSocket stream, read-back confirmation, and clock works offline.

To connect live **Gemini Live API** voice-to-voice and **ADK** models:

```powershell
# Option A: Vertex AI Application Default Credentials or Service Account
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\path\to\cred.json"
$env:GOOGLE_CLOUD_PROJECT = "gen-lang-client-0749070309"
$env:GOOGLE_CLOUD_LOCATION = "global"

# Option B: Gemini Developer API key
$env:GEMINI_API_KEY = "your-api-key"
```

Never commit service-account keys (`cred.json` and `.env*` are ignored by `.gitignore`).

## Verify & Evaluate

```powershell
uv run python -m pytest -v
uv run python -m ruff check src tests eval
uv run python eval/run_eval.py
```

## Cloud Run deployment

```bash
gcloud run deploy golden-hour-saathi \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated
```

## Idea submission

- `Golden_Hour_Saathi_Idea_Submission.pdf`: the idea deck.
- `Golden_Hour_Saathi_Form_Answers.txt`: the submitted form answers.
