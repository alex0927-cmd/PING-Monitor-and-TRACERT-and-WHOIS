"""Ping Monitor — Flet (Flutter / Material 3) UI."""

from __future__ import annotations

import json
import sys
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

import flet as ft
import flet_charts as fch

from pingmonitor.address_info import gather_address_details
from pingmonitor.alerts import AlertService
from pingmonitor.config import APP_NAME, APP_VERSION, CHART_DISPLAY_DAYS, MANUAL_URL, MAX_HISTORY_DAYS, ensure_app_dir
from pingmonitor.database import Database
from pingmonitor.privacy import PRIVACY_STATEMENT_UK
from pingmonitor.gui.flet_compat import border_all, close_dialog, open_dialog, pad
from pingmonitor.gui.flet_toast import ToastStack
from pingmonitor.gui.flet_theme import (
    FLUTTER,
    apply_flutter_theme,
    flutter_card,
    filled_button,
    tonal_button,
    text_button,
    section_title,
    status_color,
    status_icon,
    theme_setting_from_mode,
    theme_mode_from_setting,
    toolbar_surface,
)
from pingmonitor.models import ConnectionQuality, Host, HostSnapshot, HourlyStat
from pingmonitor.monitor import HostManager
from pingmonitor.ping_engine import RouteTracer


