from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from golden_hour_saathi.agents import AgentOrchestrator, StaffCopilot
from golden_hour_saathi.domain.models import AccidentCase, PatientInfo, RoleAgent
from golden_hour_saathi.storage import SQLiteCaseRepository
from golden_hour_saathi.voice import compute_telemetry_summary

SCENARIOS_PATH = Path(__file__).parent / "scenarios.json"


async def run_evaluation() -> int:
    scenarios = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "eval.db"
        repo = SQLiteCaseRepository(db_path)
        await repo.init()
        await repo.seed_if_empty()

        orchestrator = AgentOrchestrator(repo)
        copilot = StaffCopilot(repo)

        total_steps = 0
        passed_steps = 0
        failures: list[str] = []

        for sc in scenarios:
            cid = sc["case_id"]
            if sc.get("is_hit_and_run"):
                await repo.save_case(
                    AccidentCase(
                        case_id=cid,
                        patient=PatientInfo(name="Eval Hit-Run Victim", is_hit_and_run=True),
                    )
                )

            for idx, step in enumerate(sc["steps"], start=1):
                total_steps += 1
                res = await orchestrator.handle_turn(
                    role=RoleAgent(step["role"]),
                    case_id=cid,
                    user_text=step["user_text"],
                    language=step.get("language"),
                    prefer_live_adk=False,
                )
                ok = True
                for substr in step.get("expect_contains", []):
                    if substr not in res.reply_text:
                        ok = False
                        failures.append(f"{sc['scenario_id']} step {idx}: missing '{substr}' in '{res.reply_text}'")
                if step.get("expect_citations") and not res.citations:
                    ok = False
                    failures.append(f"{sc['scenario_id']} step {idx}: missing citations")
                if step.get("expect_pending_confirmation") and res.pending_action is None:
                    ok = False
                    failures.append(f"{sc['scenario_id']} step {idx}: expected pending confirmation")
                if "expect_handoff_to" in step and (
                    res.handoff is None or res.handoff.to_agent.value != step["expect_handoff_to"]
                ):
                    ok = False
                    failures.append(
                        f"{sc['scenario_id']} step {idx}: expected handoff to {step['expect_handoff_to']}"
                    )
                if ok:
                    passed_steps += 1

        # Verify Staff Copilot district timeout query
        total_steps += 1
        cop_res = await copilot.answer_question("Which cases in my district may time out today?", district="Lucknow")
        if "Station 14" in cop_res.answer and cop_res.citations:
            passed_steps += 1
        else:
            failures.append("StaffCopilot failed timeout/citation assertion")

        cases = await repo.list_cases()
        metrics = await repo.list_voice_metrics()
        summary = compute_telemetry_summary(metrics, cases)

        report = {
            "scenarios_run": len(scenarios),
            "steps_passed": passed_steps,
            "steps_total": total_steps,
            "step_completion_pct": round((passed_steps / max(1, total_steps)) * 100.0, 1),
            "p50_latency_ms": summary.p50_latency_ms,
            "p95_latency_ms": summary.p95_latency_ms,
            "under_1s_rate_pct": summary.under_1s_rate_pct,
            "languages_covered": summary.languages_covered,
            "avg_cost_per_case_inr": summary.avg_cost_per_case_inr,
            "total_secured_inr": summary.total_secured_inr,
            "roi_multiple": summary.roi_multiple,
            "failures": failures,
        }
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_evaluation()))
