@echo off
rem Start the simulator on Windows (double-click or cmd). Calls run.ps1.
rem Extra arguments are passed on, e.g.:  deploy\run.bat --config my.yaml
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
