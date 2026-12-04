@echo off
setlocal
python --version >nul 2>&1
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/windows/
    pause
    exit /b 1
)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r build_requirements.txt
pyinstaller --clean --noconfirm --name EK896-Audio-Monitor --windowed --onefile app.py
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)
echo.
echo Build complete: dist\EK896-Audio-Monitor.exe
pause
