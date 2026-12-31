@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py grade.py %*) else (python grade.py %*)
