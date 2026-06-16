from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Optional

from pingmonitor.config import APP_NAME, APP_VERSION, MANUAL_URL, MAX_HISTORY_DAYS
from pingmonitor.database import Database
from pingmonitor.models import Host


class HostDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Misc,
        db: Database,
        host: Optional[Host] = None,
        on_save: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.host = host
        self.on_save = on_save
        self.title("Редагувати хост" if host else "Додати хост")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        frm = ttk.Frame(self, padding=12)
        frm.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frm, text="Адреса (IP або DNS):").grid(row=0, column=0, sticky="w")
        self.var_address = tk.StringVar(value=host.address if host else "")
        ttk.Entry(frm, textvariable=self.var_address, width=40).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        ttk.Label(frm, text="Назва:").grid(row=2, column=0, sticky="w")
        self.var_name = tk.StringVar(value=host.display_name if host else "")
        ttk.Entry(frm, textvariable=self.var_name, width=40).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        self.var_enabled = tk.BooleanVar(value=host.enabled if host else True)
        ttk.Checkbutton(frm, text="Увімкнено", variable=self.var_enabled).grid(row=4, column=0, sticky="w")

        self.var_custom = tk.BooleanVar(value=host.use_custom_settings if host else False)
        ttk.Checkbutton(frm, text="Власні пороги", variable=self.var_custom, command=self._toggle_custom).grid(
            row=5, column=0, sticky="w", pady=(4, 0)
        )

        self.frm_custom = ttk.Frame(frm)
        self.frm_custom.grid(row=6, column=0, columnspan=2, sticky="ew", pady=8)
        self.var_good = tk.IntVar(value=host.threshold_good if host else db.get_int_setting("THRESHOLD_GOOD", 50))
        self.var_degraded = tk.IntVar(value=host.threshold_degraded if host else db.get_int_setting("THRESHOLD_DEGRADED", 200))
        self.var_critical = tk.IntVar(value=host.threshold_critical if host else db.get_int_setting("THRESHOLD_CRITICAL", 500))
        for i, (label, var) in enumerate(
            [("Добре (мс)", self.var_good), ("Погіршено (мс)", self.var_degraded), ("Критично (мс)", self.var_critical)]
        ):
            ttk.Label(self.frm_custom, text=label).grid(row=i, column=0, sticky="w")
            ttk.Spinbox(self.frm_custom, from_=1, to=60000, textvariable=var, width=10).grid(row=i, column=1, sticky="w", pady=2)

        btns = ttk.Frame(frm)
        btns.grid(row=7, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(btns, text="Скасувати", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Зберегти", command=self._save).pack(side="right")

        self._toggle_custom()
        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _toggle_custom(self) -> None:
        state = "normal" if self.var_custom.get() else "disabled"
        for child in self.frm_custom.winfo_children():
            try:
                child.configure(state=state)
            except tk.TclError:
                pass

    def _save(self) -> None:
        address = self.var_address.get().strip()
        if not address:
            messagebox.showerror("Помилка", "Вкажіть адресу хоста.", parent=self)
            return
        data = Host(
            id=self.host.id if self.host else 0,
            address=address,
            display_name=self.var_name.get().strip(),
            enabled=self.var_enabled.get(),
            paused=self.host.paused if self.host else False,
            sort_order=self.host.sort_order if self.host else 0,
            created_at=self.host.created_at if self.host else "",
            use_custom_settings=self.var_custom.get(),
            threshold_good=self.var_good.get(),
            threshold_degraded=self.var_degraded.get(),
            threshold_critical=self.var_critical.get(),
        )
        if self.host:
            self.db.update_host(data)
        else:
            hosts = self.db.load_hosts()
            data.sort_order = max((h.sort_order for h in hosts), default=0) + 1
            self.db.insert_host(data)
        if self.on_save:
            self.on_save()
        self.destroy()


class SettingsDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, db: Database, on_apply: Callable[[], None]) -> None:
        super().__init__(parent)
        self.db = db
        self.on_apply = on_apply
        self.title("Налаштування")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        frm = ttk.Frame(self, padding=12)
        frm.grid(row=0, column=0)

        self.vars: dict[str, tk.Variable] = {}
        rows = [
            ("Інтервал ping (мс)", "PING_INTERVAL", "int", 100, 600000),
            ("Таймаут (мс)", "TIMEOUT", "int", 100, 60000),
            ("Зберігання статистики (днів, макс. 365)", "DATA_RETENTION_DAYS", "int", 1, MAX_HISTORY_DAYS),
            ("Поріг «добре» (мс)", "THRESHOLD_GOOD", "int", 1, 60000),
            ("Поріг «погіршено» (мс)", "THRESHOLD_DEGRADED", "int", 1, 60000),
            ("Поріг «критично» (мс)", "THRESHOLD_CRITICAL", "int", 1, 60000),
        ]
        for i, (label, key, kind, lo, hi) in enumerate(rows):
            ttk.Label(frm, text=label).grid(row=i, column=0, sticky="w", pady=2)
            val = db.get_setting(key, "0")
            var: tk.Variable
            if kind == "int":
                var = tk.IntVar(value=int(val))
                ttk.Spinbox(frm, from_=lo, to=hi, textvariable=var, width=12).grid(row=i, column=1, sticky="w", padx=(8, 0))
            else:
                var = tk.StringVar(value=val)
                ttk.Entry(frm, textvariable=var, width=14).grid(row=i, column=1, sticky="w", padx=(8, 0))
            self.vars[key] = var

        checks = [
            ("Запуск згорнутим", "START_MINIMISED"),
            ("Згортати в трей", "MINIMISE_TO_TRAY"),
            ("Сповіщення", "ALERT_NOTIFICATIONS"),
            ("Звуки", "ALERT_SOUNDS"),
            ("Сповіщати про офлайн", "ALERT_ON_OFFLINE"),
            ("Сповіщати про погіршення", "ALERT_ON_DEGRADED"),
            ("Сповіщати про відновлення", "ALERT_ON_RECOVERY"),
        ]
        base = len(rows)
        for j, (label, key) in enumerate(checks):
            var = tk.BooleanVar(value=db.get_bool_setting(key))
            ttk.Checkbutton(frm, text=label, variable=var).grid(row=base + j, column=0, columnspan=2, sticky="w")
            self.vars[key] = var

        btns = ttk.Frame(frm)
        btns.grid(row=base + len(checks), column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="Скасувати", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Застосувати", command=self._apply).pack(side="right")

    def _apply(self) -> None:
        for key, var in self.vars.items():
            if isinstance(var, tk.BooleanVar):
                self.db.set_setting(key, "1" if var.get() else "0")
            elif key == "DATA_RETENTION_DAYS":
                days = min(max(int(var.get()), 1), MAX_HISTORY_DAYS)
                self.db.set_setting(key, str(days))
            else:
                self.db.set_setting(key, str(var.get()))
        self.db.purge_old_stats()
        self.on_apply()
        self.destroy()


class AboutDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self.title("Про програму")
        self.resizable(False, False)
        self.transient(parent)
        frm = ttk.Frame(self, padding=16)
        frm.pack()
        ttk.Label(frm, text=APP_NAME, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frm, text=f"Версія {APP_VERSION} (Python port)").pack(anchor="w", pady=(4, 8))
        ttk.Label(frm, text="Моніторинг доступності хостів через ICMP ping.").pack(anchor="w")
        ttk.Label(frm, text=MANUAL_URL, foreground="#0066cc").pack(anchor="w", pady=(8, 0))
        ttk.Button(frm, text="Закрити", command=self.destroy).pack(anchor="e", pady=(12, 0))


class RouteDialog(tk.Toplevel):
    def __init__(self, parent: tk.Misc, address: str, hops: list[tuple[int, str, Optional[int]]]) -> None:
        super().__init__(parent)
        self.title(f"Маршрут до {address}")
        self.geometry("480x360")
        self.transient(parent)

        tree = ttk.Treeview(self, columns=("hop", "addr", "ms"), show="headings", height=14)
        tree.heading("hop", text="#")
        tree.heading("addr", text="Адреса")
        tree.heading("ms", text="мс")
        tree.column("hop", width=40, anchor="center")
        tree.column("addr", width=260)
        tree.column("ms", width=80, anchor="e")
        tree.pack(fill="both", expand=True, padx=8, pady=8)

        if not hops:
            tree.insert("", "end", values=("", "Маршрут недоступний", ""))
        else:
            for hop, addr, lat in hops:
                tree.insert("", "end", values=(hop, addr, lat if lat is not None else "*"))

        ttk.Button(self, text="Закрити", command=self.destroy).pack(pady=(0, 8))
