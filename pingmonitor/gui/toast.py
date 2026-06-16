from __future__ import annotations

import tkinter as tk
from typing import Optional


class ToastNotifier:
    """Ненав'язливі спливаючі сповіщення (не modal messagebox)."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._toasts: list[tk.Toplevel] = []
        self._stack_offset = 0

    def show(self, title: str, message: str, duration_ms: int = 5000) -> None:
        self.root.after(0, lambda: self._show_toast(title, message, duration_ms))

    def _show_toast(self, title: str, message: str, duration_ms: int) -> None:
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(bg="#313244")

        frame = tk.Frame(toast, bg="#313244", padx=14, pady=10, highlightthickness=1, highlightbackground="#585b70")
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text=title, fg="#cdd6f4", bg="#313244", font=("Segoe UI", 10, "bold"), anchor="w").pack(
            fill="x"
        )
        tk.Label(frame, text=message, fg="#a6adc8", bg="#313244", font=("Segoe UI", 9), anchor="w", wraplength=280).pack(
            fill="x", pady=(4, 0)
        )

        toast.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        tw = max(toast.winfo_reqwidth(), 300)
        th = toast.winfo_reqheight()
        x = sw - tw - 16
        y = sh - th - 48 - self._stack_offset
        toast.geometry(f"+{x}+{y}")

        self._toasts.append(toast)
        self._stack_offset += th + 8

        def close() -> None:
            if toast.winfo_exists():
                toast.destroy()
            if toast in self._toasts:
                self._toasts.remove(toast)
            self._stack_offset = max(0, self._stack_offset - th - 8)

        toast.bind("<Button-1>", lambda _e: close())
        toast.after(duration_ms, close)
