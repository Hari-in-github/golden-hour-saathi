from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import BaseModel, Field

from golden_hour_saathi.domain.models import AccidentCase, AuditEvent, utc_now


class VoiceTurnMetric(BaseModel):
    metric_id: str
    case_id: str
    role: str
    language: str
    latency_ms: float
    audio_minutes: float = 0.0
    cost_inr: float = 0.0
    task_completed: bool = True
    # gemini_live: a live voice turn with measured reply latency; gemini_live_untimed: a live turn
    # without new speech to time; text: typed REST or simulator turns (never counted as voice).
    source: str = "text"
    timestamp: datetime = Field(default_factory=utc_now)


class CaseRepository(ABC):
    @abstractmethod
    async def init(self) -> None: ...

    @abstractmethod
    async def get_case(self, case_id: str) -> AccidentCase | None: ...

    @abstractmethod
    async def list_cases(self, district: str | None = None) -> list[AccidentCase]: ...

    @abstractmethod
    async def save_case(self, case: AccidentCase) -> AccidentCase: ...

    @abstractmethod
    async def append_audit(self, event: AuditEvent) -> None: ...

    @abstractmethod
    async def record_voice_metric(self, metric: VoiceTurnMetric) -> None: ...

    @abstractmethod
    async def list_voice_metrics(self, case_id: str | None = None) -> list[VoiceTurnMetric]: ...

    @abstractmethod
    async def seed_if_empty(self) -> int: ...
