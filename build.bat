@echo off
echo Building Receipt Tracker...
echo.

REM Install dependencies
pip install -r requirements.txt
if errorlevel 1 (
    echo Failed to install dependencies
    pause
    exit /b 1
)

REM Build with PyInstaller
pyinstaller receipt_tracker.spec --noconfirm
if errorlevel 1 (
    echo Build failed
    pause
    exit /b 1
)

echo.
echo Build complete! Output in dist\ReceiptTracker\
pause