class PingMonitorFlet:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        ensure_app_dir()
        self.db = Database()
        self._selected_id: Optional[int] = None
        self._live_latency: list[int] = []
        self._max_live = 120
        self._chart_update_interval = 0.3
        self._next_chart_update = 0.0
        self._monitor_started = False
        self._trace_busy = False
        self._details_busy = False
        self._trace_selected_id: Optional[int] = None
        self._trace_hops: list[tuple[int, str, Optional[int]]] = []
        self._trace_detail_address: Optional[str] = None
        self._trace_detail_busy = False

        self.latency_chart = fch.LineChart(
            data_series=[],
            border=ft.Border(
                left=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
            ),
            left_axis=fch.ChartAxis(label_size=48, title=ft.Text("мс", size=11)),
            bottom_axis=fch.ChartAxis(label_size=36),
            min_y=0,
            max_y=200,
            expand=True,
            height=280,
        )
        self.uptime_chart = fch.BarChart(
            groups=[],
            border=ft.Border(
                left=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
            ),
            left_axis=fch.ChartAxis(label_size=48, title=ft.Text("%", size=11)),
            bottom_axis=fch.ChartAxis(label_size=36),
            expand=True,
            height=280,
        )
        self.host_list = ft.ListView(expand=True, spacing=6, padding=0)
        self.trace_host_list = ft.ListView(expand=True, spacing=6, padding=0)
        self.trace_target = ft.Text("Оберіть хост", size=15, weight=ft.FontWeight.W_500)
        self.trace_status = ft.Text(
            "Натисніть «Трасувати» для запуску tracert",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        self.trace_hop_list = ft.ListView(expand=True, spacing=2, padding=0, auto_scroll=False)
        self.trace_address_field = ft.TextField(
            label="Адреса (IP / DNS)",
            hint_text="Або оберіть хост зліва",
            expand=True,
        )
        self.trace_btn = filled_button(
            "Трасувати",
            ft.Icons.ROUTE,
            on_click=lambda _e: self._run_trace(),
        )
        self.trace_detail_title = ft.Text("Деталі адреси", size=15, weight=ft.FontWeight.W_500)
        self.trace_detail_hint = ft.Text(
            "Оберіть hop і натисніть «Деталі»",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        self.trace_detail_btn = tonal_button(
            "Деталі",
            ft.Icons.INFO_OUTLINE,
            on_click=lambda _e: self._load_trace_address_details(),
        )
        self.trace_detail_btn.disabled = True
        self.trace_detail_field = ft.TextField(
            value="",
            multiline=True,
            read_only=True,
            text_size=12,
            border=ft.InputBorder.NONE,
            filled=True,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            expand=True,
            min_lines=1,
        )
        self.status_bar = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.graph_title = ft.Text("Оберіть хост", size=15, weight=ft.FontWeight.W_500)
        self.graph_stats = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.pause_all_btn = tonal_button(
            "Пауза всі",
            icon=ft.Icons.PAUSE_CIRCLE_OUTLINE,
            on_click=lambda _e: self._pause_all(),
        )

        self.alert_service = AlertService(self.db, notify_callback=self._snack)
        self.manager = HostManager(self.db, on_snapshot=self._on_snapshot)
        self._shutting_down = False

        apply_flutter_theme(page, theme_mode=self.db.get_setting("THEME_MODE", "dark"))
        self._setup_appbar()
        self.toasts = ToastStack(page)
        page.add(self._build_body())
        self._bind_shutdown()

        self._refresh_hosts()
        page.run_task(self._start_monitor)
        if self.db.get_bool_setting("START_MINIMISED"):
            page.window.minimized = True

    async def _start_monitor(self) -> None:
        if self._monitor_started or self._shutting_down:
            return
        self._monitor_started = True
        self.manager.start()

    def _setup_appbar(self) -> None:
        self.page.appbar = ft.AppBar(
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.NETWORK_PING, color=ft.Colors.PRIMARY),
                    ft.Text(APP_NAME, weight=ft.FontWeight.W_600, size=20),
                ],
                spacing=10,
            ),
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            actions=[
                ft.IconButton(
                    icon=ft.Icons.LIGHT_MODE if self.page.theme_mode == ft.ThemeMode.DARK else ft.Icons.DARK_MODE,
                    tooltip="Світла тема" if self.page.theme_mode == ft.ThemeMode.DARK else "Темна тема",
                    on_click=lambda _e: self._toggle_theme(),
                ),
                ft.IconButton(
                    icon=ft.Icons.REFRESH,
                    tooltip="Оновити",
                    on_click=lambda _e: self._refresh_hosts(),
                ),
                ft.IconButton(
                    icon=ft.Icons.SETTINGS_OUTLINED,
                    tooltip="Налаштування",
                    on_click=lambda _e: self._open_settings(),
                ),
                ft.PopupMenuButton(
                    icon=ft.Icons.MORE_VERT,
                    items=[
                        ft.PopupMenuItem(content="Імпорт JSON", icon=ft.Icons.UPLOAD_FILE, on_click=lambda _e: self._import_hosts()),
                        ft.PopupMenuItem(content="Експорт JSON", icon=ft.Icons.DOWNLOAD, on_click=lambda _e: self._export_hosts()),
                        ft.PopupMenuItem(),
                        ft.PopupMenuItem(content="Тест сповіщення", icon=ft.Icons.NOTIFICATIONS_ACTIVE, on_click=lambda _e: self.alert_service.test_notification()),
                                ft.PopupMenuItem(content="Політика приватності", icon=ft.Icons.SHIELD_OUTLINED, on_click=lambda _e: self._open_privacy()),
                                ft.PopupMenuItem(),
                                ft.PopupMenuItem(content="Про програму", icon=ft.Icons.INFO_OUTLINE, on_click=lambda _e: self._open_about()),
                        ft.PopupMenuItem(),
                        ft.PopupMenuItem(content="Вихід", icon=ft.Icons.EXIT_TO_APP, on_click=lambda _e: self._exit_app()),
                    ],
                ),
            ],
        )

    def _build_body(self) -> ft.Control:
        self.chart_tabs = ft.Tabs(
            length=2,
            selected_index=0,
            animation_duration=200,
            expand=True,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab(label="Затримка", icon=ft.Icons.SHOW_CHART),
                            ft.Tab(label="Доступність", icon=ft.Icons.BAR_CHART),
                        ],
                    ),
                    ft.TabBarView(
                        expand=True,
                        controls=[
                            ft.Container(content=self.latency_chart, padding=pad(top=8, left=4, right=8, bottom=4)),
                            ft.Container(content=self.uptime_chart, padding=pad(top=8, left=4, right=8, bottom=4)),
                        ],
                    ),
                ],
            ),
        )
        self.main_tabs = ft.Tabs(
            length=2,
            selected_index=0,
            animation_duration=200,
            expand=True,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab(label="Моніторинг", icon=ft.Icons.MONITOR_HEART_OUTLINED),
                            ft.Tab(label="Трасування", icon=ft.Icons.ROUTE),
                        ],
                    ),
                    ft.TabBarView(
                        expand=True,
                        controls=[
                            self._build_monitor_tab(),
                            self._build_trace_tab(),
                        ],
                    ),
                ],
            ),
        )
        return ft.Column(
            [
                ft.Container(content=self.main_tabs, expand=True),
                ft.Container(
                    content=self.status_bar,
                    padding=pad(left=16, top=8, right=16, bottom=10),
                    bgcolor=ft.Colors.SURFACE_CONTAINER,
                    border=ft.Border(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)),
                ),
            ],
            expand=True,
            spacing=0,
        )

    def _build_monitor_tab(self) -> ft.Control:
        return ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            filled_button("Додати хост", ft.Icons.ADD, on_click=lambda _e: self._open_host_dialog()),
                            ft.IconButton(
                                icon=ft.Icons.EDIT_OUTLINED,
                                tooltip="Редагувати",
                                on_click=lambda _e: self._open_host_dialog(edit=True),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.DELETE_OUTLINE,
                                tooltip="Видалити",
                                on_click=lambda _e: self._delete_host(),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.INFO_OUTLINE,
                                tooltip="Деталі адреси",
                                on_click=lambda _e: self._open_address_details(),
                            ),
                            ft.Container(expand=True),
                            self.pause_all_btn,
                        ],
                        spacing=4,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=pad(left=16, top=10, right=16, bottom=10),
                    bgcolor=toolbar_surface(),
                ),
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Container(
                                content=flutter_card(
                                    ft.Column(
                                        [section_title("Хости"), self.host_list],
                                        expand=True,
                                        spacing=8,
                                    ),
                                    expand=True,
                                ),
                                expand=2,
                            ),
                            ft.Container(
                                content=flutter_card(
                                    ft.Column(
                                        [
                                            ft.Row(
                                                [
                                                    self.graph_title,
                                                    ft.Container(expand=True),
                                                    self.graph_stats,
                                                ],
                                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                            ),
                                            self.chart_tabs,
                                        ],
                                        expand=True,
                                        spacing=8,
                                    ),
                                    expand=True,
                                ),
                                expand=3,
                            ),
                        ],
                        expand=True,
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    padding=pad(left=16, top=4, right=16, bottom=8),
                    expand=True,
                ),
            ],
            expand=True,
            spacing=0,
        )

    def _trace_panel(self, content: ft.Control, *, expand: bool = True) -> ft.Container:
        return ft.Container(
            content=content,
            padding=16,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border_radius=16,
            border=border_all(1, ft.Colors.OUTLINE_VARIANT),
            expand=expand,
        )

    def _trace_hop_header(self) -> ft.Control:
        label = ft.Text
        return ft.Container(
            padding=pad(left=8, right=8, bottom=6),
            content=ft.Row(
                [
                    ft.Container(width=36, content=label("#", weight=ft.FontWeight.W_600, size=12)),
                    ft.Container(expand=True, content=label("Адреса", weight=ft.FontWeight.W_600, size=12)),
                    ft.Container(
                        width=64,
                        content=label("мс", weight=ft.FontWeight.W_600, size=12, text_align=ft.TextAlign.RIGHT),
                    ),
                ],
                spacing=8,
            ),
        )

    def _build_trace_tab(self) -> ft.Control:
        route_panel = self._trace_panel(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.ROUTE, color=ft.Colors.PRIMARY, size=22),
                            ft.Column(
                                [self.trace_target, self.trace_status],
                                spacing=2,
                                expand=True,
                            ),
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                    self._trace_hop_header(),
                    ft.Container(
                        content=self.trace_hop_list,
                        expand=True,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                        border_radius=12,
                        padding=pad(left=4, top=4, right=4, bottom=4),
                    ),
                ],
                expand=True,
                spacing=10,
            ),
            expand=True,
        )
        details_panel = self._trace_panel(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Column(
                                [self.trace_detail_title, self.trace_detail_hint],
                                spacing=2,
                                expand=True,
                            ),
                            self.trace_detail_btn,
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                    ft.Container(
                        content=self.trace_detail_field,
                        expand=True,
                        border_radius=12,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    ),
                ],
                expand=True,
                spacing=10,
            ),
            expand=True,
        )
        hosts_panel = self._trace_panel(
            ft.Column(
                [section_title("Хости"), self.trace_host_list],
                expand=True,
                spacing=10,
            ),
            expand=False,
        )
        return ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [
                            self.trace_address_field,
                            self.trace_btn,
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=pad(left=16, top=10, right=16, bottom=10),
                    bgcolor=toolbar_surface(),
                ),
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Container(content=hosts_panel, width=248),
                            ft.Container(
                                content=ft.Row(
                                    [route_panel, details_panel],
                                    expand=True,
                                    spacing=12,
                                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                                ),
                                expand=True,
                            ),
                        ],
                        expand=True,
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    padding=pad(left=16, top=8, right=16, bottom=12),
                    expand=True,
                ),
            ],
            expand=True,
            spacing=0,
        )

    # --- UI updates from background thread ---
    def _on_snapshot(self, snapshot: HostSnapshot, previous: HostSnapshot) -> None:
        if self._shutting_down:
            return
        hosts = {h.id: h for h in self.db.load_hosts()}
        host = hosts.get(snapshot.host_id)
        title = host.title if host else str(snapshot.host_id)
        self.alert_service.handle_snapshot(snapshot, previous, title)

        async def _update() -> None:
            self._update_host_tile(snapshot, refresh_page=False)
            if self._selected_id == snapshot.host_id:
                if snapshot.latency_ms is not None:
                    self._live_latency.append(snapshot.latency_ms)
                    if len(self._live_latency) > self._max_live:
                        self._live_latency = self._live_latency[-self._max_live :]
                lat = f"{snapshot.latency_ms} мс" if snapshot.latency_ms is not None else "—"
                self.graph_stats.value = f"{snapshot.quality.label_uk}  •  {lat}"
                now = time.monotonic()
                if now >= self._next_chart_update:
                    self._next_chart_update = now + self._chart_update_interval
                    self._draw_charts()
                else:
                    self.graph_stats.update()
            else:
                self.host_list.update()

        self.page.run_task(_update)

    def _snack(self, title: str, message: str) -> None:
        self.toasts.show(title, message)

    def _select_host(self, host_id: int) -> None:
        """Вибір хоста без скидання графіків при повторному кліку."""
        if self._selected_id == host_id:
            return

        host = next((h for h in self.db.load_hosts() if h.id == host_id), None)
        if not host:
            return

        self._selected_id = host_id
        self._trace_selected_id = host_id
        self.trace_address_field.value = host.address
        self._live_latency.clear()
        snap = self.manager.get_snapshot(host_id)
        if snap.latency_ms is not None:
            self._live_latency.append(snap.latency_ms)

        self.graph_title.value = f"Графіки: {host.title}"
        lat = f"{snap.latency_ms} мс" if snap.latency_ms is not None else "—"
        self.graph_stats.value = f"{snap.quality.label_uk}  •  {lat}"
        self.trace_target.value = f"Маршрут: {host.title} ({host.address})"
        self._apply_selection_style()
        self._draw_charts()
        self.page.update()

    def _select_trace_host(self, host_id: int) -> None:
        host = next((h for h in self.db.load_hosts() if h.id == host_id), None)
        if not host:
            return
        self._trace_selected_id = host_id
        self._selected_id = host_id
        self.trace_address_field.value = host.address
        self.trace_target.value = f"Маршрут: {host.title} ({host.address})"
        self._apply_selection_style()
        self.page.update()

    def _apply_selection_style(self) -> None:
        hosts = self.db.load_hosts()
        for i, host in enumerate(hosts):
            selected = self._selected_id == host.id
            for lst in (self.host_list, self.trace_host_list):
                if i >= len(lst.controls):
                    continue
                ctrl = lst.controls[i]
                if isinstance(ctrl, ft.Container):
                    ctrl.border = border_all(2, ft.Colors.PRIMARY) if selected else border_all(1, ft.Colors.OUTLINE_VARIANT)
                    ctrl.bgcolor = FLUTTER["surface_high"] if selected else FLUTTER["surface"]

    def _patch_host_tile(self, ctrl: ft.Control, host: Host, snap: HostSnapshot, *, for_trace: bool = False) -> None:
        if not isinstance(ctrl, ft.Container) or not isinstance(ctrl.content, ft.ListTile):
            return
        tile = ctrl.content
        q = snap.quality.value
        lat = f"{snap.latency_ms} мс" if snap.latency_ms is not None else "—"
        if isinstance(tile.leading, ft.CircleAvatar):
            tile.leading.bgcolor = status_color(q)
            tile.leading.content = ft.Icon(status_icon(q), color=ft.Colors.WHITE, size=20)
        if isinstance(tile.title, ft.Text):
            tile.title.value = host.title
        if isinstance(tile.subtitle, ft.Text):
            tile.subtitle.value = (
                f"{host.address}  •  {snap.quality.label_uk}  •  {lat}"
                + ("" if for_trace else ("  •  пауза" if host.paused else ""))
            )
        if not for_trace and isinstance(tile.trailing, ft.Row) and tile.trailing.controls:
            btn = tile.trailing.controls[0]
            if isinstance(btn, ft.IconButton):
                btn.icon = ft.Icons.PAUSE if not host.paused else ft.Icons.PLAY_ARROW
                btn.tooltip = "Пауза" if not host.paused else "Відновити"
        selected = self._selected_id == host.id
        ctrl.border = border_all(2, ft.Colors.PRIMARY) if selected else border_all(1, ft.Colors.OUTLINE_VARIANT)
        ctrl.bgcolor = FLUTTER["surface_high"] if selected else FLUTTER["surface"]

    def _refresh_hosts(self) -> None:
        self.host_list.controls.clear()
        self.trace_host_list.controls.clear()
        for host in self.db.load_hosts():
            snap = self.manager.get_snapshot(host.id)
            self.host_list.controls.append(self._host_tile(host, snap, for_trace=False))
            self.trace_host_list.controls.append(self._host_tile(host, snap, for_trace=True))
        self._update_pause_label()
        self.status_bar.value = (
            f"Хостів: {len(self.host_list.controls)}  •  "
            f"Інтервал: {self.db.get_int_setting('PING_INTERVAL', 1000)} мс"
        )
        if self._selected_id:
            h = next((x for x in self.db.load_hosts() if x.id == self._selected_id), None)
            if h:
                self.graph_title.value = f"Графіки: {h.title}"
                self.trace_target.value = f"Маршрут: {h.title} ({h.address})"
                self.trace_address_field.value = h.address
                snap = self.manager.get_snapshot(h.id)
                lat = f"{snap.latency_ms} мс" if snap.latency_ms is not None else "—"
                self.graph_stats.value = f"{snap.quality.label_uk}  •  {lat}"
                self._draw_charts()
        else:
            self.graph_stats.value = ""
            self.latency_chart.data_series = []
            self.uptime_chart.groups = []
        self.page.update()

    def _host_tile(self, host: Host, snap: HostSnapshot, *, for_trace: bool = False) -> ft.Control:
        q = snap.quality.value
        lat = f"{snap.latency_ms} мс" if snap.latency_ms is not None else "—"
        selected = self._selected_id == host.id

        def on_click(_e) -> None:
            if for_trace:
                self._select_trace_host(host.id)
            else:
                self._select_host(host.id)

        def on_pause(e: ft.ControlEvent, hid: int = host.id, p: bool = not host.paused) -> None:
            self._toggle_pause(e, hid, p)

        trailing = None
        if not for_trace:
            trailing = ft.Row(
                [
                    ft.IconButton(
                        icon=ft.Icons.PAUSE if not host.paused else ft.Icons.PLAY_ARROW,
                        tooltip="Пауза" if not host.paused else "Відновити",
                        icon_size=20,
                        on_click=on_pause,
                    ),
                ],
                tight=True,
            )

        return ft.Container(
            content=ft.ListTile(
                leading=ft.CircleAvatar(
                    content=ft.Icon(status_icon(q), color=ft.Colors.WHITE, size=20),
                    bgcolor=status_color(q),
                    radius=20,
                ),
                title=ft.Text(host.title, weight=ft.FontWeight.W_600),
                subtitle=ft.Text(
                    f"{host.address}  •  {snap.quality.label_uk}  •  {lat}"
                    + ("" if for_trace else ("  •  пауза" if host.paused else "")),
                    size=12,
                ),
                trailing=trailing,
                on_click=on_click,
            ),
            border=border_all(2, ft.Colors.PRIMARY) if selected else border_all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=FLUTTER["card_radius"],
            bgcolor=FLUTTER["surface_high"] if selected else FLUTTER["surface"],
            ink=True,
        )

    def _update_host_tile(self, snapshot: HostSnapshot, *, refresh_page: bool = True) -> None:
        for i, host in enumerate(self.db.load_hosts()):
            if host.id == snapshot.host_id:
                if i < len(self.host_list.controls):
                    self._patch_host_tile(self.host_list.controls[i], host, snapshot)
                if i < len(self.trace_host_list.controls):
                    self._patch_host_tile(self.trace_host_list.controls[i], host, snapshot, for_trace=True)
                break
        if refresh_page:
            self.page.update()

    def _toggle_pause(self, e: ft.ControlEvent, host_id: int, paused: bool) -> None:
        self.manager.set_host_paused(host_id, paused)
        self._refresh_hosts()

    def _update_pause_label(self) -> None:
        hosts = self.db.load_hosts()
        all_paused = bool(hosts) and all(h.paused for h in hosts)
        self.pause_all_btn.content = "Відновити всі" if all_paused else "Пауза всі"
        self.pause_all_btn.icon = ft.Icons.PLAY_CIRCLE_OUTLINE if all_paused else ft.Icons.PAUSE_CIRCLE_OUTLINE

    def _pause_all(self) -> None:
        hosts = self.db.load_hosts()
        if not hosts:
            return
        all_paused = all(h.paused for h in hosts)
        self.manager.pause_all(not all_paused)
        self._refresh_hosts()

    def _hourly_stats(self, host_id: int) -> list[HourlyStat]:
        days = min(CHART_DISPLAY_DAYS, self.db.retention_days())
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:00:00")
        return self.db.load_hourly_stats(host_id, cutoff)

    def _draw_charts(self) -> None:
        if self._selected_id is None:
            self.latency_chart.data_series = []
            self.uptime_chart.groups = []
            self.page.update()
            return

        stats = self._hourly_stats(self._selected_id)
        good = self.db.get_int_setting("THRESHOLD_GOOD", 50)
        degraded = self.db.get_int_setting("THRESHOLD_DEGRADED", 200)

        hourly_vals = [s.avg_latency for s in stats if s.avg_latency is not None]
        live_vals = list(self._live_latency)
        all_vals = hourly_vals + live_vals
        y_max = max(max(all_vals) if all_vals else 100, degraded * 1.2, 50)

        points: list[fch.LineChartDataPoint] = []
        idx = 0
        for v in hourly_vals:
            points.append(fch.LineChartDataPoint(idx, float(v)))
            idx += 1
        for v in live_vals:
            points.append(fch.LineChartDataPoint(idx, float(v)))
            idx += 1

        self.latency_chart.max_y = y_max
        series = []
        if hourly_vals:
            series.append(
                fch.LineChartData(
                    color=ft.Colors.PRIMARY,
                    curved=True,
                    stroke_width=3,
                    points=points[: len(hourly_vals)],
                )
            )
        if live_vals:
            series.append(
                fch.LineChartData(
                    color=ft.Colors.TERTIARY,
                    curved=True,
                    stroke_width=2,
                    points=points[len(hourly_vals) :],
                )
            )
        self.latency_chart.data_series = series

        rods = []
        for i, s in enumerate(stats):
            uptime = 100.0 - s.loss_percent
            color = FLUTTER["good"] if uptime >= 95 else FLUTTER["degraded"] if uptime >= 80 else FLUTTER["offline"]
            rods.append(
                fch.BarChartGroup(
                    x=i,
                    rods=[fch.BarChartRod(from_y=0, to_y=uptime, width=12, color=color, border_radius=4)],
                )
            )
        self.uptime_chart.groups = rods
        self.uptime_chart.max_y = 100
        self.page.update()

    # --- Dialogs ---
    def _open_host_dialog(self, edit: bool = False) -> None:
        host: Optional[Host] = None
        if edit:
            if self._selected_id is None:
                self._snack("Хости", "Оберіть хост у списку")
                return
            host = next((h for h in self.db.load_hosts() if h.id == self._selected_id), None)
            if not host:
                return

        tf_address = ft.TextField(label="Адреса (IP / DNS)", value=host.address if host else "", autofocus=True)
        tf_name = ft.TextField(label="Назва", value=host.display_name if host else "")
        sw_enabled = ft.Switch(label="Увімкнено", value=host.enabled if host else True)
        sw_custom = ft.Switch(label="Власні пороги", value=host.use_custom_settings if host else False)
        sp_good = ft.TextField(label="Добре (мс)", value=str(host.threshold_good if host else self.db.get_int_setting("THRESHOLD_GOOD", 50)), width=120)
        sp_deg = ft.TextField(label="Погіршено (мс)", value=str(host.threshold_degraded if host else self.db.get_int_setting("THRESHOLD_DEGRADED", 200)), width=120)
        sp_crit = ft.TextField(label="Критично (мс)", value=str(host.threshold_critical if host else self.db.get_int_setting("THRESHOLD_CRITICAL", 500)), width=120)

        def save(_e) -> None:
            addr = (tf_address.value or "").strip()
            if not addr:
                return
            data = Host(
                id=host.id if host else 0,
                address=addr,
                display_name=(tf_name.value or "").strip(),
                enabled=sw_enabled.value,
                paused=host.paused if host else False,
                sort_order=host.sort_order if host else 0,
                created_at=host.created_at if host else "",
                use_custom_settings=sw_custom.value,
                threshold_good=int(sp_good.value or 50),
                threshold_degraded=int(sp_deg.value or 200),
                threshold_critical=int(sp_crit.value or 500),
            )
            if host:
                self.db.update_host(data)
            else:
                hosts = self.db.load_hosts()
                data.sort_order = max((h.sort_order for h in hosts), default=0) + 1
                self.db.insert_host(data)
            close_dialog(self.page, dlg)
            self.manager.reload_hosts()
            self._refresh_hosts()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Редагувати хост" if host else "Додати хост"),
            content=ft.Container(
                content=ft.Column(
                    [tf_address, tf_name, sw_enabled, sw_custom, ft.Row([sp_good, sp_deg, sp_crit], wrap=True)],
                    tight=True,
                    width=400,
                ),
                padding=pad(top=8),
            ),
            actions=[
                text_button("Скасувати", on_click=lambda _e: close_dialog(self.page, dlg)),
                filled_button("Зберегти", on_click=save),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        open_dialog(self.page, dlg)

    def _delete_host(self) -> None:
        if self._selected_id is None:
            self._snack("Хости", "Оберіть хост у списку")
            return
        host = next((h for h in self.db.load_hosts() if h.id == self._selected_id), None)
        if not host:
            return

        def confirm(_e) -> None:
            self.db.delete_host(host.id)
            self._selected_id = None
            close_dialog(self.page, dlg)
            self.manager.reload_hosts()
            self._refresh_hosts()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Видалити хост?"),
            content=ft.Text(f"{host.title} ({host.address})"),
            actions=[
                text_button("Скасувати", on_click=lambda _e: close_dialog(self.page, dlg)),
                filled_button("Видалити", on_click=confirm, style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR)),
            ],
        )
        open_dialog(self.page, dlg)

    def _theme_toggle_icon(self) -> str:
        return ft.Icons.LIGHT_MODE if self.page.theme_mode == ft.ThemeMode.DARK else ft.Icons.DARK_MODE

    def _theme_toggle_tooltip(self) -> str:
        return "Світла тема" if self.page.theme_mode == ft.ThemeMode.DARK else "Темна тема"

    def _sync_theme_button(self) -> None:
        if not self.page.appbar or not self.page.appbar.actions:
            return
        btn = self.page.appbar.actions[0]
        if isinstance(btn, ft.IconButton):
            btn.icon = self._theme_toggle_icon()
            btn.tooltip = self._theme_toggle_tooltip()

    def _apply_theme(self, mode: ft.ThemeMode) -> None:
        self.page.theme_mode = mode
        self.db.set_setting("THEME_MODE", theme_setting_from_mode(mode))
        self._sync_theme_button()
        self.page.update()

    def _toggle_theme(self) -> None:
        next_mode = (
            ft.ThemeMode.LIGHT
            if self.page.theme_mode == ft.ThemeMode.DARK
            else ft.ThemeMode.DARK
        )
        self._apply_theme(next_mode)

    def _open_settings(self) -> None:
        fields: dict[str, ft.Control] = {}
        rows = [
            ("Інтервал ping (мс)", "PING_INTERVAL", "1000"),
            ("Таймаут (мс)", "TIMEOUT", "1000"),
            ("Зберігання (днів, макс. 365)", "DATA_RETENTION_DAYS", str(MAX_HISTORY_DAYS)),
            ("Поріг добре (мс)", "THRESHOLD_GOOD", "50"),
            ("Поріг погіршено (мс)", "THRESHOLD_DEGRADED", "200"),
            ("Поріг критично (мс)", "THRESHOLD_CRITICAL", "500"),
        ]
        body: list[ft.Control] = []
        theme_seg = ft.SegmentedButton(
            selected=[self.db.get_setting("THEME_MODE", "dark")],
            segments=[
                ft.Segment(value="dark", label=ft.Text("Темна"), icon=ft.Icon(ft.Icons.DARK_MODE)),
                ft.Segment(value="light", label=ft.Text("Світла"), icon=ft.Icon(ft.Icons.LIGHT_MODE)),
            ],
        )
        fields["THEME_MODE"] = theme_seg
        body.append(ft.Text("Тема інтерфейсу", size=13, weight=ft.FontWeight.W_500))
        body.append(theme_seg)
        body.append(ft.Divider(height=8))

        for label, key, default in rows:
            tf = ft.TextField(label=label, value=self.db.get_setting(key, default), keyboard_type=ft.KeyboardType.NUMBER)
            fields[key] = tf
            body.append(tf)

        checks = [
            ("Запуск згорнутим", "START_MINIMISED"),
            ("Згортати в трей", "MINIMISE_TO_TRAY"),
            ("Сповіщення", "ALERT_NOTIFICATIONS"),
            ("Звуки", "ALERT_SOUNDS"),
            ("Офлайн", "ALERT_ON_OFFLINE"),
            ("Погіршення", "ALERT_ON_DEGRADED"),
            ("Відновлення", "ALERT_ON_RECOVERY"),
        ]
        for label, key in checks:
            sw = ft.Switch(label=label, value=self.db.get_bool_setting(key, key != "ALERT_SOUNDS"))
            fields[key] = sw
            body.append(sw)

        def apply(_e) -> None:
            for key, ctrl in fields.items():
                if key == "THEME_MODE" and isinstance(ctrl, ft.SegmentedButton):
                    selected = ctrl.selected[0] if ctrl.selected else "dark"
                    self.db.set_setting(key, selected)
                    self._apply_theme(theme_mode_from_setting(selected))
                elif isinstance(ctrl, ft.Switch):
                    self.db.set_setting(key, "1" if ctrl.value else "0")
                elif key == "DATA_RETENTION_DAYS":
                    days = min(max(int(ctrl.value or MAX_HISTORY_DAYS), 1), MAX_HISTORY_DAYS)
                    self.db.set_setting(key, str(days))
                else:
                    self.db.set_setting(key, str(ctrl.value))
            self.db.purge_old_stats()
            close_dialog(self.page, dlg)
            self.manager.apply_settings()
            self._refresh_hosts()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Налаштування"),
            content=ft.Container(ft.Column(body, scroll=ft.ScrollMode.AUTO, height=380, width=420), padding=8),
            actions=[
                text_button("Скасувати", on_click=lambda _e: close_dialog(self.page, dlg)),
                filled_button("Застосувати", on_click=apply),
            ],
        )
        open_dialog(self.page, dlg)

    def _open_about(self) -> None:
        dlg = ft.AlertDialog(
            title=ft.Text(APP_NAME),
            content=ft.Column(
                [
                    ft.Text(f"Версія {APP_VERSION} — Flet / Material 3"),
                    ft.Text("Моніторинг хостів через ICMP ping."),
                    ft.Text("Без телеметрії. Дані лише на вашому ПК.", color=ft.Colors.PRIMARY, size=12),
                    ft.Text(MANUAL_URL, color=ft.Colors.PRIMARY, size=12),
                ],
                tight=True,
            ),
            actions=[text_button("Закрити", on_click=lambda _e: close_dialog(self.page, dlg))],
        )
        open_dialog(self.page, dlg)

    def _open_privacy(self) -> None:
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Приватність і безпека"),
            content=ft.Container(
                content=ft.Text(PRIVACY_STATEMENT_UK, size=13, selectable=True),
                width=480,
                padding=8,
            ),
            actions=[text_button("Закрити", on_click=lambda _e: close_dialog(self.page, dlg))],
        )
        open_dialog(self.page, dlg)

    def _address_for_details(self, *, from_trace: bool) -> str:
        if from_trace:
            manual = (self.trace_address_field.value or "").strip()
            if manual:
                return manual
        if self._selected_id is not None:
            host = next((h for h in self.db.load_hosts() if h.id == self._selected_id), None)
            if host:
                return host.address
        return (self.trace_address_field.value or "").strip()

    def _host_context_lines(self, host_id: Optional[int]) -> tuple[str, str]:
        if host_id is None:
            return "", ""
        snap = self.manager.get_snapshot(host_id)
        ping_line = (
            f"Поточний ping: {snap.quality.label_uk}"
            + (f", {snap.latency_ms} мс" if snap.latency_ms is not None else "")
            + (f", {snap.last_error}" if snap.last_error else "")
        )
        stats = self._hourly_stats(host_id)
        if not stats:
            return ping_line, "Локальна статистика: ще немає накопичених даних."
        avgs = [s.avg_latency for s in stats if s.avg_latency is not None]
        losses = [s.loss_percent for s in stats]
        avg_txt = f"{sum(avgs) / len(avgs):.0f} мс" if avgs else "—"
        loss_txt = f"{sum(losses) / len(losses):.1f}%" if losses else "—"
        return ping_line, (
            f"Локальна статистика ({len(stats)} год): сер. затримка {avg_txt}, втрати {loss_txt}"
        )

    def _host_id_for_address(self, address: str) -> Optional[int]:
        needle = (address or "").strip().lower()
        if not needle:
            return None
        for host in self.db.load_hosts():
            if host.address.strip().lower() == needle:
                return host.id
        return None

    @staticmethod
    def _is_trace_address_clickable(address: str) -> bool:
        addr = (address or "").strip()
        return bool(addr) and addr not in {"*", "—", "-", "?"}

    def _clear_trace_detail_panel(self) -> None:
        self._trace_detail_address = None
        self.trace_detail_title.value = "Деталі адреси"
        self.trace_detail_hint.value = "Оберіть hop і натисніть «Деталі»"
        self.trace_detail_field.value = ""
        self.trace_detail_btn.disabled = True

    def _select_trace_address(self, address: str) -> None:
        addr = (address or "").strip()
        if not self._is_trace_address_clickable(addr):
            return
        self._trace_detail_address = addr
        self.trace_detail_title.value = f"Обрано: {addr}"
        self.trace_detail_hint.value = "Натисніть «Деталі»"
        self.trace_detail_field.value = ""
        self.trace_detail_btn.disabled = self._trace_detail_busy
        if self._trace_hops:
            self._set_trace_rows(self._trace_hops)
        self.page.update()

    def _trace_addr_cell(self, addr: str) -> ft.Control:
        if not self._is_trace_address_clickable(addr):
            return ft.Text(addr, size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        selected = addr == self._trace_detail_address
        return ft.TextButton(
            content=ft.Text(
                addr,
                size=13,
                weight=ft.FontWeight.W_500 if selected else None,
                overflow=ft.TextOverflow.ELLIPSIS,
            ),
            style=ft.ButtonStyle(
                padding=pad(left=0, right=0, top=0, bottom=0),
                overlay_color=ft.Colors.TRANSPARENT,
                color=ft.Colors.ON_PRIMARY_CONTAINER if selected else ft.Colors.PRIMARY,
            ),
            on_click=lambda _e, a=addr: self._select_trace_address(a),
        )

    def _build_address_report(self, address: str, host_id: Optional[int]) -> str:
        ping_line, stats_line = self._host_context_lines(host_id)
        details = gather_address_details(
            address,
            include_whois=True,
            include_trace=False,
            ping_line=ping_line,
            stats_line=stats_line,
        )
        return "\n".join(details.as_report_lines())

    def _load_trace_address_details(self) -> None:
        addr = (self._trace_detail_address or "").strip()
        if not self._is_trace_address_clickable(addr):
            self._snack("Деталі", "Спочатку оберіть адресу в таблиці маршруту")
            return
        if self._trace_detail_busy:
            return

        self._trace_detail_busy = True
        self.trace_detail_title.value = f"Деталі: {addr}"
        self.trace_detail_hint.value = "Збір інформації…"
        self.trace_detail_field.value = ""
        self.trace_detail_btn.disabled = True
        self.page.update()

        host_id = self._host_id_for_address(addr)

        def work() -> None:
            report = self._build_address_report(addr, host_id)

            async def show() -> None:
                self.trace_detail_field.value = report
                self.trace_detail_hint.value = "Готово"
                self._trace_detail_busy = False
                self.trace_detail_btn.disabled = False
                self.page.update()

            self.page.run_task(show)

        threading.Thread(target=work, daemon=True, name=f"trace-detail-{addr}").start()

    def _open_address_details(self, *, from_trace: bool = False) -> None:
        if from_trace:
            address = self._address_for_details(from_trace=True)
            if not address:
                self._snack("Деталі", "Введіть адресу або оберіть хост")
                return
            self._select_trace_address(address)
            return

        if self._details_busy:
            return
        address = self._address_for_details(from_trace=from_trace)
        if not address:
            self._snack("Деталі", "Введіть адресу або оберіть хост")
            return

        host_id = self._selected_id

        self._details_busy = True
        self.status_bar.value = f"Збір інформації: {address}…"
        self.page.update()

        def work() -> None:
            report = self._build_address_report(address, host_id)

            async def show() -> None:
                dlg = ft.AlertDialog(
                    modal=True,
                    title=ft.Text(f"Деталі: {address}"),
                    content=ft.Container(
                        content=ft.TextField(
                            value=report,
                            multiline=True,
                            read_only=True,
                            min_lines=16,
                            max_lines=24,
                            text_size=12,
                            border=ft.InputBorder.NONE,
                        ),
                        width=520,
                        height=420,
                        padding=8,
                    ),
                    actions=[text_button("Закрити", on_click=lambda _e: close_dialog(self.page, dlg))],
                )
                self.status_bar.value = "Готово"
                self._details_busy = False
                open_dialog(self.page, dlg)
                self.page.update()

            self.page.run_task(show)

        threading.Thread(target=work, daemon=True, name=f"details-{address}").start()

    def _trace_address(self) -> str:
        manual = (self.trace_address_field.value or "").strip()
        if manual:
            return manual
        if self._trace_selected_id is not None:
            host = next((h for h in self.db.load_hosts() if h.id == self._trace_selected_id), None)
            if host:
                return host.address
        return ""

    def _set_trace_rows(self, hops: list[tuple[int, str, Optional[int]]]) -> None:
        self._trace_hops = list(hops)
        self.trace_hop_list.controls.clear()
        if hops:
            for hop, addr, lat in hops:
                selected = addr == self._trace_detail_address
                self.trace_hop_list.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Container(
                                    width=36,
                                    content=ft.Text(str(hop), size=13, color=ft.Colors.ON_SURFACE_VARIANT),
                                ),
                                ft.Container(expand=True, content=self._trace_addr_cell(addr)),
                                ft.Container(
                                    width=64,
                                    content=ft.Text(
                                        f"{lat}" if lat is not None else "—",
                                        size=13,
                                        text_align=ft.TextAlign.RIGHT,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=pad(left=8, right=8, top=6, bottom=6),
                        border_radius=8,
                        bgcolor=ft.Colors.PRIMARY_CONTAINER if selected else None,
                    )
                )
        else:
            self.trace_hop_list.controls.append(
                ft.Container(
                    content=ft.Text("Немає даних", color=ft.Colors.ON_SURFACE_VARIANT, size=13),
                    padding=16,
                    alignment=ft.Alignment(0, 0),
                )
            )

    def _run_trace(self) -> None:
        if self._trace_busy:
            return
        address = self._trace_address()
        if not address:
            self._snack("Трасування", "Введіть адресу або оберіть хост")
            return

        self._trace_busy = True
        self.trace_btn.disabled = True
        self.trace_status.value = f"Трасування {address}… (до 2 хв)"
        self.status_bar.value = f"Трасування {address}…"
        self._trace_hops = []
        self._clear_trace_detail_panel()
        self.trace_hop_list.controls.clear()
        self.page.update()

        def work() -> None:
            hops = RouteTracer.trace(address)

            async def show() -> None:
                self._set_trace_rows(hops)
                self.trace_status.value = (
                    f"Готово: {len(hops)} переходів" if hops else "Не вдалося отримати маршрут"
                )
                self.status_bar.value = f"Трасування: {len(hops)} переходів" if hops else "Трасування невдале"
                self.trace_btn.disabled = False
                self._trace_busy = False
                self.page.update()

            self.page.run_task(show)

        threading.Thread(target=work, daemon=True, name=f"trace-{address}").start()

    def _import_hosts(self) -> None:
        async def do_import() -> None:
            files = await ft.FilePicker().pick_files(
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
            )
            if not files:
                return
            try:
                with open(files[0].path, encoding="utf-8") as f:
                    data = json.load(f)
                items = data if isinstance(data, list) else data.get("hosts", [])
                n = self.db.import_hosts_json(items)
                self.manager.reload_hosts()
                self._refresh_hosts()
                self._snack("Імпорт", f"Імпортовано {n} хост(ів)")
            except Exception as exc:  # noqa: BLE001
                self._snack("Помилка", str(exc))

        self.page.run_task(do_import)

    def _export_hosts(self) -> None:
        async def do_export() -> None:
            path = await ft.FilePicker().save_file(
                file_name="hosts.json",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["json"],
            )
            if not path:
                return
            path = path if path.endswith(".json") else path + ".json"
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"hosts": self.db.export_hosts_json()}, f, ensure_ascii=False, indent=2)
            self._snack("Експорт", "Збережено")

        self.page.run_task(do_export)

    def _bind_shutdown(self) -> None:
        """Коректне завершення при закритті вікна (on_disconnect сам не вистачає)."""

        def on_window_event(e: ft.WindowEvent) -> None:
            close = getattr(e, "data", None) == "close"
            close_type = getattr(ft, "WindowEventType", None)
            if close_type is not None and getattr(e, "type", None) == close_type.CLOSE:
                close = True
            if close:
                self._exit_app()

        self.page.window.on_event = on_window_event
        self.page.on_disconnect = lambda _e: self._shutdown()

    def _shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        try:
            self.manager.stop()
        except Exception:
            pass
        try:
            self.db.close()
        except Exception:
            pass

    def _exit_app(self) -> None:
        self._shutdown()
        try:
            self.page.window.destroy()
        except Exception:
            pass
        sys.exit(0)


def main(page: ft.Page) -> None:
    PingMonitorFlet(page)


def run_app() -> None:
    try:
        ft.run(main)
    except AttributeError:
        ft.app(target=main)


if __name__ == "__main__":
    run_app()
