@echo off
setlocal
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto failed
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AQUILINE --icon assets\app-icon.ico --add-data "assets;assets" --collect-all pillow_heif --collect-all PIL app.py
if errorlevel 1 goto failed
echo.
echo Built "%~dp0dist\AQUILINE.exe"
pause
exit /b 0
:failed
echo.
echo Build failed. Review the error above.
pause
exit /b 1
