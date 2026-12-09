@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto python
py -3 bootstrap.py --install --demo --serve
set RESULT=%ERRORLEVEL%
goto done
:python
python bootstrap.py --install --demo --serve
set RESULT=%ERRORLEVEL%
:done
if not "%RESULT%"=="0" pause
exit /b %RESULT%
