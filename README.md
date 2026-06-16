# Ping Monitor (Python + Flet)

<img width="1083" height="750" alt="image" src="https://github.com/user-attachments/assets/adff07d4-b4aa-4abe-8d95-60392118a86d" />

<img width="811" height="564" alt="image" src="https://github.com/user-attachments/assets/260505c7-0a6d-4048-b77a-01a289db6932" />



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

