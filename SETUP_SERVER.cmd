@echo off
chcp 65001 >nul
if "%~1"=="" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0import-server-setup.ps1"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0import-server-setup.ps1" -Archive "%~1"
)
if errorlevel 1 pause
