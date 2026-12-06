from __future__ import annotations

import asyncio
import json
from pathlib import Path

import aiosqlite

from golden_hour_saathi.domain.models import AccidentCase, AuditEvent
from golden_hour_saathi.storage.repository import CaseRepository, VoiceTurnMetric
from golden_hour_saathi.storage.seed import build_seed_cases


class SQLiteCaseRepository(CaseRepository):
    """Local-first SQLite repository implementing the CaseRepository contract.

    Can be swapped for a Firestore implementation in Cloud Run without changing domain or agent code.
    """

    def __init__(self, db_path: Path | str = "data/golden_hour_saathi.db") -> None:
        self.db_path = Path(db_path)
        self._lock = asyncio.Lock()

    async def _connect(self) -> aiosqlite.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(self.db_path, timeout=10.0)
        conn.row_factory = aiosqlite.Row
        return conn

    async def init(self) -> None:
        async with self._lock:
            conn = await self._connect()
            try:
                await conn.execute("PRAGMA journal_mode=WAL")
                await conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cases (
                    case_id TEXT PRIMARY KEY,
                    district TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    station_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_cases_district ON cases(district);

                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_audit_case ON audit_events(case_id);

                CREATE TABLE IF NOT EXISTS voice_metrics (
                    metric_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    language TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    audio_minutes REAL NOT NULL,
                    cost_inr REAL NOT NULL,
                    task_completed INTEGER NOT NULL,
                    timestamp TEXT NOT NULL
                );
                """
            )
                # Databases created before metrics carried their source: add the column (old rows = text).
                async with conn.execute("PRAGMA table_info(voice_metrics)") as cursor:
                    columns = {r["name"] for r in await cursor.fetchall()}
                if "source" not in columns:
                    await conn.execute("ALTER TABLE voice_metrics ADD COLUMN source TEXT NOT NULL DEFAULT 'text'")
                await conn.commit()
            finally:
                await conn.close()

    async def get_case(self, case_id: str) -> AccidentCase | None:
        conn = await self._connect()
        try:
            async with conn.execute(
                "SELECT payload_json FROM cases WHERE case_id = ?",
                (case_id,),
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                return AccidentCase.model_validate_json(row["payload_json"])
        finally:
            await conn.close()

    async def list_cases(self, district: str | None = None) -> list[AccidentCase]:
        conn = await self._connect()
        try:
            if district:
                query = "SELECT payload_json FROM cases WHERE LOWER(district) = LOWER(?) ORDER BY created_at DESC"
                params: tuple[str, ...] = (district,)
            else:
                query = "SELECT payload_json FROM cases ORDER BY created_at DESC"
                params = ()
            async with conn.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [AccidentCase.model_validate_json(r["payload_json"]) for r in rows]
        finally:
            await conn.close()

    async def save_case(self, case: AccidentCase) -> AccidentCase:
        async with self._lock:
            conn = await self._connect()
            try:
                payload = case.model_dump_json()
                await conn.execute(
                    """
                    INSERT INTO cases (case_id, district, stage, station_name, created_at, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(case_id) DO UPDATE SET
                        district = excluded.district,
                        stage = excluded.stage,
                        station_name = excluded.station_name,
                        payload_json = excluded.payload_json
                    """,
                    (
                        case.case_id,
                        case.district,
                        case.stage.value,
                        case.police.station_name,
                        case.created_at.isoformat(),
                        payload,
                    ),
                )
                for evt in case.audit_log:
                    await conn.execute(
                        """
                        INSERT OR IGNORE INTO audit_events (event_id, case_id, timestamp, actor_role, action, payload_json)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            evt.event_id,
                            evt.case_id,
                            evt.timestamp.isoformat(),
                            evt.actor_role.value,
                            evt.action,
                            evt.model_dump_json(),
                        ),
                    )
                await conn.commit()
                return case
            finally:
                await conn.close()

    async def append_audit(self, event: AuditEvent) -> None:
        async with self._lock:
            conn = await self._connect()
            try:
                await conn.execute(
                    """
                    INSERT OR REPLACE INTO audit_events (event_id, case_id, timestamp, actor_role, action, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.event_id,
                        event.case_id,
                        event.timestamp.isoformat(),
                        event.actor_role.value,
                        event.action,
                        event.model_dump_json(),
                    ),
                )
                async with conn.execute(
                    "SELECT payload_json FROM cases WHERE case_id = ?",
                    (event.case_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is not None:
                    case = AccidentCase.model_validate_json(row["payload_json"])
                    if not any(e.event_id == event.event_id for e in case.audit_log):
                        case.audit_log.append(event)
                        await conn.execute(
                            "UPDATE cases SET payload_json = ? WHERE case_id = ?",
                            (case.model_dump_json(), case.case_id),
                        )
                await conn.commit()
            finally:
                await conn.close()

    async def record_voice_metric(self, metric: VoiceTurnMetric) -> None:
        async with self._lock:
            conn = await self._connect()
            try:
                await conn.execute(
                    """
                    INSERT OR REPLACE INTO voice_metrics
                    (metric_id, case_id, role, language, latency_ms, audio_minutes, cost_inr, task_completed, timestamp, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        metric.metric_id,
                        metric.case_id,
                        metric.role,
                        metric.language,
                        metric.latency_ms,
                        metric.audio_minutes,
                        metric.cost_inr,
                        1 if metric.task_completed else 0,
                        metric.timestamp.isoformat(),
                        metric.source,
                    ),
                )
                await conn.commit()
            finally:
                await conn.close()

    async def list_voice_metrics(self, case_id: str | None = None) -> list[VoiceTurnMetric]:
        conn = await self._connect()
        try:
            if case_id:
                q = "SELECT * FROM voice_metrics WHERE case_id = ? ORDER BY timestamp DESC"
                params: tuple[str, ...] = (case_id,)
            else:
                q = "SELECT * FROM voice_metrics ORDER BY timestamp DESC"
                params = ()
            async with conn.execute(q, params) as cursor:
                rows = await cursor.fetchall()
                return [
                    VoiceTurnMetric(
                        metric_id=r["metric_id"],
                        case_id=r["case_id"],
                        role=r["role"],
                        language=r["language"],
                        latency_ms=r["latency_ms"],
                        audio_minutes=r["audio_minutes"],
                        cost_inr=r["cost_inr"],
                        task_completed=bool(r["task_completed"]),
                        timestamp=json.loads(f'"{r["timestamp"]}"'),
                        source=r["source"],
                    )
                    for r in rows
                ]
        finally:
            await conn.close()

    async def seed_if_empty(self) -> int:
        existing = await self.list_cases()
        if existing:
            return 0
        seeds = build_seed_cases()
        for c in seeds:
            await self.save_case(c)
        return len(seeds)
