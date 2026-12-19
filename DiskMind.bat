@echo off
rem Double-click to open DiskMind in its own window.
rem Which Python: DISKMIND_PYTHON if set, else the path in %USERPROFILE%\.diskmind\python.txt, else .venv, else python on PATH.
cd /d "%~dp0"
if "%DISKMIND_PYTHON%"=="" if exist "%USERPROFILE%\.diskmind\python.txt" set /p DISKMIND_PYTHON=<"%USERPROFILE%\.diskmind\python.txt"
if "%DISKMIND_PYTHON%"=="" if exist "%USERPROFILE%\.mise\python.txt" set /p DISKMIND_PYTHON=<"%USERPROFILE%\.mise\python.txt"
if "%DISKMIND_PYTHON%"=="" if exist ".venv\Scripts\python.exe" set "DISKMIND_PYTHON=.venv\Scripts\python.exe"
if "%DISKMIND_PYTHON%"=="" set "DISKMIND_PYTHON=python"
"%DISKMIND_PYTHON%" -m diskmind
if errorlevel 1 pause
