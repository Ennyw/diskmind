@echo off
rem Double-click to open Mise in its own window.
rem Which Python: MISE_PYTHON if set, else the path in %USERPROFILE%\.mise\python.txt, else .venv, else python on PATH.
cd /d "%~dp0"
if "%MISE_PYTHON%"=="" if exist "%USERPROFILE%\.mise\python.txt" set /p MISE_PYTHON=<"%USERPROFILE%\.mise\python.txt"
if "%MISE_PYTHON%"=="" if exist ".venv\Scripts\python.exe" set "MISE_PYTHON=.venv\Scripts\python.exe"
if "%MISE_PYTHON%"=="" set "MISE_PYTHON=python"
"%MISE_PYTHON%" -m mise
if errorlevel 1 pause
