from __future__ import annotations

import uuid

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase, FunnelStage, SpendEntry, utc_now
from golden_hour_saathi.domain.state_machine import advance_funnel_stage


class TMSRegistrationResult(BaseModel):
    tx_id: str
    registered_at: str
    no_deposit_mandate: str
    hospital_name: str
    cap_inr: int = 150_000
    max_days: int = 7


class MockTMSClient:
    """Mock PM-RAHAT TMS 2.0 API for cashless trauma registration."""

    def open_case(self, case: AccidentCase, initial_spend_inr: int = 0) -> TMSRegistrationResult:
        now = utc_now()
        if not case.treatment.pm_rahat_tx_id:
            suffix = uuid.uuid4().hex[:4].upper()
            case.treatment.pm_rahat_tx_id = f"TX-{suffix}"
        case.treatment.registered_at = case.treatment.registered_at or now
        case.treatment.admitted_at = case.treatment.admitted_at or now
        if initial_spend_inr > 0 and case.treatment.spend_inr == 0:
            case.treatment.spend_inr = initial_spend_inr
            case.treatment.spend_entries.append(
                SpendEntry(amount_inr=initial_spend_inr, at=now, description="initial package at registration")
            )
        case.treatment.no_deposit_notified_billing = True
        advance_funnel_stage(case, FunnelStage.CASE_REGISTERED)

        hosp_name = case.hospital.name if case.hospital else "Designated PM-RAHAT Hospital"
        return TMSRegistrationResult(
            tx_id=case.treatment.pm_rahat_tx_id,
            registered_at=case.treatment.registered_at.isoformat(),
            no_deposit_mandate="Cashless under PM-RAHAT up to ₹1,50,000 / 7 days. Zero deposit permitted.",
            hospital_name=hosp_name,
        )

    def add_spend(self, case: AccidentCase, amount_inr: int, description: str = "") -> int:
        if amount_inr > 0:
            case.treatment.spend_entries.append(
                SpendEntry(amount_inr=amount_inr, at=utc_now(), description=description)
            )
        case.treatment.spend_inr = max(0, case.treatment.spend_inr + amount_inr)
        return case.treatment.spend_inr
