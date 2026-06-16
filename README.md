# Ping Monitor (Python + Flet)

<img width="1083" height="750" alt="image" src="https://github.com/user-attachments/assets/adff07d4-b4aa-4abe-8d95-60392118a86d" />

<img width="1001" height="698" alt="Знімок екрана 2026-06-16 230414" src="https://github.com/user-attachments/assets/e2191a98-b0cb-4fbb-b03f-400b4441f204" />




Перенос **Ping Monitor** на Python з UI у стилі **Flet / Flutter / Material 3**.

## Запуск

```bat
pip install flet
cd pingmonitor_py
python main.py
```

Tkinter-версія (запасна): `python -m pingmonitor.gui.main_window`

## Збірка EXE

```bat
pip install flet
build.bat
```

Рекомендовано: `flet pack` (вбудований Flutter). Резерв: PyInstaller.

## Стиль Flet

- Material 3, темна тема, seed **Indigo**
- `AppBar`, `Card`, `ListTile`, `FloatingActionButton`
- `FilledButton` / `OutlinedButton` / `FilledTonalButton`
- `LineChart` / `BarChart` для графіків
- `SnackBar` для сповіщень (не modal вікна)

## Функції

Моніторинг ping, SQLite, графіки, пауза всіх, налаштування, імпорт/експорт, tracert.

## БД

Використовує `PingMonitor.db` поруч із exe, якщо є.

