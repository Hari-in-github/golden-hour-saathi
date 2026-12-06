from __future__ import annotations

import math

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase
from golden_hour_saathi.storage.repository import VoiceTurnMetric

LIVE_SOURCES = ("gemini_live", "gemini_live_untimed")


class TelemetrySummary(BaseModel):
    """Measured on real Gemini Live turns only. Typed, simulator and sample data are never counted."""

    live_turns: int
    timed_turns: int
    p50_latency_ms: float | None
    p95_latency_ms: float | None
    languages_heard: list[str]
    live_cases: int
    live_audio_minutes: float
    live_cost_inr: float
    avg_cost_per_live_case_inr: float | None
    cost_rate_inr_per_min: float


def _percentile(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 1)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 1)


def compute_telemetry_summary(
    metrics: list[VoiceTurnMetric],
    cases: list[AccidentCase],
    cost_rate_inr_per_min: float = 0.0,
) -> TelemetrySummary:
    live = [m for m in metrics if m.source in LIVE_SOURCES]
    timed = sorted(m.latency_ms for m in live if m.source == "gemini_live")
    live_case_ids = {m.case_id for m in live}
    minutes = sum(m.audio_minutes for m in live)
    cost = sum(m.cost_inr for m in live)
    return TelemetrySummary(
        live_turns=len(live),
        timed_turns=len(timed),
        p50_latency_ms=_percentile(timed, 50.0),
        p95_latency_ms=_percentile(timed, 95.0),
        languages_heard=sorted({m.language for m in live}),
        live_cases=len(live_case_ids),
        live_audio_minutes=round(minutes, 2),
        live_cost_inr=round(cost, 2),
        avg_cost_per_live_case_inr=round(cost / len(live_case_ids), 2) if live_case_ids else None,
        cost_rate_inr_per_min=cost_rate_inr_per_min,
    )
