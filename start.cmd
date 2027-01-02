@echo off
rem Double-click to run Anu.ai on this computer.
cd /d "%~dp0"
if not exist .env (
  copy .env.example .env >nul
  echo A .env file was created. Put your OPENROUTER_API_KEY in it, save, then close Notepad.
  notepad .env
)
if not exist .venv\Scripts\python.exe (
  echo Setting up, this happens only once...
  py -3.12 -m venv .venv || goto :failed
)
rem Installs again after an update that needs something new.
fc /b requirements.txt .venv\installed.txt >nul 2>nul
if errorlevel 1 (
  echo Installing what Anu needs...
  .venv\Scripts\python -m ensurepip -q 2>nul
  .venv\Scripts\python -m pip install -q -r requirements.txt || goto :failed
  copy /y requirements.txt .venv\installed.txt >nul
)
start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:8000"
echo Anu.ai is running at http://localhost:8000  -  close this window to stop it.
.venv\Scripts\python -m uvicorn --factory anu.app:create_app --host localhost --port 8000
if errorlevel 1 goto :failed
exit /b
:failed
echo.
echo Anu.ai could not start. The message above says why.
pause
