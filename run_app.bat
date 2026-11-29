@echo off
REM CampusPulse AI - double-click to run on Windows. First run takes a few minutes.
setlocal
cd /d "%~dp0"
set "HERE=%~dp0"
if not "%HERE:~85,1%"=="" (
  echo This folder path is long and Windows may refuse to install packages here.
  echo Move the folder to a short path such as C:\RISA and run this file again.
  pause
  exit /b 1
)
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.12 or newer is required: https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating a virtual environment...
  %PY% -m venv .venv || goto :fail
)
".venv\Scripts\python.exe" -c "import streamlit, plotly, sqlglot, google.genai" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto :fail
)
if not exist ".env" copy /y ".env.example" ".env" >nul
echo.
echo Opening http://localhost:8501  (add GEMINI_API_KEY to .env for the live AI; without it the app runs in labelled deterministic mode)
".venv\Scripts\python.exe" -m streamlit run app.py --server.headless false
exit /b %errorlevel%
:fail
echo Setup failed. Common cause on Windows: a long folder path. Move the folder to C:\RISA and try again. See README, section 21.
pause
exit /b 1
