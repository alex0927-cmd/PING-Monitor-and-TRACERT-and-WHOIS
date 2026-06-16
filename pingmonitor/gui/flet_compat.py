"""Допоміжники для сумісності з Flet 0.85.x API."""

from __future__ import annotations

import flet as ft


def pad(
    *,
    left: int | float = 0,
    top: int | float = 0,
    right: int | float = 0,
    bottom: int | float = 0,
) -> ft.Padding:
    return ft.Padding(left, top, right, bottom)


def border_all(width: int | float, color: str) -> ft.Border:
    return ft.Border.all(width, color)


def close_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    if hasattr(page, "pop_dialog"):
        page.pop_dialog()
        return
    if hasattr(page, "close"):
        page.close(dialog)
        return
    dialog.open = False
    page.update()


def open_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    if hasattr(page, "show_dialog"):
        page.show_dialog(dialog)
        return
    if hasattr(page, "open"):
        page.open(dialog)
        return
    page.dialog = dialog
    dialog.open = True
    page.update()


def open_snack(page: ft.Page, snack: ft.SnackBar) -> None:
    if snack not in page.overlay:
        page.overlay.append(snack)
    snack.open = True
    page.update()
