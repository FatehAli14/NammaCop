@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title Namma Cop: Bengaluru Streets - Split-Compute Launcher

echo ============================================================================
echo   NAMMA COP: BENGALURU STREETS  (Godot 4 Forward+ + OpenVINO Sidecar)
echo   Silk Board / Indiranagar District  ^|  Intel AI PC Hackathon (Track 1)
echo   dGPU (RTX 3050 6GB) : Godot 4 Forward+ PBR, SSR, SSAO, Bloom, Ragdoll
echo   Intel i5-12450HX    : 100%% Offline OpenVINO GenAI Sidecar (Port 8765)
echo ============================================================================
echo.

:: 1. Resolve Python (.venv preferred, else system PATH)
set "PYTHON_EXE=python"
if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
    echo [INFO] Activated virtual environment: .venv
) else if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
    echo [INFO] Using local virtual environment: .venv\Scripts\python.exe
) else (
    where python >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python was not found in PATH and .venv does not exist.
        echo         Create a virtual environment and install sidecar dependencies:
        echo           python -m venv .venv
        echo           .venv\Scripts\pip install -r ai_backend\requirements.txt
        pause
        exit /b 1
    )
    echo [INFO] Using system Python from PATH.
)

:: Verify FastAPI & Uvicorn are available for the local sidecar
"%PYTHON_EXE%" -c "import fastapi, uvicorn, pydantic" >nul 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] Missing sidecar Python packages ^(fastapi, uvicorn, pydantic^).
    echo         Install OpenVINO sidecar dependencies with:
    echo           "%PYTHON_EXE%" -m pip install -r ai_backend\requirements.txt
    echo.
    pause
    exit /b 1
)

if not exist "ai_backend\models\Qwen2.5-1.5B-Instruct-int4-ov\*.xml" (
    if not exist "models\Qwen2.5-1.5B-Instruct-int4-ov\*.xml" (
        echo [INFO] OpenVINO INT4 weights not found yet. Sidecar will use 100%% offline
        echo        deterministic Bengaluru persona fallback until you run:
        echo          "%PYTHON_EXE%" ai_backend\setup_model.py
        echo.
    )
)

:: 2. Start Python FastAPI OpenVINO Sidecar in a dedicated background window
echo [SIDECAR] Starting 100%% offline Intel OpenVINO GenAI server on 127.0.0.1:8765...
start "NammaCop OpenVINO Sidecar" cmd /k "cd /d "%~dp0" && "%PYTHON_EXE%" ai_backend\ai_server.py --host 127.0.0.1 --port 8765"

:: 3. Poll http://127.0.0.1:8765/health briefly until ready
echo [WAIT] Polling http://127.0.0.1:8765/health ...
set "SIDECAR_READY=0"
for /L %%I in (1,1,12) do (
    if "!SIDECAR_READY!"=="0" (
        powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8765/health' -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
        if not errorlevel 1 (
            set "SIDECAR_READY=1"
            echo [OK] OpenVINO Sidecar is live at http://127.0.0.1:8765/health
        ) else (
            timeout /t 1 /nobreak >nul
        )
    )
)

if "%SIDECAR_READY%"=="0" (
    echo [WARN] Sidecar is still warming up ^(or model is loading^). Continuing launch...
)

echo.

:: 4. Launch Godot 4 Frontend (Exported .exe, %GODOT4_EXE%, or godot4/godot in PATH)
if exist "%~dp0godot_game\NammaCop.exe" (
    echo [LAUNCH] Starting exported Godot 4 build: godot_game\NammaCop.exe
    start "" "%~dp0godot_game\NammaCop.exe"
    goto :done
)

if defined GODOT4_EXE (
    if exist "%GODOT4_EXE%" (
        echo [LAUNCH] Starting Godot 4 via GODOT4_EXE: "%GODOT4_EXE%"
        start "" "%GODOT4_EXE%" --path "%~dp0godot_game"
        goto :done
    )
)

for %%G in (godot4 godot Godot_v4.3-stable_win64.exe Godot_v4.2-stable_win64.exe) do (
    where %%G >nul 2>&1
    if not errorlevel 1 (
        echo [LAUNCH] Starting Godot 4 ^(%%G^) on godot_game\...
        start "" %%G --path "%~dp0godot_game"
        goto :done
    )
)

echo ============================================================================
echo   [INFO] Godot 4 binary was not auto-detected on PATH or %%GODOT4_EXE%%.
echo   The Intel OpenVINO Sidecar is ALREADY RUNNING in the background window!
echo.
echo   To run the 3D game:
echo     1. Install Godot 4.3+ ^(Standard, Forward+^) from https://godotengine.org/
echo     2. Open Godot 4 -> Import -> select:
echo          %~dp0godot_game\project.godot
echo     3. Press F5 to play ^(or set GODOT4_EXE=C:\Path\To\Godot_v4.exe^).
echo ============================================================================
pause

:done
endlocal
exit /b 0
