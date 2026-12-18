@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  set PYTHON=py
) else (
  set PYTHON=python
)
if not exist .venv (
  %PYTHON% -m venv .venv
  if errorlevel 1 goto :error
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
if errorlevel 1 goto :error
python app.py
goto :end
:error
echo Setup failed. Install Python 3.10+ and check your network, then retry.
pause
:end
endlocal
