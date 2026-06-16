try:
    from pingmonitor.gui.flet_app import run_app
except ImportError as exc:
    raise SystemExit(
        "Потрібен пакет Flet. Встановіть: pip install flet\n"
        "Або запустіть tkinter-версію: python -m pingmonitor.gui.main_window"
    ) from exc

if __name__ == "__main__":
    run_app()
