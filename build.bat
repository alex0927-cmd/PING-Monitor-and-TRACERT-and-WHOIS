@echo off
setlocal
cd /d "%~dp0"

echo Installing Flet...
python -m pip install -r requirements.txt -q
if errorlevel 1 exit /b 1

echo Smoke test...
python smoke_test.py
if errorlevel 1 exit /b 1

echo Packing PingMonitor (Flet / Flutter)...
flet pack main.py -y --name PingMonitor --product-name "Ping Monitor" --product-version 1.0.1 --hidden-import pingmonitor.gui.flet_app --hidden-import pingmonitor.gui.flet_theme --hidden-import pingmonitor.gui.flet_compat --hidden-import pingmonitor.gui.flet_toast --hidden-import pingmonitor.address_info --hidden-import pingmonitor.privacy --hidden-import flet_charts
if errorlevel 1 (
    echo flet pack failed, trying PyInstaller fallback...
    python -m pip install pyinstaller -q
    python -m PyInstaller PingMonitor.spec --noconfirm --distpath dist_build
    if exist dist_build\PingMonitor.exe copy /Y dist_build\PingMonitor.exe ..\PingMonitor_py.exe
    goto :done
)

if exist build\windows\PingMonitor.exe (
    copy /Y build\windows\PingMonitor.exe ..\PingMonitor_py.exe
    echo OK: ..\PingMonitor_py.exe
) else if exist dist\PingMonitor.exe (
    copy /Y dist\PingMonitor.exe ..\PingMonitor_py.exe
    echo OK: ..\PingMonitor_py.exe
)

:done
echo Done.
