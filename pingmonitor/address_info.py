"""Локальна та опційна (WHOIS) інформація про адресу. Без сторонніх API."""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import Optional

from pingmonitor.ping_engine import PingProvider, RouteTracer

# Коротка перевірка доступу в Інтернет — лише за запитом користувача (ICMP).
_INTERNET_PROBE = "1.1.1.1"
_WHOIS_TIMEOUT = 8.0
_WHOIS_MAX_BYTES = 64_000


@dataclass
class AddressDetails:
    query: str
    internet_available: bool = False
    resolved_ips: list[str] = field(default_factory=list)
    reverse_names: list[str] = field(default_factory=list)
    forward_names: list[str] = field(default_factory=list)
    is_private: Optional[bool] = None
    ping_snapshot: str = ""
    stats_summary: str = ""
    whois_text: str = ""
    trace_preview: list[tuple[int, str, Optional[int]]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_report_lines(self) -> list[str]:
        lines = [f"Адреса: {self.query}", ""]
        lines.append("=== Локальна інформація ===")
        if self.resolved_ips:
            lines.append("IP: " + ", ".join(self.resolved_ips))
        else:
            lines.append("IP: не вдалося резолвити через DNS")
        if self.forward_names:
            lines.append("DNS (пряме): " + ", ".join(self.forward_names))
        if self.reverse_names:
            lines.append("DNS (зворотне): " + ", ".join(self.reverse_names))
        if self.is_private is not None:
            lines.append("Приватна адреса: " + ("так" if self.is_private else "ні"))
        if self.ping_snapshot:
            lines.append(self.ping_snapshot)
        if self.stats_summary:
            lines.append(self.stats_summary)
        if self.trace_preview:
            lines.append("")
            lines.append("Маршрут (скорочено, перші 8 hop):")
            for hop, addr, lat in self.trace_preview[:8]:
                ms = f"{lat} мс" if lat is not None else "—"
                lines.append(f"  {hop}. {addr}  ({ms})")
        lines.append("")
        lines.append("=== Доступ в Інтернет ===")
        lines.append(
            "Є доступ до зовнішньої мережі (перевірка ICMP)."
            if self.internet_available
            else "Немає доступу в Інтернет або мережа ізольована."
        )
        if self.internet_available and self.whois_text:
            lines.append("")
            lines.append("=== WHOIS (публічний реєстр, лише за вашим запитом) ===")
            lines.append(self.whois_text.strip())
        elif self.internet_available and not self.whois_text:
            lines.append("")
            lines.append("WHOIS: дані недоступні для цієї адреси.")
        elif not self.internet_available:
            lines.append("")
            lines.append(
                "Розширена інформація (WHOIS) недоступна без доступу в Інтернет. "
                "Локальні дані вище — усе, що програма може показати в ізольованій мережі."
            )
        for note in self.notes:
            lines.append("")
            lines.append(note)
        return lines


def check_internet_available(timeout_ms: int = 1500) -> bool:
    """ICMP до публічної адреси; викликати лише за дією користувача."""
    result = PingProvider.ping(_INTERNET_PROBE, timeout_ms)
    return result.success


def _resolve_local(query: str) -> tuple[list[str], list[str], list[str], Optional[bool]]:
    ips: list[str] = []
    forward: list[str] = []
    reverse: list[str] = []
    is_private: Optional[bool] = None

    try:
        for family, _, _, _, sockaddr in socket.getaddrinfo(query, None, type=socket.SOCK_STREAM):
            if family == socket.AF_INET:
                ip = sockaddr[0]
                if ip not in ips:
                    ips.append(ip)
    except socket.gaierror:
        pass

    if not ips:
        try:
            ipaddress.ip_address(query)
            ips = [query]
        except ValueError:
            return ips, forward, reverse, is_private

    for ip in ips:
        try:
            is_private = ipaddress.ip_address(ip).is_private
        except ValueError:
            pass
        try:
            host, aliases, _ = socket.gethostbyaddr(ip)
            if host and host not in reverse:
                reverse.append(host)
            for alias in aliases:
                if alias and alias not in reverse:
                    reverse.append(alias)
        except (socket.herror, socket.gaierror, OSError):
            pass

    if not ips:
        try:
            host, aliases, ips_raw = socket.gethostbyname_ex(query)
            if host:
                forward.append(host)
            forward.extend(a for a in aliases if a not in forward)
            for ip in ips_raw:
                if ip not in ips:
                    ips.append(ip)
        except (socket.herror, socket.gaierror, OSError):
            pass

    return ips, forward, reverse, is_private


def _whois_query(server: str, query: str) -> str:
    payload = (query.strip() + "\r\n").encode("utf-8", errors="replace")
    with socket.create_connection((server, 43), timeout=_WHOIS_TIMEOUT) as sock:
        sock.sendall(payload)
        chunks: list[bytes] = []
        total = 0
        while total < _WHOIS_MAX_BYTES:
            block = sock.recv(4096)
            if not block:
                break
            chunks.append(block)
            total += len(block)
    return b"".join(chunks).decode("utf-8", errors="replace")


_REFERRAL_RE = re.compile(r"(?i)refer:\s*(\S+)")


def fetch_whois(query: str, ips: list[str]) -> str:
    """WHOIS через TCP :43 до публічних реєстрів (без HTTP API)."""
    target = ips[0] if ips else query
    try:
        ipaddress.ip_address(target)
        q = target
    except ValueError:
        q = query

    try:
        text = _whois_query("whois.iana.org", q)
    except OSError:
        return ""

    refer = _REFERRAL_RE.search(text)
    if refer:
        try:
            text = _whois_query(refer.group(1).strip(), q)
        except OSError:
            pass
    return text[:12000]


def gather_address_details(
    query: str,
    *,
    include_whois: bool = True,
    include_trace: bool = False,
    ping_line: str = "",
    stats_line: str = "",
) -> AddressDetails:
    q = (query or "").strip()
    info = AddressDetails(query=q, ping_snapshot=ping_line, stats_summary=stats_line)

    if not q:
        info.notes.append("Адреса не вказана.")
        return info

    info.resolved_ips, info.forward_names, info.reverse_names, info.is_private = _resolve_local(q)

    info.internet_available = check_internet_available()

    if include_whois and info.internet_available:
        if info.is_private:
            info.notes.append("WHOIS для приватних (RFC1918) адрес недоступний — це очікувано.")
        else:
            info.whois_text = fetch_whois(q, info.resolved_ips)

    if include_trace:
        try:
            info.trace_preview = RouteTracer.trace(q, max_hops=8)
        except OSError:
            pass

    return info
