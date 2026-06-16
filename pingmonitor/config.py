from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Ping Monitor"
APP_VERSION = "1.0.1"

ABOUT_TEXT_UK = (
    "Моніторинг хостів через ICMP ping.\n"
    "Трасування маршруту, графіки, сповіщення.\n\n"
    "Без телеметрії — усі дані лише на вашому ПК.\n"
    "Статистика зберігається локально в SQLite."
)

# Максимум історії ping-статистики для хостів, що ще є в списку.
MAX_HISTORY_DAYS = 365
# Скільки днів показувати на графіках (повна історія лишається в БД).
CHART_DISPLAY_DAYS = 7

DEFAULT_SETTINGS: dict[str, str] = {
    "START_MINIMISED": "0",
    "MINIMISE_TO_TRAY": "1",
    "PING_INTERVAL": "1000",
    "TIMEOUT": "1000",
    "DATA_RETENTION_DAYS": str(MAX_HISTORY_DAYS),
    "THRESHOLD_GOOD": "50",
    "THRESHOLD_DEGRADED": "200",
    "THRESHOLD_CRITICAL": "500",
    "ALERT_NOTIFICATIONS": "1",
    "ALERT_SOUNDS": "0",
    "ALERT_ON_OFFLINE": "1",
    "ALERT_ON_DEGRADED": "1",
    "ALERT_ON_RECOVERY": "1",
    "ALERT_SOUND_FILE": "",
    "LANGUAGE": "uk",
    "THEME_MODE": "dark",
}


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def database_path() -> Path:
    base = app_dir()
    local = base / "PingMonitor.db"
    parent = base.parent / "PingMonitor.db"
    if parent.exists() and not local.exists():
        return parent
    return local


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", app_dir()))
    candidate = base / name
    if candidate.exists():
        return candidate
    return app_dir() / name


def ensure_app_dir() -> Path:
    path = app_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path
