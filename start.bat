@echo off
setlocal
cd /d "%~dp0"

echo Starting iRacing Career HQ...

if not exist ".venv\Scripts\python.exe" (
    echo [First-Time Setup] Creating Python virtual environment...
    where python >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Python 3.11+ was not found on PATH. Please install Python from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv virtual environment.
        pause
        exit /b 1
    )
    echo [First-Time Setup] Installing Python dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install Python dependencies from requirements.txt.
        pause
        exit /b 1
    )
)

if not exist "frontend\dist\index.html" (
    where npm.cmd >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Node.js / npm was not found on PATH. Please install Node.js 18+ from https://nodejs.org/
        pause
        exit /b 1
    )
    pushd frontend
    if not exist "node_modules" (
        echo [First-Time Setup] Installing frontend packages...
        call npm.cmd install
        if errorlevel 1 (
            popd
            echo [ERROR] Failed to install frontend dependencies.
            pause
            exit /b 1
        )
    )
    echo [First-Time Setup] Building frontend...
    call npm.cmd run build
    if errorlevel 1 (
        popd
        echo [ERROR] Failed to build frontend.
        pause
        exit /b 1
    )
    popd
)

set "APP_URL=http://127.0.0.1:8000"
set "APP_BROWSER="

if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    set "APP_BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
) else if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    set "APP_BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
) else if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    set "APP_BROWSER=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
) else if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" (
    set "APP_BROWSER=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
) else if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" (
    set "APP_BROWSER=%LocalAppData%\Google\Chrome\Application\chrome.exe"
)

if defined APP_BROWSER (
    echo Launching Career HQ in standalone app window...
    start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process -FilePath '%APP_BROWSER%' -ArgumentList '--app=%APP_URL%','--window-size=1360,880'"
) else (
    echo Launching Career HQ in default browser...
    start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 2; Start-Process '%APP_URL%'"
)

".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
endlocal
