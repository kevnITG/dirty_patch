@echo off
rem ======================================================================
rem  dirty patch launcher
rem
rem  1. finds a real Python 3.9+ (py launcher, python, or a usual install
rem     folder; skips the Microsoft Store "python" shortcut)
rem  2. the first time, creates a private Python environment in the
rem     folder "dirty_patch_env" next to this file and installs the pinned
rem     libraries from requirements.txt into it (about 20 MB download)
rem  3. starts the tool with that environment
rem
rem  Nothing is installed system-wide. To undo, delete "dirty_patch_env"
rem  (or %LOCALAPPDATA%\dirty_patch if this folder was read-only).
rem
rem  Optional settings (for troubleshooting):
rem    DIRTY_PATCH_PYTHON   full path of the python.exe to use
rem    DIRTY_PATCH_NO_PAUSE set to 1 to never wait for a key
rem    DIRTY_PATCH_CHECK    set to 1 to only check/install, not open the tool
rem ======================================================================
setlocal EnableExtensions DisableDelayedExpansion
title dirty patch

set "TOOLDIR=%~dp0"
set "SCRIPT=%TOOLDIR%dirty_patch_1.0.py"
set "REQS=%TOOLDIR%requirements.txt"
set "RC=0"

if not exist "%SCRIPT%" goto :noscript
if not exist "%TOOLDIR%arc_toolkit.py" goto :notoolkit
if not exist "%REQS%" goto :noreqs

rem ---- where the private environment lives -----------------------------
set "ENVDIR=%TOOLDIR%dirty_patch_env"
set "LOG=%TOOLDIR%dirty_patch_install.log"
set "ALTDIR=%LOCALAPPDATA%\dirty_patch"

rem ---- fast path: already set up and up to date --------------------------
call :env_ready "%ENVDIR%" && goto :launch
call :env_ready "%ALTDIR%\env" && (
    set "ENVDIR=%ALTDIR%\env"
    goto :launch
)

rem ---- first run (or the libraries changed): set up ----------------------
rem ---- 1. find a working Python 3.9+ --------------------------------------
set "PYEXE="
set "STUB="
set "OLDPY="

