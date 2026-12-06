from __future__ import annotations

import uuid

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase, FunnelStage, utc_now
from golden_hour_saathi.domain.rules import (
    POLICE_WINDOW_SERIOUS_HOURS,
    POLICE_WINDOW_SIMPLE_HOURS,
)
from golden_hour_saathi.domain.state_machine import advance_funnel_stage


class EDARDispatchResult(BaseModel):
    edar_id: str
    station_name: str
    sent_at: str
    window_hours: int
    pm_rahat_tx_id: str


class PoliceConfirmationResult(BaseModel):
    edar_id: str
    confirmed_at: str
    officer_name: str
    transcript: str


# The officer each station's eDAR requests go to (demo data).
STATION_OFFICERS = {"Station 14": "SI Vikram Singh"}
TRANSFER_LIMIT_HOURS = 3  # a request for another district is sent on within 3 h (PM-RAHAT guidelines)


def officer_for_station(station_name: str) -> str:
    return STATION_OFFICERS.get(station_name, f"Station House Officer, {station_name}")


class MockEDARClient:
    """Simulated MoRTH eDAR. TMS 2.0 forwards the hospital's request here by itself (the API between the
    two); the station officer, signed in to eDAR, accepts, rejects or sends it to another district."""

    def send_edar(
        self,
        case: AccidentCase,
        station_name: str | None = None,
        window_hours: int | None = None,
    ) -> EDARDispatchResult:
        now = utc_now()
        if station_name:
            case.police.station_name = station_name
        if window_hours is not None:
            case.police.confirmation_window_hours = window_hours
        elif case.treatment.life_threatening:
            # Extended window only when the hospital administrator declared the case life-threatening.
            case.police.confirmation_window_hours = POLICE_WINDOW_SERIOUS_HOURS
        else:
            case.police.confirmation_window_hours = POLICE_WINDOW_SIMPLE_HOURS

        if not case.police.edar_id:
            case.police.edar_id = f"EDAR-{case.district[:3].upper()}-{uuid.uuid4().hex[:5].upper()}"
        case.police.edar_sent_at = case.police.edar_sent_at or now
        case.police.assigned_officer = case.police.assigned_officer or officer_for_station(case.police.station_name)
        tx_id = case.treatment.pm_rahat_tx_id or "PENDING-TX"

        return EDARDispatchResult(
            edar_id=case.police.edar_id,
            station_name=case.police.station_name,
            sent_at=case.police.edar_sent_at.isoformat(),
            window_hours=case.police.confirmation_window_hours,
            pm_rahat_tx_id=tx_id,
        )

    def record_confirmation(
        self,
        case: AccidentCase,
        officer_name: str,
        spoken_transcript: str,
    ) -> PoliceConfirmationResult:
        now = utc_now()
        if not case.police.edar_id:
            self.send_edar(case)
        case.police.officer_name = officer_name
        case.police.confirmed_at = now
        case.police.decision = "confirmed"
        case.police.decided_at = now
        case.police.spoken_confirmation_transcript = spoken_transcript
        case.claim.police_confirmation_attached = True
        advance_funnel_stage(case, FunnelStage.POLICE_CONFIRMED)

        return PoliceConfirmationResult(
            edar_id=case.police.edar_id or "",
            confirmed_at=now.isoformat(),
            officer_name=officer_name,
            transcript=spoken_transcript,
        )
