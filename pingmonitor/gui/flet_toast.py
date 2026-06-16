"""Компактні спливаючі сповіщення (верхній правий кут)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import flet as ft

from pingmonitor.gui.flet_compat import border_all, pad

if TYPE_CHECKING:
    from flet import Page

_MAX_TOASTS = 4
_TOAST_WIDTH = 320
_TOAST_HEIGHT = 72
_TOAST_TOP = 68
_TOAST_RIGHT = 16
_TOAST_GAP = 8
_TOAST_MS = 4500


class ToastStack:
    """Стек toast-повідомлень. У overlay лише коли є активні сповіщення."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self._entries: list[ft.Container] = []
        self._stack = ft.Stack(controls=[])

    def show(self, title: str, message: str, *, duration_ms: int = _TOAST_MS) -> None:
        async def _show() -> None:
            while len(self._entries) >= _MAX_TOASTS:
                self._dismiss(self._entries[0])

            toast = self._make_toast(title, message)
            self._entries.insert(0, toast)
            self._relayout()
            self.page.update()
            await asyncio.sleep(duration_ms / 1000)
            self._dismiss(toast)

        self.page.run_task(_show)

    def _make_toast(self, title: str, message: str) -> ft.Container:
        body = ft.Container()

        def close(_e: ft.ControlEvent | None = None) -> None:
            self._dismiss(body)

        body.content = ft.Row(
            [
                ft.Column(
                    [
                        ft.Text(title, size=13, weight=ft.FontWeight.W_600),
                        ft.Text(message, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                    ],
                    expand=True,
                    spacing=2,
                    tight=True,
                ),
                ft.IconButton(
                    icon=ft.Icons.CLOSE,
                    icon_size=16,
                    tooltip="Закрити",
                    on_click=close,
                    style=ft.ButtonStyle(padding=4),
                ),
            ],
            vertical_alignment=ft.CrossAxisAlignment.START,
            spacing=0,
        )
        body.bgcolor = ft.Colors.SURFACE_CONTAINER_HIGH
        body.border = border_all(1, ft.Colors.OUTLINE_VARIANT)
        body.border_radius = 12
        body.padding = pad(left=14, top=10, right=2, bottom=10)
        body.width = _TOAST_WIDTH
        body.shadow = ft.BoxShadow(
            blur_radius=12,
            spread_radius=0,
            color=ft.Colors.with_opacity(0.35, ft.Colors.BLACK),
            offset=ft.Offset(0, 4),
        )
        return body

    def _relayout(self) -> None:
        positioned: list[ft.Container] = []
        for i, toast in enumerate(self._entries):
            positioned.append(
                ft.Container(
                    content=toast,
                    top=_TOAST_TOP + i * (_TOAST_HEIGHT + _TOAST_GAP),
                    right=_TOAST_RIGHT,
                    width=_TOAST_WIDTH,
                )
            )
        self._stack.controls = positioned
        if positioned:
            if self._stack not in self.page.overlay:
                self.page.overlay.append(self._stack)
        elif self._stack in self.page.overlay:
            self.page.overlay.remove(self._stack)

    def _dismiss(self, toast: ft.Container) -> None:
        if toast in self._entries:
            self._entries.remove(toast)
            self._relayout()
            self.page.update()
