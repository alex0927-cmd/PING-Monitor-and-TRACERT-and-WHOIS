"""Smoke test: instantiate Flet UI without starting the event loop."""

from __future__ import annotations

import asyncio
import sys


class _Window:
    minimized = False
    on_event = None

    def destroy(self) -> None:
        pass


class _FakePage:
    def __init__(self) -> None:
        self.overlay: list = []
        self.controls: list = []
        self.appbar = None
        self.window = _Window()
        self.theme_mode = None
        self.theme = None
        self.dark_theme = None
        self.bgcolor = None
        self.padding = 0
        self.title = ""
        self.on_disconnect = None
        self._dialogs: list = []

    def add(self, *controls) -> None:
        self.controls.extend(controls)

    def update(self) -> None:
        pass

    def run_task(self, coro) -> None:
        if asyncio.iscoroutine(coro):
            asyncio.get_event_loop().run_until_complete(coro)

    def show_dialog(self, dialog) -> None:
        self._dialogs.append(dialog)

    def pop_dialog(self):
        return self._dialogs.pop() if self._dialogs else None


def main() -> int:
    from pingmonitor.address_info import AddressDetails, gather_address_details
    from pingmonitor.gui.flet_app import PingMonitorFlet
    from pingmonitor.privacy import NO_TELEMETRY, PRIVACY_STATEMENT_UK

    assert NO_TELEMETRY is True
    assert "телеметр" in PRIVACY_STATEMENT_UK.lower() or "метрик" in PRIVACY_STATEMENT_UK.lower()

    details = gather_address_details(
        "127.0.0.1",
        include_whois=False,
        include_trace=False,
        ping_line="test",
        stats_line="test stats",
    )
    assert isinstance(details, AddressDetails)
    lines = details.as_report_lines()
    assert any("127.0.0.1" in line for line in lines)

    page = _FakePage()
    PingMonitorFlet(page)
    print("SMOKE OK: PingMonitorFlet initialized")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"SMOKE FAIL: {exc}", file=sys.stderr)
        raise
