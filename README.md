# Golden Hour Saathi

Real-time voice agents for India's road-accident golden hour, built on the Gemini Live API for the
**Build with Google Gemini** hackathon (PS 03: Customer & Frontline Voice Agents).

The agents guide everyone around a road accident through the next step, in their own language:

- **Bystander line**: first aid from an approved protocol, Good Samaritan protection explained,
  nearest PM-RAHAT designated hospital found and alerted.
- **Emergency-desk copilot**: hospital staff speak the patient's details; the agent opens the
  PM-RAHAT case, sends the eDAR report to police, tells the family "no deposit" in their language,
  and hands off to the doctor.
- **Police caller**: calls the officer before the 24/48 h confirmation window lapses and records a
  spoken confirmation.

Government systems (TMS 2.0, eDAR, SHA claims) are **mocked** in this prototype.

## Run locally

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
gcloud auth application-default login
uv run python x.py
```

Never commit service-account keys: `cred.json` and other key files are ignored by `.gitignore`.
Locally, use Application Default Credentials (`gcloud auth application-default login`); on Cloud Run,
the service account.

## Working together

- `main` always runs. Work on a branch (`voice/...`, `tools/...`, `ui/...`) and open a pull request.
- Keep pull requests small; merge as soon as the change runs.

## Idea submission

- `Golden_Hour_Saathi_Idea_Submission.pdf`: the idea deck.
- `Golden_Hour_Saathi_Form_Answers.txt`: the submitted form answers.
