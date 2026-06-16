from __future__ import annotations

import platform
import threading
import winsound
from typing import Callable, Optional

from pingmonitor.database import Database
from pingmonitor.models import ConnectionQuality, HostSnapshot


class AlertService:
    def __init__(self, db: Database, notify_callback: Optional[Callable[[str, str], None]] = None) -> None:
        self.db = db
        self.notify_callback = notify_callback
        self._last_quality: dict[int, ConnectionQuality] = {}

    def handle_snapshot(self, snapshot: HostSnapshot, previous: HostSnapshot, host_title: str) -> None:
        s = self.db.get_all_settings()
        if s.get("ALERT_NOTIFICATIONS", "1") not in ("1", "true", "True", "yes"):
            self._last_quality[snapshot.host_id] = snapshot.quality
            return

        prev_q = self._last_quality.get(snapshot.host_id, previous.quality)
        cur_q = snapshot.quality
        self._last_quality[snapshot.host_id] = cur_q

        if prev_q == cur_q:
            return

        if cur_q == ConnectionQuality.OFFLINE and s.get("ALERT_ON_OFFLINE", "1") in ("1", "true", "True", "yes"):
            self._alert(host_title, f"{host_title} — офлайн", snapshot.last_error or "Немає відповіді", settings=s)
        elif cur_q in (ConnectionQuality.DEGRADED, ConnectionQuality.CRITICAL) and prev_q == ConnectionQuality.GOOD:
            if s.get("ALERT_ON_DEGRADED", "1") in ("1", "true", "True", "yes"):
                lat = snapshot.latency_ms if snapshot.latency_ms is not None else "?"
                self._alert(host_title, f"{host_title} — погіршення", f"Затримка: {lat} мс", settings=s)
        elif cur_q == ConnectionQuality.GOOD and prev_q in (
            ConnectionQuality.OFFLINE,
            ConnectionQuality.DEGRADED,
            ConnectionQuality.CRITICAL,
        ):
            if s.get("ALERT_ON_RECOVERY", "1") in ("1", "true", "True", "yes"):
                lat = snapshot.latency_ms if snapshot.latency_ms is not None else "?"
                self._alert(host_title, f"{host_title} — відновлено", f"Затримка: {lat} мс", settings=s)

    def _alert(self, host_title: str, title: str, message: str, *, settings: dict[str, str] | None = None) -> None:
        s = settings or self.db.get_all_settings()
        if s.get("ALERT_SOUNDS", "0") in ("1", "true", "True", "yes") and platform.system() == "Windows":
            sound_file = s.get("ALERT_SOUND_FILE", "").strip()
            threading.Thread(
                target=self._play_sound,
                args=(sound_file,),
                daemon=True,
            ).start()
        if self.notify_callback:
            self.notify_callback(title, message)

    @staticmethod
    def _play_sound(path: str) -> None:
        try:
            if path:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            else:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

    def test_notification(self) -> None:
        if self.notify_callback:
            self.notify_callback("Ping Monitor", "Тестове сповіщення")
