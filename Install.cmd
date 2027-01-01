@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
echo Course Paper Skills 2.2.0   ^|   Current Windows user
set "PYTHON_RUN="
py -3 -I -B -c "import sys; sys.exit(0 if sys.version_info.major==3 and sys.version_info.minor in range(10,1000) else 1)" >nul 2>&1
if not errorlevel 1 set "PYTHON_RUN=py -3"
if defined PYTHON_RUN goto ready
python -I -B -c "import sys; sys.exit(0 if sys.version_info.major==3 and sys.version_info.minor in range(10,1000) else 1)" >nul 2>&1
if not errorlevel 1 set "PYTHON_RUN=python"
if not defined PYTHON_RUN goto missing
:ready
%PYTHON_RUN% -I -B -X utf8 "%~dp0manage.py" plan
if errorlevel 1 goto failed
echo.
choice /C YN /N /M "Install the five skills for this Windows user? [Y/N] "
if errorlevel 2 goto stopped
if not errorlevel 1 goto stopped
%PYTHON_RUN% -I -B -X utf8 "%~dp0manage.py" install
if errorlevel 1 goto failed
%PYTHON_RUN% -I -B -X utf8 "%~dp0manage.py" verify
if errorlevel 1 goto failed
echo.
echo Installation verified. Optional tool inventory follows.
%PYTHON_RUN% -I -B -X utf8 "%~dp0manage.py" doctor
if errorlevel 1 goto diag
echo Open a new conversation and check the five skills.
pause
exit /b 0
:missing
echo Python 3.10+ not found via py -3 or python. See README.txt.
pause
exit /b 2
:failed
echo Please check the messages above. See README.txt before retrying.
pause
exit /b 1
:diag
echo Installation verified. Optional tool inventory could not finish.
pause
exit /b 3
:stopped
echo Stopped before installation.
pause
exit /b 0
