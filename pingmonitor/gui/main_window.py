from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from pingmonitor.alerts import AlertService
from pingmonitor.config import APP_NAME, ensure_app_dir
from pingmonitor.database import Database
from pingmonitor.gui.dialogs import AboutDialog, HostDialog, RouteDialog, SettingsDialog
from pingmonitor.gui.graph_panel import GraphPanel
from pingmonitor.gui.toast import ToastNotifier
from pingmonitor.models import ConnectionQuality, Host, HostSnapshot
from pingmonitor.monitor import HostManager
from pingmonitor.ping_engine import RouteTracer


class MainWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        ensure_app_dir()
        self.title(APP_NAME)
        self.geometry("1024x720")
        self.minsize(800, 520)

        self.db = Database()
        self._row_map: dict[str, int] = {}
        self._selected_host_id: Optional[int] = None
        self._tray = None
        self._force_exit = False
        self._pause_all_btn: Optional[ttk.Button] = None

        self.toast = ToastNotifier(self)
        self.alert_service = AlertService(self.db, notify_callback=self.toast.show)
        self.manager = HostManager(self.db, on_snapshot=self._on_snapshot)
        self.manager.start()

        self._build_menu()
        self._build_toolbar()
        self._build_main_pane()
        self._build_status()
        self._refresh_table()
        self._update_pause_all_label()

        self.after(60000, self._periodic_graph_refresh)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Unmap>", self._on_unmap)

        if self.db.get_bool_setting("START_MINIMISED"):
            self.after(200, self._hide_to_tray)

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)
        host_menu = tk.Menu(menubar, tearoff=0)
        host_menu.add_command(label="Додати хост...", command=self._add_host)
        host_menu.add_command(label="Редагувати...", command=self._edit_host)
        host_menu.add_command(label="Видалити", command=self._remove_host)
        host_menu.add_separator()
        host_menu.add_command(label="Пауза", command=lambda: self._set_pause(True))
        host_menu.add_command(label="Відновити", command=lambda: self._set_pause(False))
        host_menu.add_command(label="Трасування маршруту", command=self._trace_route)
        host_menu.add_separator()
        host_menu.add_command(label="Імпорт хостів...", command=self._import_hosts)
        host_menu.add_command(label="Експорт хостів...", command=self._export_hosts)
        menubar.add_cascade(label="Хости", menu=host_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Оновити", command=self._refresh_table)
        self._var_show_graphs = tk.BooleanVar(value=True)
        view_menu.add_checkbutton(
            label="Показати графіки",
            variable=self._var_show_graphs,
            command=self._toggle_graphs,
        )
        menubar.add_cascade(label="Вигляд", menu=view_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="Налаштування...", command=self._open_settings)
        settings_menu.add_command(label="Тест сповіщення", command=self.alert_service.test_notification)
        menubar.add_cascade(label="Налаштування", menu=settings_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Про програму...", command=lambda: AboutDialog(self))
        menubar.add_cascade(label="Довідка", menu=help_menu)
        self.config(menu=menubar)

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="+ Хост", command=self._add_host).pack(side="left", padx=(0, 4))
        ttk.Button(bar, text="Редагувати", command=self._edit_host).pack(side="left", padx=4)
        ttk.Button(bar, text="Видалити", command=self._remove_host).pack(side="left", padx=4)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(bar, text="Пауза", command=lambda: self._set_pause(True)).pack(side="left", padx=4)
        ttk.Button(bar, text="Відновити", command=lambda: self._set_pause(False)).pack(side="left", padx=4)
        ttk.Button(bar, text="Маршрут", command=self._trace_route).pack(side="left", padx=4)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        self._pause_all_btn = ttk.Button(bar, text="Пауза всі", command=self._pause_all)
        self._pause_all_btn.pack(side="left", padx=4)
        ttk.Button(bar, text="Налаштування", command=self._open_settings).pack(side="right", padx=4)

    def _build_main_pane(self) -> None:
        self.paned = ttk.Panedwindow(self, orient="vertical")
        self.paned.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        top = ttk.Frame(self.paned)
        self.paned.add(top, weight=3)
        self._build_table(top)

        self.graph_panel = GraphPanel(self.paned, self.db)
        self.paned.add(self.graph_panel, weight=2)

    def _build_table(self, parent: ttk.Frame) -> None:
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)

        cols = ("name", "address", "status", "latency", "loss", "updated", "paused")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        headings = {
            "name": "Назва",
            "address": "Адреса",
            "status": "Статус",
            "latency": "Затримка",
            "loss": "Втрати",
            "updated": "Оновлено",
            "paused": "Пауза",
        }
        widths = {"name": 160, "address": 150, "status": 100, "latency": 80, "loss": 70, "updated": 140, "paused": 60}
        for col in cols:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w" if col in ("name", "address") else "center")

        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda _e: self._edit_host())

        self.tree.tag_configure("good", foreground="#1e8449")
        self.tree.tag_configure("degraded", foreground="#b7950b")
        self.tree.tag_configure("critical", foreground="#ca6f1e")
        self.tree.tag_configure("offline", foreground="#c0392b")
        self.tree.tag_configure("unknown", foreground="#7f8c8d")

    def _build_status(self) -> None:
        self.status = ttk.Label(self, text="Готово", anchor="w", padding=(8, 4))
        self.status.pack(fill="x", side="bottom")

    def _on_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if sel:
            self._selected_host_id = self._row_map.get(sel[0])
            host = self._get_selected_host()
            if host:
                self.graph_panel.set_host(host.id, host.title)

    def _get_selected_host(self) -> Optional[Host]:
        if self._selected_host_id is None:
            return None
        for h in self.db.load_hosts():
            if h.id == self._selected_host_id:
                return h
        return None

    def _refresh_table(self) -> None:
        hosts = {h.id: h for h in self.db.load_hosts()}
        existing = set(self.tree.get_children())
        seen = set()
        for host in sorted(hosts.values(), key=lambda h: (h.sort_order, h.id)):
            snap = self.manager.get_snapshot(host.id)
            iid = f"host-{host.id}"
            seen.add(iid)
            values = (
                host.title,
                host.address,
                snap.quality.label_uk,
                f"{snap.latency_ms} мс" if snap.latency_ms is not None else "—",
                f"{snap.packet_loss:.0f}%",
                snap.last_check.strftime("%H:%M:%S") if snap.last_check else "—",
                "Так" if host.paused else "Ні",
            )
            tag = snap.quality.value
            if iid in existing:
                self.tree.item(iid, values=values, tags=(tag,))
            else:
                self.tree.insert("", "end", iid=iid, values=values, tags=(tag,))
            self._row_map[iid] = host.id
        for iid in existing - seen:
            self.tree.delete(iid)
            self._row_map.pop(iid, None)
        self.status.configure(text=f"Хостів: {len(hosts)} | Інтервал: {self.db.get_int_setting('PING_INTERVAL', 1000)} мс")
        self._update_pause_all_label()

    def _update_row(self, snapshot: HostSnapshot) -> None:
        iid = f"host-{snapshot.host_id}"
        if not self.tree.exists(iid):
            self._refresh_table()
            return
        hosts = {h.id: h for h in self.db.load_hosts()}
        host = hosts.get(snapshot.host_id)
        if not host:
            return
        self.tree.item(
            iid,
            values=(
                host.title,
                host.address,
                snapshot.quality.label_uk,
                f"{snapshot.latency_ms} мс" if snapshot.latency_ms is not None else "—",
                f"{snapshot.packet_loss:.0f}%",
                snapshot.last_check.strftime("%H:%M:%S") if snapshot.last_check else "—",
                "Так" if host.paused else "Ні",
            ),
            tags=(snapshot.quality.value,),
        )

    def _on_snapshot(self, snapshot: HostSnapshot, previous: HostSnapshot) -> None:
        hosts = {h.id: h for h in self.db.load_hosts()}
        host = hosts.get(snapshot.host_id)
        title = host.title if host else str(snapshot.host_id)
        self.alert_service.handle_snapshot(snapshot, previous, title)
        self.after(0, lambda: self._update_row(snapshot))
        self.after(0, lambda: self.graph_panel.add_live_sample(snapshot))

    def _update_pause_all_label(self) -> None:
        if not self._pause_all_btn:
            return
        hosts = self.db.load_hosts()
        all_paused = bool(hosts) and all(h.paused for h in hosts)
        self._pause_all_btn.configure(text="Відновити всі" if all_paused else "Пауза всі")

    def _toggle_graphs(self) -> None:
        panes = self.paned.panes()
        visible = str(self.graph_panel) in panes
        if self._var_show_graphs.get() and not visible:
            self.paned.add(self.graph_panel, weight=2)
        elif not self._var_show_graphs.get() and visible:
            self.paned.forget(self.graph_panel)

    def _periodic_graph_refresh(self) -> None:
        if self._selected_host_id is not None:
            host = self._get_selected_host()
            if host:
                self.graph_panel.set_host(host.id, host.title)
        self.after(60000, self._periodic_graph_refresh)

    def _add_host(self) -> None:
        HostDialog(self, self.db, on_save=self._after_host_change)

    def _edit_host(self) -> None:
        host = self._get_selected_host()
        if not host:
            messagebox.showinfo("Хости", "Оберіть хост у таблиці.", parent=self)
            return
        HostDialog(self, self.db, host=host, on_save=self._after_host_change)

    def _remove_host(self) -> None:
        host = self._get_selected_host()
        if not host:
            messagebox.showinfo("Хости", "Оберіть хост у таблиці.", parent=self)
            return
        if messagebox.askyesno("Видалити", f"Видалити {host.title}?", parent=self):
            self.db.delete_host(host.id)
            self._after_host_change()

    def _set_pause(self, paused: bool) -> None:
        host = self._get_selected_host()
        if not host:
            return
        self.manager.set_host_paused(host.id, paused)
        self._refresh_table()

    def _pause_all(self) -> None:
        hosts = self.db.load_hosts()
        if not hosts:
            return
        all_paused = all(h.paused for h in hosts)
        self.manager.pause_all(not all_paused)
        self._refresh_table()

    def _trace_route(self) -> None:
        host = self._get_selected_host()
        if not host:
            messagebox.showinfo("Маршрут", "Оберіть хост.", parent=self)
            return
        self.status.configure(text=f"Трасування {host.address}...")
        def work() -> None:
            hops = RouteTracer.trace(host.address)
            self.after(0, lambda: (RouteDialog(self, host.address, hops), self.status.configure(text="Готово")))
        threading.Thread(target=work, daemon=True).start()

    def _import_hosts(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json"), ("Усі", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            items = data if isinstance(data, list) else data.get("hosts", [])
            count = self.db.import_hosts_json(items)
            self._after_host_change()
            messagebox.showinfo("Імпорт", f"Імпортовано {count} хост(ів).", parent=self)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Імпорт", str(exc), parent=self)

    def _export_hosts(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"hosts": self.db.export_hosts_json()}, f, ensure_ascii=False, indent=2)
        messagebox.showinfo("Експорт", "Збережено.", parent=self)

    def _open_settings(self) -> None:
        SettingsDialog(self, self.db, on_apply=self._apply_settings)

    def _apply_settings(self) -> None:
        self.manager.apply_settings()
        self._refresh_table()

    def _after_host_change(self) -> None:
        self.manager.reload_hosts()
        self._refresh_table()

    def _on_unmap(self, event) -> None:
        if event.widget is self and self.state() == "iconic":
            if self.db.get_bool_setting("MINIMISE_TO_TRAY", True) and not self._force_exit:
                self.after(100, self._hide_to_tray)

    def _hide_to_tray(self) -> None:
        if self._tray is None:
            try:
                from pingmonitor.tray import TrayIcon

                self._tray = TrayIcon(
                    on_show=self._show_from_tray,
                    on_pause_all=self._pause_all,
                    on_exit=self._exit_app,
                )
                self._tray.start()
            except Exception:
                self.withdraw()
                return
        self.withdraw()

    def _show_from_tray(self) -> None:
        self.after(0, lambda: (self.deiconify(), self.lift(), self.focus_force()))

    def _on_close(self) -> None:
        if self.db.get_bool_setting("MINIMISE_TO_TRAY", True) and not self._force_exit:
            self._hide_to_tray()
        else:
            self._exit_app()

    def _exit_app(self) -> None:
        self._force_exit = True
        self.manager.stop()
        if self._tray:
            self._tray.stop()
        self.db.close()
        self.destroy()

    def run(self) -> None:
        self.mainloop()


def run_app() -> None:
    app = MainWindow()
    app.run()
