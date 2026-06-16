from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Optional

from pingmonitor.config import DEFAULT_SETTINGS, MAX_HISTORY_DAYS, database_path
from pingmonitor.models import Host, HourlyStat

SCHEMA_SQL = [
    "CREATE TABLE IF NOT EXISTS SETTING (NAME TEXT PRIMARY KEY, VALUE TEXT)",
    """CREATE TABLE IF NOT EXISTS HOST (
        ID INTEGER PRIMARY KEY,
        ADDRESS TEXT NOT NULL,
        DISPLAY_NAME TEXT,
        ENABLED INTEGER DEFAULT 1,
        PAUSED INTEGER DEFAULT 0,
        SORT_ORDER INTEGER DEFAULT 0,
        CREATED_AT TEXT DEFAULT (datetime('now')),
        USE_CUSTOM_SETTINGS INTEGER DEFAULT 0,
        THRESHOLD_GOOD INTEGER,
        THRESHOLD_DEGRADED INTEGER,
        THRESHOLD_CRITICAL INTEGER
    )""",
    "CREATE INDEX IF NOT EXISTS IDX_HOST_ADDRESS ON HOST(ADDRESS)",
    """CREATE TABLE IF NOT EXISTS PING_STATS_HOURLY (
        ID INTEGER PRIMARY KEY,
        HOST_ID INTEGER NOT NULL,
        HOUR_START TEXT NOT NULL,
        SAMPLE_COUNT INTEGER NOT NULL DEFAULT 0,
        SUCCESS_COUNT INTEGER NOT NULL DEFAULT 0,
        LATENCY_SUM INTEGER,
        LATENCY_MIN INTEGER,
        LATENCY_MAX INTEGER,
        FOREIGN KEY (HOST_ID) REFERENCES HOST(ID) ON DELETE CASCADE,
        UNIQUE(HOST_ID, HOUR_START)
    )""",
    "CREATE INDEX IF NOT EXISTS IDX_PING_STATS_HOURLY_HOST_TIME ON PING_STATS_HOURLY(HOST_ID, HOUR_START)",
]


