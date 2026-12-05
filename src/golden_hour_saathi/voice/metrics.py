from __future__ import annotations

import math

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase
from golden_hour_saathi.storage.repository import VoiceTurnMetric


class TelemetrySummary(BaseModel):
    total_turns: int
    p50_latency_ms: float
    p95_latency_ms: float
    under_1s_rate_pct: float
    task_completion_rate_pct: float
    languages_covered: list[str]
    avg_cost_per_case_inr: float
    total_secured_inr: int
    roi_multiple: float


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 1)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 1)
    frac = idx - lo
    val = sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac
    return round(val, 1)


def compute_telemetry_summary(
    metrics: list[VoiceTurnMetric],
    cases: list[AccidentCase],
) -> TelemetrySummary:
    latencies = sorted(m.latency_ms for m in metrics)
    under_1s = sum(1 for x in latencies if x < 1000.0)
    completed = sum(1 for m in metrics if m.task_completed)
    langs = sorted({m.language for m in metrics} | {c.caller_language.value for c in cases})

    total_cost = sum(c.estimated_cost_inr for c in cases) + sum(m.cost_inr for m in metrics)
    total_secured = sum(
        (c.claim.approved_inr or min(c.treatment.spend_inr, c.treatment.cap_inr))
        if (c.treatment.pm_rahat_tx_id or c.claim.status == "settled")
        else 0
        for c in cases
    )
    avg_cost = round(total_cost / max(1, len(cases)), 2)
    roi = round(total_secured / max(1.0, total_cost), 1)

    return TelemetrySummary(
        total_turns=len(metrics),
        p50_latency_ms=_percentile(latencies, 50.0),
        p95_latency_ms=_percentile(latencies, 95.0),
        under_1s_rate_pct=round((under_1s / max(1, len(latencies))) * 100.0, 1) if latencies else 100.0,
        task_completion_rate_pct=round((completed / max(1, len(metrics))) * 100.0, 1) if metrics else 100.0,
        languages_covered=langs,
        avg_cost_per_case_inr=avg_cost,
        total_secured_inr=total_secured,
        roi_multiple=roi,
    )
