@echo off
cd /d "%~dp0"
echo Getting P0ltergeist ready...
py -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo Could not set up P0ltergeist. Check that Python 3.10+ from python.org is installed and you are online.
  pause
  exit /b 1
)
start "" pyw P0ltergeist.pyw
