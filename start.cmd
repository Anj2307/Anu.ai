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
if not exist .venv\installed.txt (
  .venv\Scripts\python -m ensurepip -q 2>nul
  .venv\Scripts\python -m pip install -q -r requirements.txt || goto :failed
  echo ok> .venv\installed.txt
)
start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:8000"
echo Anu.ai is running at http://localhost:8000  -  close this window to stop it.
.venv\Scripts\python -m uvicorn --factory anu.app:create_app --host 127.0.0.1 --port 8000
if errorlevel 1 goto :failed
exit /b
:failed
echo.
echo Anu.ai could not start. The message above says why.
pause
