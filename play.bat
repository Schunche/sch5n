@echo off
rem Starts the game. Double click this file.
rem On the first run it installs uv, which downloads the right Python and
rem everything the game needs. Later runs start straight away.
rem Extra arguments are passed on, e.g. "play.bat view --edit --map mymap".
setlocal
cd /d "%~dp0"

if not exist pyproject.toml (
    echo The game's files are not here. Extract the whole ZIP first, then double click play.bat in the folder it made.
    if not defined CI pause
    exit /b 1
)

where uv >nul 2>nul
if errorlevel 1 (
    echo Installing uv, the tool that runs the game. This happens only once.
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
)
where uv >nul 2>nul
if errorlevel 1 (
    echo.
    echo uv could not be installed, so the game cannot start. Check your internet connection and double click play.bat again. See GETTING_STARTED.md, section "Problems".
    if not defined CI pause
    exit /b 1
)

set "ASKED=%APPDATA%\sch5n\shortcuts-asked"
if not exist "%ASKED%" (
    echo.
    choice /c YN /m "Add the game to the Start menu and the Desktop"
    if not errorlevel 2 call "%~dp0install-desktop.bat"
    if not exist "%APPDATA%\sch5n" mkdir "%APPDATA%\sch5n"
    echo asked> "%ASKED%"
)

uv run --no-dev --python 3.15 sch5n %*
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo.
    echo Something went wrong. See GETTING_STARTED.md, section "Problems".
    if not defined CI pause
)
exit /b %result%
