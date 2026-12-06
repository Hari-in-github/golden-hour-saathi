from __future__ import annotations

from pydantic import BaseModel, Field

from golden_hour_saathi.domain.rules import (
    compute_police_clock,
    compute_treatment_coverage,
    derive_police_status,
)
from golden_hour_saathi.domain.state_machine import compute_district_funnel
from golden_hour_saathi.kb.retriever import KnowledgeRetriever, get_retriever
from golden_hour_saathi.storage.repository import CaseRepository


class StaffCopilotResponse(BaseModel):
    answer: str
    at_risk_case_ids: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    funnel_snapshot: dict[str, int | float | str] = Field(default_factory=dict)


class StaffCopilot:
    """Rule-based Q&A over live district cases and grounded rules (no model call)."""

    def __init__(
        self,
        repo: CaseRepository,
        retriever: KnowledgeRetriever | None = None,
    ) -> None:
        self.repo = repo
        self.retriever = retriever or get_retriever()

    async def answer_question(self, question: str, district: str | None = None) -> StaffCopilotResponse:
        cases = await self.repo.list_cases(district=district)
        funnel = compute_district_funnel(cases, district=district)
        q_lower = question.lower()

        at_risk: list[tuple[str, str, float, bool]] = []
        near_cap_cases: list[tuple[str, int, int]] = []

        for case in cases:
            if case.police.edar_sent_at is not None and derive_police_status(case) in ("pending", "transferred", "timed_out"):
                clk = compute_police_clock(
                    case.police.edar_sent_at,
                    case.police.confirmation_window_hours,
                    case.police.confirmed_at,
                )
                if clk.is_expired or clk.is_near_timeout or clk.remaining_hours <= 12.0:
                    at_risk.append((case.case_id, case.police.station_name, clk.remaining_hours, clk.is_expired))

            cov = compute_treatment_coverage(case.treatment.spend_inr, case.treatment.admitted_at)
            if cov.handover_recommended:
                near_cap_cases.append((case.case_id, cov.spend_inr, cov.day_of_treatment))

        kb_hits = self.retriever.search(question, top_k=2)
        citations = [h.entry.citation for h in kb_hits]

        parts: list[str] = []
        at_risk_ids = [cid for cid, _, _, _ in at_risk]

        if any(k in q_lower for k in ("time out", "timeout", "lapsing", "expire", "bottleneck", "police", "station")):
            if at_risk:
                details = "; ".join(
                    f"{cid} ({st}: {'EXPIRED' if exp else f'{rem:.1f}h left'})"
                    for cid, st, rem, exp in at_risk
                )
                parts.append(
                    f"{len(at_risk)} case(s) in {funnel.district} are near/past the 24/48h police eDAR window: {details}."
                )
            else:
                parts.append(f"No pending police eDAR confirmations are near timeout in {funnel.district}.")
            if funnel.station_bottlenecks:
                top_b = funnel.station_bottlenecks[0]
                parts.append(
                    f"Top bottleneck: {top_b.station_name} ({top_b.cases_near_timeout} near timeout, {top_b.cases_expired} expired)."
                )
            if "TMS 2.0 – eDAR SOP §5.1-§5.4" not in citations:
                citations.append("TMS 2.0 – eDAR SOP §5.1-§5.4")

        elif any(k in q_lower for k in ("cap", "limit", "handover", "1.5", "day 7", "day-7", "pm-jay")):
            if near_cap_cases:
                details = "; ".join(f"{cid} (₹{sp:,}, Day {d})" for cid, sp, d in near_cap_cases)
                parts.append(f"Cases approaching ₹1.5L / Day-7 handover: {details}.")
            if kb_hits:
                parts.append(kb_hits[0].entry.content)

        elif any(k in q_lower for k in ("funnel", "settled", "recovered", "rupees", "summary", "status")):
            parts.append(
                f"{funnel.district} golden-hour funnel: {funnel.crashes_reported} crashes -> "
                f"{funnel.in_hospital_60m} in hospital <=60m -> {funnel.case_registered} registered -> "
                f"{funnel.police_confirmed} police confirmed -> {funnel.claim_settled} settled. "
                f"Total cover/claims secured: ₹{funnel.total_secured_inr:,}."
            )
            if kb_hits:
                parts.append(kb_hits[0].entry.content)

        else:
            if kb_hits:
                parts.append(kb_hits[0].entry.content)
            else:
                parts.append(
                    f"{funnel.district} currently tracks {funnel.crashes_reported} cases with "
                    f"{len(at_risk)} police clocks needing attention and ₹{funnel.total_secured_inr:,} secured."
                )

        if not citations:
            citations = ["PM-RAHAT Guidelines §3-§4 (MoRTH/NHA)"]

        return StaffCopilotResponse(
            answer=" ".join(parts),
            at_risk_case_ids=at_risk_ids,
            citations=citations,
            funnel_snapshot={
                "district": funnel.district,
                "crashes_reported": funnel.crashes_reported,
                "case_registered": funnel.case_registered,
                "police_confirmed": funnel.police_confirmed,
                "claim_settled": funnel.claim_settled,
                "total_secured_inr": funnel.total_secured_inr,
            },
        )
