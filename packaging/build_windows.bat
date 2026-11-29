@echo off
REM ===== VTS Auto Expression - build Windows exe =====
REM Requires Python 3.11 (python.org, check "Add python.exe to PATH" when installing).
REM Double-click this file. Output: dist\VTSAutoExpression\ and dist\VTSAutoExpression-windows.zip
cd /d "%~dp0\.."

where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3.11") else (set "PY=python")

echo [1/4] Creating build environment...
%PY% -m venv .venv-build || goto :fail
call .venv-build\Scripts\activate.bat || goto :fail

echo [2/4] Installing packages (first time takes a few minutes)...
python -m pip install --upgrade pip >nul
pip install -r requirements.txt pyinstaller || goto :fail

echo [3/4] Building exe...
pyinstaller packaging\vts_auto.spec --noconfirm --distpath dist --workpath build || goto :fail
REM config.json is NOT copied: testers start from defaults and the setup wizard configures their own model
copy /Y TESTER_GUIDE.md dist\VTSAutoExpression\ >nul
copy /Y README.md dist\VTSAutoExpression\ >nul

echo [4/4] Self test...
dist\VTSAutoExpression\vts_auto_cli.exe selftest || goto :fail
if exist dist\VTSAutoExpression\config.json del /q dist\VTSAutoExpression\config.json
if exist dist\VTSAutoExpression\data rmdir /s /q dist\VTSAutoExpression\data
echo Creating zip (waits if antivirus is still scanning the new exe)...
powershell -NoProfile -Command "$ok=$false; for($i=1; $i -le 10 -and -not $ok; $i++){ try { Compress-Archive -Force -Path 'dist\VTSAutoExpression' -DestinationPath 'dist\VTSAutoExpression-windows.zip' -ErrorAction Stop; $ok=$true } catch { Write-Host ('  file busy, retry ' + $i + '/10'); Start-Sleep -Seconds 3 } }; if(-not $ok){ exit 1 }"
if errorlevel 1 (
  echo [WARN] Zip failed, but the exe folder is fine: dist\VTSAutoExpression\VTSAutoExpression.exe
  echo        Close any running VTSAutoExpression / vts_auto_cli and run this script again to make the zip.
  pause
  exit /b 0
)

echo.
echo DONE. Run dist\VTSAutoExpression\VTSAutoExpression.exe
echo Zip for sharing: dist\VTSAutoExpression-windows.zip
pause
exit /b 0

:fail
echo.
echo [FAILED] See the error message above.
pause
exit /b 1