if defined DIRTY_PATCH_PYTHON call :probe "%DIRTY_PATCH_PYTHON%"
if not defined PYEXE call :probe py -3
if not defined PYEXE call :probe python
if not defined PYEXE call :probe python3
if not defined PYEXE (
    for %%V in (315 314 313 312 311 310 39) do (
        call :probe_path "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        call :probe_path "%LOCALAPPDATA%\Programs\Python\Python%%V-32\python.exe"
        call :probe_path "%ProgramFiles%\Python%%V\python.exe"
        call :probe_path "%ProgramFiles(x86)%\Python%%V-32\python.exe"
        call :probe_path "%SystemDrive%\Python%%V\python.exe"
    )
)
if not defined PYEXE goto :nopython
echo.
echo  dirty patch needs two free Python libraries: numpy and Pillow
echo  ^(they read and write the game's image and chart files^).
echo  Setting them up now. This happens once and takes a minute or two.
echo.
echo  [1/3] Using Python:
%PYEXE% -c "import sys; print('        ' + sys.executable + '  (Python ' + sys.version.split()[0] + ')')"

rem ---- 2. make the private environment (next to the tool if writable) -----
call :writable "%TOOLDIR%" || (
    set "ENVDIR=%ALTDIR%\env"
    set "LOG=%ALTDIR%\install.log"
)
if not exist "%ALTDIR%" if /i "%ENVDIR%"=="%ALTDIR%\env" mkdir "%ALTDIR%" >nul 2>nul
set "ENVPY=%ENVDIR%\Scripts\python.exe"
echo  [2/3] Creating a private Python environment in:
echo        "%ENVDIR%"
> "%LOG%" echo dirty patch install log
if exist "%ENVDIR%\pyvenv.cfg" rmdir /s /q "%ENVDIR%" >nul 2>nul
if exist "%ENVDIR%" rmdir "%ENVDIR%" >nul 2>nul
if exist "%ENVDIR%" goto :fail_envdir

set "PIPCMD="%ENVPY%" -m pip"
%PYEXE% -m venv "%ENVDIR%" >>"%LOG%" 2>&1
if not errorlevel 1 if exist "%ENVPY%" goto :have_venv

rem venv could not add pip (Python installed without pip / ensurepip)
>>"%LOG%" echo --- retrying without pip ---
if exist "%ENVDIR%\pyvenv.cfg" rmdir /s /q "%ENVDIR%" >nul 2>nul
%PYEXE% -m venv --without-pip "%ENVDIR%" >>"%LOG%" 2>&1
if errorlevel 1 goto :fail_venv
if not exist "%ENVPY%" goto :fail_venv
"%ENVPY%" -m ensurepip --upgrade >>"%LOG%" 2>&1
if not errorlevel 1 goto :have_venv
rem no ensurepip either: borrow the main Python's pip, aimed at our environment
%PYEXE% -m pip --version >>"%LOG%" 2>&1
if errorlevel 1 goto :fail_nopip
set PIPCMD=%PYEXE% -m pip --python "%ENVPY%"

:have_venv
rem ---- 3. install the pinned libraries -----------------------------------
echo  [3/3] Downloading and installing numpy and Pillow (about 20 MB)...
echo.
%PIPCMD% install --disable-pip-version-check --no-input --only-binary=:all: --retries 1 --timeout 20 --progress-bar on --log "%LOG%" -r "%REQS%"
if errorlevel 1 goto :fail_pip
"%ENVPY%" -c "import numpy, PIL" >>"%LOG%" 2>&1
if errorlevel 1 goto :fail_pip
copy /y "%REQS%" "%ENVDIR%\requirements.installed.txt" >nul
echo.
echo  Done. numpy and Pillow are installed in:
echo        "%ENVDIR%"
echo  Next time the tool opens straight away.
echo.

:launch
set "ENVPY=%ENVDIR%\Scripts\python.exe"
set "ENVPYW=%ENVDIR%\Scripts\pythonw.exe"
"%ENVPY%" -c "import tkinter" >nul 2>nul
if errorlevel 1 goto :notk
if defined DIRTY_PATCH_CHECK (
    "%ENVPY%" -c "import sys, numpy, PIL, tkinter; print('READY', sys.version.split()[0], 'numpy', numpy.__version__, 'Pillow', PIL.__version__)"
    goto :end
)
echo  Starting dirty patch...
if exist "%ENVPYW%" (
    start "" "%ENVPYW%" "%SCRIPT%"
) else (
    start "" "%ENVPY%" "%SCRIPT%"
)
goto :end


rem ======================================================================
rem  helpers
rem ======================================================================

:env_ready
rem %1 = environment folder. Succeeds if it works and matches requirements.txt
if not exist "%~1\Scripts\python.exe" exit /b 1
rem (python does the compare: fc and findstr cannot open paths with
rem  non-ASCII characters, such as an accented Windows user name)
"%~1\Scripts\python.exe" -c "import sys, numpy, PIL; r = lambda f: open(f, 'rb').read(); sys.exit(r(sys.argv[1]) != r(sys.argv[2]))" "%REQS%" "%~1\requirements.installed.txt" >nul 2>nul || exit /b 1
exit /b 0

:probe
rem %* = a command that starts Python. Sets PYEXE if it is a real Python 3.9+.
rem Exit codes: 0 good, 3 too old, 9009 = not found (or the Store shortcut).
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 3)" >nul 2>nul
set "PRC=%errorlevel%"
if "%PRC%"=="0" (
    set PYEXE=%*
    exit /b 0
)
if "%PRC%"=="3" set OLDPY=%*
if /i "%~1"=="python" if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" if not "%PRC%"=="3" set "STUB=1"
exit /b 1

:probe_path
if defined PYEXE exit /b 0
if exist "%~1" call :probe "%~1"
exit /b 0

:writable
rem %1 = folder. Succeeds if we can create files there.
set "WTEST=%~1dirty_patch_write_test.tmp"
(> "%WTEST%" echo x) >nul 2>nul || exit /b 1
del "%WTEST%" >nul 2>nul
exit /b 0

:maybe_pause
if defined DIRTY_PATCH_NO_PAUSE exit /b 0
echo.
pause
exit /b 0


rem ======================================================================
rem  problems -- each says what is wrong, why, and the one thing to do
rem ======================================================================

:nopython
echo.
echo  ----------------------------------------------------------------
if defined OLDPY goto :oldpython
if defined STUB (
    echo  PROBLEM: Python is not really installed.
    echo  The "python" command on this PC is only a Microsoft Store
    echo  shortcut, not a real Python, so this tool cannot run yet.
) else (
    echo  PROBLEM: Python is not installed ^(or Windows cannot find it^).
    echo  This tool is written in Python, so it needs Python to run.
)
echo.
echo  WHAT TO DO:
echo    1. Open https://www.python.org/downloads/ and click the yellow
echo       "Download Python" button.
echo    2. Run the installer. On its first screen tick
echo       "Add python.exe to PATH", then click "Install Now".
echo    3. Double-click dirty_patch_1.0.bat again. Everything else is
echo       set up automatically.
echo  ----------------------------------------------------------------
set "RC=10"
call :maybe_pause
goto :end

:oldpython
echo  PROBLEM: your Python is too old for this tool.
echo  Found:
%OLDPY% --version
echo  This tool needs Python 3.9 or newer.
echo.
echo  WHAT TO DO:
echo    1. Open https://www.python.org/downloads/ and install the
echo       current version ^(tick "Add python.exe to PATH"^). Your old
echo       Python can stay installed.
echo    2. Double-click dirty_patch_1.0.bat again.
echo  ----------------------------------------------------------------
set "RC=11"
call :maybe_pause
goto :end