class Database:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or database_path()
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._settings_cache: dict[str, str] | None = None
        self.init_schema()
        self._seed_defaults()
        self._migrate_settings()

    @contextmanager
    def _cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                cur.close()

    def init_schema(self) -> None:
        with self._cursor() as cur:
            for sql in SCHEMA_SQL:
                cur.execute(sql)

    def _seed_defaults(self) -> None:
        existing = self.get_all_settings()
        with self._cursor() as cur:
            for name, value in DEFAULT_SETTINGS.items():
                if name not in existing:
                    cur.execute(
                        "INSERT INTO SETTING (NAME, VALUE) VALUES (?, ?)",
                        (name, value),
                    )

    def _migrate_settings(self) -> None:
        """Оновити старе значення зберігання (7 днів) до року."""
        if self.get_setting("DATA_RETENTION_DAYS", "") == "7":
            self.set_setting("DATA_RETENTION_DAYS", str(MAX_HISTORY_DAYS))

    def retention_days(self) -> int:
        days = self.get_int_setting("DATA_RETENTION_DAYS", MAX_HISTORY_DAYS)
        return min(max(days, 1), MAX_HISTORY_DAYS)

    def close(self) -> None:
        self._conn.close()

    # --- Settings ---
    def _load_settings_cache(self) -> dict[str, str]:
        with self._cursor() as cur:
            cur.execute("SELECT NAME, VALUE FROM SETTING")
            self._settings_cache = {row["NAME"]: row["VALUE"] for row in cur.fetchall()}
        return self._settings_cache

    def get_all_settings(self) -> dict[str, str]:
        if self._settings_cache is None:
            self._load_settings_cache()
        return dict(self._settings_cache)

    def get_setting(self, name: str, default: str = "") -> str:
        if self._settings_cache is None:
            self._load_settings_cache()
        return self._settings_cache.get(name, default)

    def set_setting(self, name: str, value: str) -> None:
        with self._cursor() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO SETTING (NAME, VALUE) VALUES (?, ?)",
                (name, value),
            )
        if self._settings_cache is not None:
            self._settings_cache[name] = value

    def get_int_setting(self, name: str, default: int) -> int:
        try:
            return int(self.get_setting(name, str(default)))
        except ValueError:
            return default

    def get_bool_setting(self, name: str, default: bool = False) -> bool:
        return self.get_setting(name, "1" if default else "0") in ("1", "true", "True", "yes")

    # --- Hosts ---
    def _row_to_host(self, row: sqlite3.Row) -> Host:
        return Host(
            id=row["ID"],
            address=row["ADDRESS"],
            display_name=row["DISPLAY_NAME"] or "",
            enabled=bool(row["ENABLED"]),
            paused=bool(row["PAUSED"]),
            sort_order=row["SORT_ORDER"] or 0,
            created_at=row["CREATED_AT"] or "",
            use_custom_settings=bool(row["USE_CUSTOM_SETTINGS"]),
            threshold_good=row["THRESHOLD_GOOD"] or 0,
            threshold_degraded=row["THRESHOLD_DEGRADED"] or 0,
            threshold_critical=row["THRESHOLD_CRITICAL"] or 0,
        )

    def load_hosts(self) -> list[Host]:
        with self._cursor() as cur:
            cur.execute(
                """SELECT ID, ADDRESS, DISPLAY_NAME, ENABLED, SORT_ORDER,
                   USE_CUSTOM_SETTINGS, THRESHOLD_GOOD, THRESHOLD_DEGRADED,
                   THRESHOLD_CRITICAL, CREATED_AT, PAUSED
                   FROM HOST ORDER BY SORT_ORDER, ID"""
            )
            return [self._row_to_host(r) for r in cur.fetchall()]

    def insert_host(self, host: Host) -> int:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO HOST
                   (ADDRESS, DISPLAY_NAME, ENABLED, SORT_ORDER, USE_CUSTOM_SETTINGS,
                    THRESHOLD_GOOD, THRESHOLD_DEGRADED, THRESHOLD_CRITICAL, CREATED_AT, PAUSED)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    host.address,
                    host.display_name,
                    int(host.enabled),
                    host.sort_order,
                    int(host.use_custom_settings),
                    host.threshold_good,
                    host.threshold_degraded,
                    host.threshold_critical,
                    host.created_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    int(host.paused),
                ),
            )
            return int(cur.lastrowid)

    def update_host(self, host: Host) -> None:
        with self._cursor() as cur:
            cur.execute(
                """UPDATE HOST SET ADDRESS=?, DISPLAY_NAME=?, ENABLED=?, SORT_ORDER=?,
                   USE_CUSTOM_SETTINGS=?, THRESHOLD_GOOD=?, THRESHOLD_DEGRADED=?,
                   THRESHOLD_CRITICAL=?, PAUSED=? WHERE ID=?""",
                (
                    host.address,
                    host.display_name,
                    int(host.enabled),
                    host.sort_order,
                    int(host.use_custom_settings),
                    host.threshold_good,
                    host.threshold_degraded,
                    host.threshold_critical,
                    int(host.paused),
                    host.id,
                ),
            )

    def delete_host(self, host_id: int) -> None:
        with self._cursor() as cur:
            cur.execute("DELETE FROM PING_STATS_HOURLY WHERE HOST_ID=?", (host_id,))
            cur.execute("DELETE FROM HOST WHERE ID=?", (host_id,))

    def set_host_paused(self, host_id: int, paused: bool) -> None:
        with self._cursor() as cur:
            cur.execute("UPDATE HOST SET PAUSED=? WHERE ID=?", (int(paused), host_id))

    def pause_all_hosts(self, paused: bool) -> None:
        with self._cursor() as cur:
            cur.execute("UPDATE HOST SET PAUSED=?", (int(paused),))

    # --- Stats ---
    def upsert_hourly_stat(
        self,
        host_id: int,
        hour_start: str,
        *,
        sample_count: int,
        success_count: int,
        latency_sum: Optional[int],
        latency_min: Optional[int],
        latency_max: Optional[int],
    ) -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO PING_STATS_HOURLY
                   (HOST_ID, HOUR_START, SAMPLE_COUNT, SUCCESS_COUNT,
                    LATENCY_SUM, LATENCY_MIN, LATENCY_MAX)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(HOST_ID, HOUR_START) DO UPDATE SET
                   SAMPLE_COUNT = SAMPLE_COUNT + excluded.SAMPLE_COUNT,
                   SUCCESS_COUNT = SUCCESS_COUNT + excluded.SUCCESS_COUNT,
                   LATENCY_SUM = COALESCE(PING_STATS_HOURLY.LATENCY_SUM, 0) + COALESCE(excluded.LATENCY_SUM, 0),
                   LATENCY_MIN = MIN(COALESCE(PING_STATS_HOURLY.LATENCY_MIN, excluded.LATENCY_MIN),
                                     COALESCE(excluded.LATENCY_MIN, PING_STATS_HOURLY.LATENCY_MIN)),
                   LATENCY_MAX = MAX(COALESCE(PING_STATS_HOURLY.LATENCY_MAX, excluded.LATENCY_MAX),
                                     COALESCE(excluded.LATENCY_MAX, PING_STATS_HOURLY.LATENCY_MAX))""",
                (
                    host_id,
                    hour_start,
                    sample_count,
                    success_count,
                    latency_sum,
                    latency_min,
                    latency_max,
                ),
            )

    def load_hourly_stats(self, host_id: int, cutoff: str) -> list[HourlyStat]:
        with self._cursor() as cur:
            cur.execute(
                """SELECT HOUR_START, SAMPLE_COUNT, SUCCESS_COUNT, LATENCY_SUM
                   FROM PING_STATS_HOURLY
                   WHERE HOST_ID=? AND HOUR_START>=?
                   ORDER BY HOUR_START""",
                (host_id, cutoff),
            )
            return [
                HourlyStat(
                    hour_start=row["HOUR_START"],
                    sample_count=row["SAMPLE_COUNT"],
                    success_count=row["SUCCESS_COUNT"],
                    latency_sum=row["LATENCY_SUM"],
                )
                for row in cur.fetchall()
            ]

    def purge_orphan_stats(self) -> int:
        """Видалити статистику хостів, яких уже немає в списку."""
        with self._cursor() as cur:
            cur.execute(
                "DELETE FROM PING_STATS_HOURLY WHERE HOST_ID NOT IN (SELECT ID FROM HOST)"
            )
            return cur.rowcount

    def purge_old_stats(self, retention_days: Optional[int] = None) -> int:
        days = self.retention_days() if retention_days is None else min(max(retention_days, 1), MAX_HISTORY_DAYS)
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:00:00")
        removed = self.purge_orphan_stats()
        with self._cursor() as cur:
            cur.execute(
                """DELETE FROM PING_STATS_HOURLY
                   WHERE HOUR_START < ? AND HOST_ID IN (SELECT ID FROM HOST)""",
                (cutoff,),
            )
            removed += cur.rowcount
        return removed

    # --- Import / export ---
    def export_hosts_json(self) -> list[dict[str, Any]]:
        return [
            {
                "address": h.address,
                "display_name": h.display_name,
                "enabled": h.enabled,
                "sort_order": h.sort_order,
            }
            for h in self.load_hosts()
        ]

    def import_hosts_json(self, items: list[dict[str, Any]]) -> int:
        count = 0
        hosts = self.load_hosts()
        next_order = max((h.sort_order for h in hosts), default=0) + 1
        for item in items:
            address = str(item.get("address", "")).strip()
            if not address:
                continue
            self.insert_host(
                Host(
                    id=0,
                    address=address,
                    display_name=str(item.get("display_name", "")),
                    enabled=bool(item.get("enabled", True)),
                    sort_order=int(item.get("sort_order", next_order)),
                )
            )
            next_order += 1
            count += 1
        return count
