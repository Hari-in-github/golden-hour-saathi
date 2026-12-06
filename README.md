# Golden Hour Saathi

Real-time voice agents for India's road-accident golden hour, built on the **Gemini Live API** and **Google ADK** for the **Build with Google Gemini** hackathon (PS 03: Customer & Frontline Voice Agents).

**Live demo:** https://golden-hour-saathi-238563157975.us-central1.run.app (Cloud Run, us-central1). Allow the
microphone and tap to speak, or type as the caller. Its first load after an idle spell takes a few seconds,
and sample cases return to their starting state when the service restarts.

The multi-agent network carries every road-accident case from crash to free PM-RAHAT treatment (up to ₹1,50,000 for 7 days) to police confirmation to family compensation, in the caller's own language:

- **Bystander line**: non-diagnostic first aid from an approved protocol, Good Samaritan MV Act §134A protection explained, and, after the caller's "haan", a joint call to `112` with the caller kept on the line while the nearest PM-RAHAT designated hospital is alerted.
- **Emergency-desk copilot**: hospital staff speak hands-free in Hinglish, Tamil, Hindi, or English; after a read-back and "haan" the agent registers the patient on TMS 2.0 (which forwards the police request to eDAR by itself), tells the family "no deposit, treatment is free" in their language, tracks the ₹1.5 lakh / Day-7 limits deterministically in code, and hands off to the doctor.
- **Officer's eDAR assistant**: works for the station officer signed in to eDAR. It reads out the request, answers questions about the case, and records the officer's own decision (accept, reject with a reason, or send to another district within 3 h) after the officer's "haan". It never suggests a decision; eDAR's own alerts to the District Collector and senior police are shown, not sent by hand.
- **Claim & family agent**: checks the claim against scheme rules; billing submits it on TMS 2.0 once the bills and discharge summary are attached, and only the State Health Agency settles it. It guides families on hit-and-run (₹2,00,000 / ₹50,000) or MACT claims, and, with the helper's consent, sends their details to the police for the District Magistrate's ₹25,000 Rah-Veer award.
- **Golden-Hour District Dashboard & Staff Copilot**: live 5-stage funnel, station timeout bottleneck alerts, natural-language Q&A with cited rules, and real-time latency & cost-per-case telemetry.

Government systems (`112`, `TMS 2.0`, `eDAR`, the State Health Agency) are **simulated** in this prototype, and
every simulated step is tagged with the system it stands in for. Each one waits for a "haan" from the person
who holds the authority: the caller, hospital staff, the officer, or billing.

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
project `gen-lang-client-0749070309`). Gemini calls the role's tools itself: the 112 joint call, the TMS
registration, the officer's decision, the claim. Every change waits for a spoken "haan" (read-back first).
A voice session reconnects by itself when Gemini closes it, keeping the conversation.

```powershell
# Option A: Application Default Credentials (preferred)
gcloud auth application-default login
# Option B: a service-account key kept OUTSIDE git
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\keys\cred.json"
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

Gemini speaks each scripted line (Hindi/Hinglish) and that audio is streamed into the bystander, desk and
police voice sessions. The script prints what each agent heard, said and did, the reply latency, and checks
the case state (112 joint call + hospital alert, TMS registration, eDAR request, Tamil no-deposit notice,
the officer's acceptance). Agent replies are saved as WAV files in `eval/recordings/`. Point it at the
deployed service with `$env:E2E_BASE = "https://golden-hour-saathi-238563157975.us-central1.run.app"`.

**What is real and what is mocked:** Gemini Live voice, tool calling, the confirm-first gate, rules and
clocks are real. 112, TMS 2.0, eDAR, the State Health Agency and the hospital list are simulated, with the
same steps and the same people deciding as in the real systems. The agents are **not** registered in Gemini Enterprise: that needs a Gemini Enterprise Standard or
Plus app (a 30-day Plus trial exists); until then the agent cards say `registered_in_gemini_enterprise: false`.
Reply latency is measured from the end of the speaker's speech to the agent's first audio, including tool
calls.

## Cloud Run deployment

Live at **https://golden-hour-saathi-238563157975.us-central1.run.app**, deployed from source:

```powershell
gcloud run deploy golden-hour-saathi --source . --project gen-lang-client-0749070309 --region us-central1 --service-account golden-hour-saathi@gen-lang-client-0749070309.iam.gserviceaccount.com --allow-unauthenticated --max-instances 1 --timeout 3600 --session-affinity --memory 1Gi --set-env-vars ENV=cloud,GOOGLE_CLOUD_PROJECT=gen-lang-client-0749070309,GOOGLE_CLOUD_LOCATION=us-central1
```

- The service runs as its own service account, `golden-hour-saathi`, which holds only the Vertex AI User role.
  No key file is uploaded or built into the image: `.gcloudignore` and `.dockerignore` keep `cred.json`, `.env`
  and local data out.
- One instance at most bounds the Gemini cost of a public link and keeps every visitor on the same cases. The
  one-hour timeout and session affinity keep a voice call on one connection.
- Cases live in SQLite inside the container, so they reset when the instance restarts.
- A later deploy needs only `gcloud run deploy golden-hour-saathi --source . --project gen-lang-client-0749070309 --region us-central1`;
  the other settings are kept.

## Idea submission

- `Golden_Hour_Saathi_Idea_Submission.pdf`: the idea deck.
- `Golden_Hour_Saathi_Form_Answers.txt`: the submitted form answers.
