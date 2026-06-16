"""Material 3 / Flutter-подібна тема для Flet."""

from __future__ import annotations

import flet as ft

# Flutter Material 3 palette (indigo seed, dark)
FLUTTER = {
    "seed": ft.Colors.INDIGO,
    "good": "#2E7D32",
    "degraded": "#F9A825",
    "critical": "#EF6C00",
    "offline": "#C62828",
    "unknown": "#9E9E9E",
    "surface": ft.Colors.SURFACE_CONTAINER_LOW,
    "surface_high": ft.Colors.SURFACE_CONTAINER_HIGH,
    "card_radius": 16,
    "chip_radius": 20,
}


def theme_mode_from_setting(value: str) -> ft.ThemeMode:
    return ft.ThemeMode.LIGHT if (value or "").strip().lower() == "light" else ft.ThemeMode.DARK


def theme_setting_from_mode(mode: ft.ThemeMode) -> str:
    return "light" if mode == ft.ThemeMode.LIGHT else "dark"


def apply_flutter_theme(page: ft.Page, *, theme_mode: ft.ThemeMode | str = ft.ThemeMode.DARK) -> None:
    if isinstance(theme_mode, str):
        theme_mode = theme_mode_from_setting(theme_mode)
    page.title = "Ping Monitor"
    page.theme_mode = theme_mode
    page.theme = ft.Theme(color_scheme_seed=FLUTTER["seed"], use_material3=True)
    page.dark_theme = ft.Theme(color_scheme_seed=FLUTTER["seed"], use_material3=True)
    page.bgcolor = ft.Colors.SURFACE_CONTAINER_LOWEST
    page.padding = 0
    page.window.width = 1100
    page.window.height = 760
    page.window.min_width = 800
    page.window.min_height = 520


def status_color(quality: str) -> str:
    return {
        "good": FLUTTER["good"],
        "degraded": FLUTTER["degraded"],
        "critical": FLUTTER["critical"],
        "offline": FLUTTER["offline"],
    }.get(quality, FLUTTER["unknown"])


def status_icon(quality: str) -> str:
    icons = {
        "good": ft.Icons.CHECK_CIRCLE,
        "degraded": ft.Icons.WARNING_AMBER,
        "critical": ft.Icons.ERROR_OUTLINE,
        "offline": ft.Icons.CLOUD_OFF,
    }
    return icons.get(quality, ft.Icons.HELP_OUTLINE)


def filled_button(text: str, icon=None, on_click=None, **kwargs) -> ft.FilledButton:
    opts = {"content": text, "on_click": on_click, **kwargs}
    if icon is not None:
        opts["icon"] = icon
    return ft.FilledButton(**opts)


def outlined_button(text: str, icon=None, on_click=None) -> ft.OutlinedButton:
    kwargs = {"content": text, "on_click": on_click}
    if icon is not None:
        kwargs["icon"] = icon
    return ft.OutlinedButton(**kwargs)


def tonal_button(text: str, icon=None, on_click=None) -> ft.FilledTonalButton:
    kwargs = {"content": text, "on_click": on_click}
    if icon is not None:
        kwargs["icon"] = icon
    return ft.FilledTonalButton(**kwargs)


def text_button(text: str, on_click=None, **kwargs) -> ft.TextButton:
    return ft.TextButton(content=text, on_click=on_click, **kwargs)


def section_title(text: str) -> ft.Text:
    return ft.Text(text, size=18, weight=ft.FontWeight.W_600)


def flutter_card(content: ft.Control, *, expand: bool = False) -> ft.Card:
    return ft.Card(
        content=ft.Container(content=content, padding=12),
        elevation=1,
        shadow_color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK),
        expand=expand,
    )


def toolbar_surface() -> str:
    return ft.Colors.SURFACE_CONTAINER
