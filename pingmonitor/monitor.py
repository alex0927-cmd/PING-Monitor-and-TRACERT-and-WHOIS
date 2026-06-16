from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable, Optional

from pingmonitor.database import Database
from pingmonitor.models import ConnectionQuality, Host, HostSnapshot, classify_latency
from pingmonitor.ping_engine import HostPingThread, PingResult


class HostManager:
    def __init__(self, db: Database, on_snapshot: Callable[[HostSnapshot], None]) -> None:
        self.db = db
        self.on_snapshot = on_snapshot
        self._hosts: dict[int, Host] = {}
        self._snapshots: dict[int, HostSnapshot] = {}
        self._threads: dict[int, HostPingThread] = {}
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._global_paused = False
        self._purge_thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self.reload_hosts()
        threading.Thread(target=self._purge_once, daemon=True, name="purge-stats").start()
        self._purge_thread = threading.Thread(target=self._purge_loop, daemon=True, name="purge-loop")
        self._purge_thread.start()

    def _purge_once(self) -> None:
        try:
            self.db.purge_old_stats()
        except Exception:
            pass

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            threads = list(self._threads.values())
            self._threads.clear()
        for thread in threads:
            thread.join(timeout=0.5)

    def reload_hosts(self) -> None:
        with self._lock:
            hosts = {h.id: h for h in self.db.load_hosts()}
            for hid in list(self._threads):
                if hid not in hosts:
                    self._stop_thread(hid)
            for host in hosts.values():
                self._hosts[host.id] = host
                if host.id not in self._snapshots:
                    self._snapshots[host.id] = HostSnapshot(host_id=host.id)
                if host.enabled and host.id not in self._threads:
                    self._start_thread(host)
                elif (not host.enabled) and host.id in self._threads:
                    self._stop_thread(host.id)
                elif host.id in self._threads:
                    self._threads[host.id].address = host.address
            self._hosts = hosts

    def get_snapshot(self, host_id: int) -> HostSnapshot:
        return self._snapshots.get(host_id, HostSnapshot(host_id=host_id))

    def get_all_snapshots(self) -> list[HostSnapshot]:
        return [self._snapshots[hid] for hid in sorted(self._snapshots)]

    def pause_all(self, paused: bool) -> None:
        self._global_paused = paused
        self.db.pause_all_hosts(paused)
        with self._lock:
            for host in self._hosts.values():
                host.paused = paused

    @property
    def global_paused(self) -> bool:
        return self._global_paused

    def set_host_paused(self, host_id: int, paused: bool) -> None:
        self.db.set_host_paused(host_id, paused)
        with self._lock:
            if host_id in self._hosts:
                self._hosts[host_id].paused = paused
            if not paused:
                self._global_paused = False
            elif all(h.paused for h in self._hosts.values()) and self._hosts:
                self._global_paused = True

    def _is_paused(self, host_id: int) -> bool:
        host = self._hosts.get(host_id)
        return self._global_paused or (host.paused if host else True)

    def _start_thread(self, host: Host) -> None:
        interval = self.db.get_int_setting("PING_INTERVAL", 1000)
        timeout = self.db.get_int_setting("TIMEOUT", 1000)
        thread = HostPingThread(
            host.id,
            host.address,
            interval,
            timeout,
            self._handle_result,
            self._stop,
            lambda hid=host.id: self._is_paused(hid),
        )
        self._threads[host.id] = thread
        thread.start()

    def _stop_thread(self, host_id: int) -> None:
        thread = self._threads.pop(host_id, None)
        if thread:
            thread.join(timeout=2)

    def _thresholds(self, host: Host) -> tuple[int, int, int]:
        if host.use_custom_settings:
            return host.threshold_good, host.threshold_degraded, host.threshold_critical
        return (
            self.db.get_int_setting("THRESHOLD_GOOD", 50),
            self.db.get_int_setting("THRESHOLD_DEGRADED", 200),
            self.db.get_int_setting("THRESHOLD_CRITICAL", 500),
        )

    def _handle_result(self, host_id: int, result: PingResult) -> None:
        host = self._hosts.get(host_id)
        if not host:
            return
        good, degraded, critical = self._thresholds(host)
        quality = classify_latency(
            result.latency_ms,
            success=result.success,
            good=good,
            degraded=degraded,
            critical=critical,
        )
        prev = self._snapshots.get(host_id, HostSnapshot(host_id=host_id))
        snapshot = HostSnapshot(
            host_id=host_id,
            quality=quality,
            latency_ms=result.latency_ms,
            packet_loss=0.0 if result.success else 100.0,
            last_check=datetime.now(),
            last_error=result.error,
        )
        self._snapshots[host_id] = snapshot
        self._record_stats(host_id, result)
        self.on_snapshot(snapshot, prev)

    def _record_stats(self, host_id: int, result: PingResult) -> None:
        hour = datetime.now().strftime("%Y-%m-%d %H:00:00")
        self.db.upsert_hourly_stat(
            host_id,
            hour,
            sample_count=1,
            success_count=1 if result.success else 0,
            latency_sum=result.latency_ms if result.success and result.latency_ms is not None else None,
            latency_min=result.latency_ms if result.success else None,
            latency_max=result.latency_ms if result.success else None,
        )

    def _purge_loop(self) -> None:
        while not self._stop.wait(3600):
            self.db.purge_old_stats()

    def apply_settings(self) -> None:
        """Restart workers when interval/timeout changes."""
        with self._lock:
            for hid in list(self._threads):
                self._stop_thread(hid)
            for host in self._hosts.values():
                if host.enabled:
                    self._start_thread(host)