:fail_pip
echo.
echo  ----------------------------------------------------------------
rem "type" (built into cmd) reads non-ASCII paths; findstr alone cannot
type "%LOG%" 2>nul | findstr /i /c:"NewConnectionError" /c:"getaddrinfo" /c:"ProxyError" /c:"Max retries exceeded" /c:"ConnectTimeout" /c:"Read timed out" /c:"SSLError" /c:"CERTIFICATE_VERIFY_FAILED" /c:"Name or service not known" /c:"No connection could be made" >nul 2>nul
if not errorlevel 1 goto :fail_offline
echo  PROBLEM: installing numpy and Pillow failed.
echo  The tool cannot start without them. Your game folder was not changed.
echo.
echo  WHAT TO DO: copy this whole line into a Command Prompt and press Enter:
echo.
echo    %PIPCMD% install -r "%REQS%"
echo.
echo  If that fails too, send this file to whoever gave you the tool:
echo    "%LOG%"
echo  ----------------------------------------------------------------
set "RC=20"
call :maybe_pause
goto :end

:fail_offline
echo  PROBLEM: could not download numpy and Pillow.
echo  This PC could not reach pypi.org ^(the official Python package site^).
echo  The download is needed only once. Your game folder was not changed.
echo.
echo  WHAT TO DO: connect to the internet, then double-click
echo  dirty_patch_1.0.bat again.
echo  ^(If you are online: a VPN, proxy, firewall or antivirus may be
echo  blocking pypi.org. Details are in "%LOG%"^)
echo  ----------------------------------------------------------------
set "RC=21"
call :maybe_pause
goto :end

:fail_nopip
echo.
echo  ----------------------------------------------------------------
echo  PROBLEM: this Python was installed without pip, Python's package
echo  installer, so the libraries the tool needs cannot be installed.
echo.
echo  WHAT TO DO:
echo    1. Open "Add or remove programs", find Python, click Modify.
echo    2. Tick "pip", click Next, then Install.
echo    3. Double-click dirty_patch_1.0.bat again.
echo  Details: "%LOG%"
echo  ----------------------------------------------------------------
set "RC=22"
call :maybe_pause
goto :end

:fail_venv
echo.
echo  ----------------------------------------------------------------
echo  PROBLEM: could not create the private Python environment in
echo    "%ENVDIR%"
echo  Your game folder was not changed.
echo.
echo  WHAT TO DO: copy this whole line into a Command Prompt, press Enter,
echo  and send what it prints to whoever gave you the tool:
echo.
echo    %PYEXE% -m venv "%ENVDIR%"
echo.
echo  Details: "%LOG%"
echo  ----------------------------------------------------------------
set "RC=23"
call :maybe_pause
goto :end

:fail_envdir
echo.
echo  ----------------------------------------------------------------
echo  PROBLEM: the folder below already exists and is not one this tool
echo  made, so it was left alone:
echo    "%ENVDIR%"
echo.
echo  WHAT TO DO: rename or delete that folder, then double-click
echo  dirty_patch_1.0.bat again.
echo  ----------------------------------------------------------------
set "RC=24"
call :maybe_pause
goto :end

:notk
echo.
echo  ----------------------------------------------------------------
echo  PROBLEM: your Python was installed without "tcl/tk", the part
echo  Python uses to draw windows, so the tool's window cannot open.
echo.
echo  WHAT TO DO:
echo    1. Open "Add or remove programs", find Python, click Modify.
echo    2. Tick "tcl/tk and IDLE", click Next, then Install.
echo    3. Double-click dirty_patch_1.0.bat again.
echo  ----------------------------------------------------------------
set "RC=25"
call :maybe_pause
goto :end

:noscript
echo  PROBLEM: could not find dirty_patch_1.0.py next to this file:
echo    "%SCRIPT%"
echo  WHAT TO DO: put dirty_patch_1.0.bat, dirty_patch_1.0.py,
echo  arc_toolkit.py and requirements.txt together in your game folder.
set "RC=30"
call :maybe_pause
goto :end

:notoolkit
echo  PROBLEM: could not find arc_toolkit.py next to this file.
echo  WHAT TO DO: put dirty_patch_1.0.bat, dirty_patch_1.0.py,
echo  arc_toolkit.py and requirements.txt together in your game folder.
set "RC=31"
call :maybe_pause
goto :end

:noreqs
echo  PROBLEM: could not find requirements.txt next to this file.
echo  It lists the libraries the tool installs for itself.
echo  WHAT TO DO: put dirty_patch_1.0.bat, dirty_patch_1.0.py,
echo  arc_toolkit.py and requirements.txt together in your game folder.
set "RC=32"
call :maybe_pause
goto :end

:end
endlocal & exit /b %RC%
