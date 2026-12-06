<div align="center">

<img src="frontend/public/icon.svg" width="72" alt="Golden Hour Saathi" />

# Golden Hour Saathi

**A voice companion for every road-accident victim in India: from the roadside to free treatment to compensation, in the caller's own language.**

Built on the **Gemini Live API** and **Google ADK** for *Build with Google Gemini* · PS 03: Customer & Frontline Voice Agents

### [▶ Try the live demo](https://golden-hour-saathi-238563157975.us-central1.run.app)

![Gemini Live](https://img.shields.io/badge/Gemini_Live-native_audio-4285F4?logo=googlegemini&logoColor=white)
![Google ADK](https://img.shields.io/badge/Google_ADK-multi--agent-34A853?logo=google&logoColor=white)
![Cloud Run](https://img.shields.io/badge/Cloud_Run-deployed-4285F4?logo=googlecloud&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)

</div>

---

## The first hour decides

India lost about **1.83 lakh lives on its roads in 2025**, roughly 21 every hour, and a 2025 study estimates
**over 80% of victims miss care in the golden hour**: the first sixty minutes, when treatment saves the most lives.

The state has already built the answer. **PM-RAHAT** pays for up to **₹1.5 lakh of free treatment for 7 days**
at any designated hospital, with no deposit. Good Samaritan law protects whoever helps, and families can claim
hit-and-run or MACT compensation. Yet only 62% of 12,727 PM-RAHAT claims were settled by July 2026. Bystanders
fear the police, hospitals still ask for deposits, police confirmations lapse, and compensation is never claimed.

Every step needs the right person to act against a clock, on English forms, while everyone is panicking,
on the move, surrounded by noise, and speaking Hindi, Tamil or Bhojpuri. In May 2026 the Supreme Court made
trauma care part of the right to life. **The system now needs a voice.**

## One accident, start to finish

Golden Hour Saathi is a team of voice agents, one for each person who has to act. They share a single case,
so nobody has to repeat what happened.

```mermaid
flowchart LR
    A["🚨 Bystander<br/>at the crash"] -->|joint call to 112,<br/>hospital alerted| B["🏥 Emergency desk"]
    B -->|registered on TMS 2.0,<br/>request sent on eDAR| C["👮 Station officer"]
    C -->|accepts, rejects<br/>or sends on| D["🧾 Hospital billing"]
    D -->|claim to the<br/>State Health Agency| E["👪 Family"]
    B -. "no deposit, treatment is free"<br/>in the family's language .-> E
```

| Moment | Who speaks | What Saathi does |
|---|---|---|
| **Minute 0** · the crash | A passer-by, scared and in a hurry | Gives first aid one step at a time from an approved protocol, explains that the law protects them, and after their *"haan"* puts them on a **joint call with 112** while the nearest PM-RAHAT hospital is alerted. |
| **Minute 14** · arrival | Emergency staff, hands busy | Registers the patient on **TMS 2.0**, even if unconscious and unidentified, and tells the family in their own language that there is **no deposit and treatment is free**. TMS forwards the police request on **eDAR** by itself. Tracks the ₹1.5 lakh and Day-7 limits and records the helper for the **₹25,000 Rah-Veer award**. |
| **Within 24 or 48 hours** · police | The station officer, signed in to eDAR | Reads out the request and answers questions about the case. Records the **officer's own decision**: accept, reject with a reason, or send to another district. It never suggests one. |
| **After discharge** · the claim | Hospital billing | Checks the claim against the scheme rules and submits it on TMS 2.0 only with the documents billing attached. The **State Health Agency** decides and pays. |
| **Throughout** · the family | The patient's family | Explains where everything stands in their language, updates the patient's details, and guides them to **hit-and-run (₹2 lakh / ₹50,000) or MACT** compensation. That is separate from the treatment cover, never added to it. |

A **district dashboard** follows every case through five stages, flags police stations whose cases are about
to time out, and answers staff questions with the rule it relied on. It also measures each agent's latency
and its cost per case.

## Built to be trusted

- **Nothing happens without a person's "haan".** Before any step in a government system, the agent reads it back
  and waits for a clear yes from whoever holds the authority: the caller, hospital staff, the officer or billing.
  It cannot confirm in the same turn it asked.
- **Figures come from code, never from the model.** Limits, deadlines, amounts and eligibility are computed by
  deterministic rules and grounded in the scheme guidelines, with citations. A claim after a police timeout counts
  only the treatment given before the deadline.
- **It asks rather than assumes.** If it does not know the family's language, whether documents are attached,
  or the helper's name, it asks. It never fills in a default.
- **Decisions stay with people.** Whether a case is life-threatening is the doctor's call, the police decision is
  the officer's, and the claim is the State Health Agency's. The agents record and explain; they do not decide.
- **No faking.** Without a Gemini connection the voice screens say so in red. Every simulated government
  system is labelled with the one it stands in for.

## Try it in two minutes

Open the **[live demo](https://golden-hour-saathi-238563157975.us-central1.run.app)**, allow the microphone, then
**tap to speak** or tap a suggested line. Interrupt whenever you like: the agent stops and listens.

1. **Roadside call:** *"Highway pe accident hua hai, NH-44 par. Aadmi behosh hai aur sir se khoon beh raha hai!"*
   Then say *"Haan"* when it reads back what it will tell 112.
2. **Hospital desk:** *"Ek anjaan patient aaya hai, lagbhag 30 saal ka. PM-RAHAT case khol do. Family Tamil bolti hai."*
   After your *"haan"*, hear the no-deposit notice in Tamil.
3. **Police (eDAR):** *"Verify kar liya, accept kar do."* The officer's decision is recorded in eDAR.
4. **Hospital claim**, then **Family**: check the claim pack, then ask what compensation the family can get.

The case journey at the top opens each screen. The first load after an idle spell takes a few seconds, and
the sample cases reset when the service restarts.

## What is real and what is simulated

| Real | Simulated for the prototype |
|---|---|
| Gemini Live voice-to-voice, barge-in and reconnection | **112** joint call |
| Gemini function calling for every action | **TMS 2.0** (PM-RAHAT registration and claims) |
| The read-back and *"haan"* gate | **eDAR** police requests and decisions |
| Rules, clocks and limits computed in code | **State Health Agency** settlement |
| Grounded answers with citations | Hospital list and family SMS |

Each simulated system follows the same steps, with the same people deciding, as the real one. In our live
end-to-end runs, an agent starts replying **about 2 seconds** after the speaker stops talking, tool calls included.

## Under the hood

```mermaid
flowchart TB
    PWA["React PWA<br/>voice screens · district dashboard"] <-->|WebSocket audio| GW["FastAPI voice gateway"]
    GW <-->|bidirectional audio + tools| LIVE["Gemini Live API<br/>gemini-3.8-live on Vertex AI"]
    GW --> TK["Case toolkit<br/>read-back gate · rules · clocks"]
    TK --> SIM["Simulated 112 · TMS 2.0 · eDAR · SHA"]
    TK --> DB[("Case store<br/>SQLite")]
    TK --> KB["Grounded guidelines<br/>PM-RAHAT · Rah-Veer · MV Act §134A"]
```

- **Voice:** Gemini Live API with native audio, session resumption and context compression, so a call survives
  Gemini closing the connection.
- **Agents:** five role agents (Google ADK) with their own instructions and tools, passing the case between them
  with agent-to-agent handoffs.
- **Backend:** Python 3.13, FastAPI, Pydantic, SQLite. **Frontend:** React 19, TypeScript, Vite.
- **Hosting:** Cloud Run, running as its own service account with only the Vertex AI User role and no key file.

The module map and invariants are in [ARCHITECTURE.md](ARCHITECTURE.md).

## Run it yourself

You need Python 3.12+ (3.13 recommended), [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```powershell
uv sync
cd frontend; cmd /c "npm install --force rollup@npm:@rollup/wasm-node && npm run build"; cd ..
gcloud auth application-default login          # Gemini on Vertex AI
uv run python -m golden_hour_saathi.cli        # http://127.0.0.1:8080
```

<details>
<summary><b>Settings, offline mode and frontend hot-reload</b></summary>

- A service-account key kept **outside the repository** works too: `$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\keys\cred.json"`.
  Never commit keys; `cred.json` and `.env*` are ignored.
- Settings (environment variables or `.env`): `LIVE_MODEL`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`,
  `END_OF_SPEECH_SILENCE_MS` (default 500), `ALLOW_SIMULATOR` (default false), `PORT`.
- Without credentials the voice screens show **"Gemini unavailable"**. For offline rehearsal only,
  `$env:ALLOW_SIMULATOR = "true"` turns on a scripted simulator, labelled **"SIMULATOR · not Gemini"**.
- Hot-reload: run `cmd /c npm run dev` in `frontend/` next to the backend.

</details>

<details>
<summary><b>Tests and evaluation</b></summary>

```powershell
uv run python -m pytest -v                      # offline, never calls Gemini
uv run python -m ruff check src tests eval
uv run python eval/run_eval.py
uv run python eval/live_e2e.py                  # real speech end to end (paid Gemini calls)
```

`live_e2e.py` has Gemini speak scripted Hindi and Hinglish lines into the bystander, desk and police sessions.
It prints what each agent heard, said and did, with reply latency, checks the resulting case, and saves the
agents' replies as WAV files in `eval/recordings/`. Set `$env:E2E_BASE` to the deployed URL to test the live service.

</details>

<details>
<summary><b>Deploy to Cloud Run</b></summary>

```powershell
gcloud run deploy golden-hour-saathi --source . --project gen-lang-client-0749070309 --region us-central1 `
  --service-account golden-hour-saathi@gen-lang-client-0749070309.iam.gserviceaccount.com `
  --allow-unauthenticated --max-instances 1 --timeout 3600 --session-affinity --memory 1Gi `
  --set-env-vars ENV=cloud,GOOGLE_CLOUD_PROJECT=gen-lang-client-0749070309,GOOGLE_CLOUD_LOCATION=us-central1
```

- `.gcloudignore` and `.dockerignore` keep keys, `.env` and local data out of the build.
- At most one instance bounds the cost of a public link and keeps every visitor on the same cases. The one-hour
  timeout and session affinity keep a voice call on one connection.
- Cases live in SQLite inside the container, so they reset when the instance restarts.
- Later deploys need only `gcloud run deploy golden-hour-saathi --source . --project gen-lang-client-0749070309 --region us-central1`.

</details>

## Hackathon materials

- [Idea deck (PDF)](Golden_Hour_Saathi_Idea_Submission.pdf)
- [Submitted form answers](Golden_Hour_Saathi_Form_Answers.txt)

<div align="center"><sub>Golden Hour Saathi · <i>saathi</i> means companion</sub></div>
