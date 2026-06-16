from __future__ import annotations

import platform
import re
import subprocess
import threading
from dataclasses import dataclass
from typing import Optional

CREATE_NO_WINDOW = 0x08000000 if platform.system() == "Windows" else 0


@dataclass
class PingResult:
    success: bool
    latency_ms: Optional[int] = None
    error: str = ""


class PingProvider:
    """ICMP ping via system ping command (Windows/Linux)."""

    _LATENCY_RE = re.compile(r"(?:time[=<])(\d+)\s*ms", re.IGNORECASE)

    @classmethod
    def ping(cls, address: str, timeout_ms: int = 1000) -> PingResult:
        system = platform.system()
        try:
            if system == "Windows":
                cmd = ["ping", "-n", "1", "-w", str(timeout_ms), address]
            else:
                secs = max(1, timeout_ms // 1000)
                cmd = ["ping", "-c", "1", "-W", str(secs), address]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=max(2, timeout_ms / 1000 + 2),
                creationflags=CREATE_NO_WINDOW,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode == 0:
                latency = cls._parse_latency(output)
                return PingResult(success=True, latency_ms=latency)
            return PingResult(success=False, error=cls._summarize_failure(output, address))
        except subprocess.TimeoutExpired:
            return PingResult(success=False, error="Таймаут")
        except Exception as exc:  # noqa: BLE001
            return PingResult(success=False, error=str(exc))

    @classmethod
    def _parse_latency(cls, output: str) -> Optional[int]:
        match = cls._LATENCY_RE.search(output)
        if match:
            return int(match.group(1))
        if "time<1ms" in output.lower():
            return 0
        return None

    @classmethod
    def _summarize_failure(cls, output: str, address: str) -> str:
        lower = output.lower()
        if "could not find host" in lower or "could not resolve" in lower:
            return f"Хост не знайдено: {address}"
        if "request timed out" in lower or "timed out" in lower:
            return "Таймаут"
        if "destination host unreachable" in lower:
            return "Хост недоступний"
        if "general failure" in lower:
            return "Загальна помилка ping"
        return "Ping невдалий"


class RouteTracer:
    _HOP_RE = re.compile(
        r"^\s*(\d+)\s+(?:<?(\d+\.\d+\.\d+\.\d+|\*|[\w\.-]+)>?)\s+.*?(\d+)\s*ms",
        re.IGNORECASE,
    )
    _WIN_HOP_RE = re.compile(r"^\s*(\d+)\s+")
    _WIN_ADDR_RE = re.compile(r"(\d+\.\d+\.\d+\.\d+|\*)\s*$")
    _WIN_LAT_RE = re.compile(r"(\d+)\s*ms", re.IGNORECASE)

    @classmethod
    def trace(cls, address: str, max_hops: int = 30) -> list[tuple[int, str, Optional[int]]]:
        system = platform.system()
        hops: list[tuple[int, str, Optional[int]]] = []
        try:
            if system == "Windows":
                cmd = ["tracert", "-d", "-h", str(max_hops), address]
            else:
                cmd = ["traceroute", "-n", "-m", str(max_hops), address]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                creationflags=CREATE_NO_WINDOW,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            hops = cls._parse_windows(output) if system == "Windows" else cls._parse_unix(output)
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass
        return hops

    @classmethod
    def _parse_windows(cls, output: str) -> list[tuple[int, str, Optional[int]]]:
        hops: list[tuple[int, str, Optional[int]]] = []
        for line in output.splitlines():
            m = cls._WIN_HOP_RE.match(line)
            if not m:
                continue
            hop = int(m.group(1))
            rest = line[m.end() :].strip()
            addr_match = cls._WIN_ADDR_RE.search(rest)
            addr = addr_match.group(1) if addr_match else "*"
            lat_match = cls._WIN_LAT_RE.search(rest)
            latency = int(lat_match.group(1)) if lat_match else None
            hops.append((hop, addr, latency))
        return hops

    @classmethod
    def _parse_unix(cls, output: str) -> list[tuple[int, str, Optional[int]]]:
        hops: list[tuple[int, str, Optional[int]]] = []
        for line in output.splitlines():
            m = cls._HOP_RE.match(line)
            if m:
                hops.append((int(m.group(1)), m.group(2), int(m.group(3))))
        return hops


class HostPingThread:
    """Background ping loop for a single host."""

    def __init__(
        self,
        host_id: int,
        address: str,
        interval_ms: int,
        timeout_ms: int,
        on_result,
        stop_event: threading.Event,
        is_paused,
    ) -> None:
        self.host_id = host_id
        self.address = address
        self.interval_ms = interval_ms
        self.timeout_ms = timeout_ms
        self.on_result = on_result
        self._stop = stop_event
        self._is_paused = is_paused
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"ping-{host_id}")

    def start(self) -> None:
        self._thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        self._thread.join(timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self._is_paused() and not self._stop.is_set():
                result = PingProvider.ping(self.address, self.timeout_ms)
                if not self._stop.is_set():
                    self.on_result(self.host_id, result)
            if self._stop.wait(self.interval_ms / 1000.0):
                break
