from __future__ import annotations

import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk
from typing import Optional

from pingmonitor.config import CHART_DISPLAY_DAYS, MAX_HISTORY_DAYS
from pingmonitor.database import Database
from pingmonitor.models import HostSnapshot, HourlyStat


class GraphPanel(ttk.Frame):
    """Панель графіків затримки та доступності."""

    def __init__(self, master: tk.Misc, db: Database, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.db = db
        self._host_id: Optional[int] = None
        self._live_points: list[tuple[datetime, Optional[int]]] = []
        self._max_live = 120

        header = ttk.Frame(self)
        header.pack(fill="x", padx=4, pady=(4, 0))
        self.lbl_title = ttk.Label(header, text="Оберіть хост для перегляду графіків", font=("Segoe UI", 10, "bold"))
        self.lbl_title.pack(side="left")
        self.lbl_stats = ttk.Label(header, text="")
        self.lbl_stats.pack(side="right")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=4, pady=4)

        self.tab_latency = ttk.Frame(self.notebook)
        self.tab_uptime = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_latency, text="Затримка (мс)")
        self.notebook.add(self.tab_uptime, text="Доступність (%)")

        self.canvas_latency = tk.Canvas(self.tab_latency, bg="#1e1e2e", highlightthickness=0, height=220)
        self.canvas_latency.pack(fill="both", expand=True, padx=4, pady=4)
        self.canvas_uptime = tk.Canvas(self.tab_uptime, bg="#1e1e2e", highlightthickness=0, height=220)
        self.canvas_uptime.pack(fill="both", expand=True, padx=4, pady=4)

        self.canvas_latency.bind("<Configure>", lambda _e: self._redraw())
        self.canvas_uptime.bind("<Configure>", lambda _e: self._redraw())

    def set_host(self, host_id: Optional[int], title: str = "") -> None:
        self._host_id = host_id
        self._live_points.clear()
        if host_id is None:
            self.lbl_title.configure(text="Оберіть хост для перегляду графіків")
            self.lbl_stats.configure(text="")
            self._clear_canvases()
            return
        self.lbl_title.configure(text=f"Графіки: {title}")
        self._redraw()

    def add_live_sample(self, snapshot: HostSnapshot) -> None:
        if self._host_id != snapshot.host_id:
            return
        self._live_points.append((snapshot.last_check or datetime.now(), snapshot.latency_ms))
        if len(self._live_points) > self._max_live:
            self._live_points = self._live_points[-self._max_live :]
        self._draw_latency(self._hourly_stats(), live_overlay=True)

    def _hourly_stats(self) -> list[HourlyStat]:
        if self._host_id is None:
            return []
        days = min(CHART_DISPLAY_DAYS, self.db.retention_days())
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:00:00")
        return self.db.load_hourly_stats(self._host_id, cutoff)

    def _clear_canvases(self) -> None:
        self.canvas_latency.delete("all")
        self.canvas_uptime.delete("all")

    def _redraw(self) -> None:
        if self._host_id is None:
            self._clear_canvases()
            return
        stats = self._hourly_stats()
        if stats:
            avgs = [s.avg_latency for s in stats if s.avg_latency is not None]
            txt = f"Годин: {len(stats)}"
            if avgs:
                txt += f" | Сер. затримка: {sum(avgs)/len(avgs):.0f} мс"
            self.lbl_stats.configure(text=txt)
        else:
            self.lbl_stats.configure(text="Накопичення статистики…")
        self._draw_latency(stats, live_overlay=bool(self._live_points))
        self._draw_uptime(stats)

    def _draw_latency(self, stats: list[HourlyStat], *, live_overlay: bool) -> None:
        canvas = self.canvas_latency
        w = max(canvas.winfo_width(), 100)
        h = max(canvas.winfo_height(), 80)
        canvas.delete("all")

        margin_l, margin_r, margin_t, margin_b = 52, 12, 22, 30
        plot_w = w - margin_l - margin_r
        plot_h = h - margin_t - margin_b
        good = self.db.get_int_setting("THRESHOLD_GOOD", 50)
        degraded = self.db.get_int_setting("THRESHOLD_DEGRADED", 200)

        hourly_pts: list[float] = [s.avg_latency for s in stats if s.avg_latency is not None]
        live_pts: list[float] = [lat for _t, lat in self._live_points if lat is not None]

        if not hourly_pts and not live_pts:
            canvas.create_text(w // 2, h // 2, text="Немає даних", fill="#6c7086", font=("Segoe UI", 10))
            return

        all_vals = hourly_pts + live_pts
        y_max = max(max(all_vals), degraded * 1.15, 10)

        def y_pos(val: float) -> float:
            return margin_t + plot_h - (val / y_max) * plot_h

        canvas.create_rectangle(0, 0, w, h, fill="#1e1e2e", outline="")
        for label, val, color in [("добре", good, "#2ecc71"), ("погірш.", degraded, "#f39c12")]:
            y = y_pos(val)
            canvas.create_line(margin_l, y, w - margin_r, y, fill=color, dash=(4, 4))
            canvas.create_text(4, y, anchor="w", fill=color, text=label, font=("Segoe UI", 7))
        canvas.create_line(margin_l, margin_t, margin_l, margin_t + plot_h, fill="#45475a")
        canvas.create_line(margin_l, margin_t + plot_h, w - margin_r, margin_t + plot_h, fill="#45475a")

        def draw_series(count: int, offset: int, values: list[float], color: str) -> None:
            if not values:
                return
            coords: list[float] = []
            for i, val in enumerate(values):
                x = margin_l + ((offset + i) / max(count - 1, 1)) * plot_w
                y = y_pos(val)
                coords.extend([x, y])
                canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline=color)
            if len(coords) >= 4:
                canvas.create_line(*coords, fill=color, width=2, smooth=True)

        total = len(hourly_pts) + len(live_pts)
        draw_series(total, 0, hourly_pts, "#74c7ec")
        if live_overlay and live_pts:
            draw_series(total, len(hourly_pts), live_pts, "#f9e2af")

        canvas.create_text(margin_l, margin_t + plot_h + 18, anchor="w", fill="#6c7086", text="час →", font=("Segoe UI", 8))

    def _draw_uptime(self, stats: list[HourlyStat]) -> None:
        canvas = self.canvas_uptime
        w = max(canvas.winfo_width(), 100)
        h = max(canvas.winfo_height(), 80)
        canvas.delete("all")

        margin_l, margin_r, margin_t, margin_b = 52, 12, 22, 30
        plot_w = w - margin_l - margin_r
        plot_h = h - margin_t - margin_b
        canvas.create_rectangle(0, 0, w, h, fill="#1e1e2e", outline="")

        if not stats:
            canvas.create_text(w // 2, h // 2, text="Немає даних", fill="#6c7086", font=("Segoe UI", 10))
            return

        n = len(stats)
        bar_w = max(plot_w / n - 2, 3)
        for i, s in enumerate(stats):
            uptime = 100.0 - s.loss_percent
            x = margin_l + i * (plot_w / n) + 1
            bar_h = (uptime / 100.0) * plot_h
            y = margin_t + plot_h - bar_h
            color = "#2ecc71" if uptime >= 95 else "#f39c12" if uptime >= 80 else "#e74c3c"
            canvas.create_rectangle(x, y, x + bar_w, margin_t + plot_h, fill=color, outline="")
            if n <= 48 and i % max(1, n // 8) == 0:
                label = s.hour_start[11:16] if len(s.hour_start) >= 16 else str(i)
                canvas.create_text(x + bar_w / 2, margin_t + plot_h + 14, text=label, fill="#6c7086", font=("Segoe UI", 7))

        canvas.create_line(margin_l, margin_t, margin_l, margin_t + plot_h, fill="#45475a")
        canvas.create_line(margin_l, margin_t + plot_h, w - margin_r, margin_t + plot_h, fill="#45475a")
