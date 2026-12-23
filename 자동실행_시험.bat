@echo off
chcp 65001 >nul
setlocal
title 더벨 News Clipper - 자동 실행 시험
cd /d "%~dp0"
echo ============================================================
echo    자동 클리핑 시험 실행
echo    끝까지 만들어 보되, 전달과 알림은 하지 않습니다.
echo ============================================================
echo.
REM ---- 실행 파일 또는 소스 찾기: 이 폴더, 설치된 앱, dist, 소스 순서 -------
set "RUN="
set "APPKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{A4A81F85-3136-4065-A11B-A315E39AA9CD}_is1"
if exist "%~dp0TheBellNewsClipper.exe" set "RUN="%~dp0TheBellNewsClipper.exe""
if not defined RUN for /f "tokens=2,*" %%A in ('reg query "%APPKEY%" /v InstallLocation 2^>nul ^| find "REG_SZ"') do if exist "%%BTheBellNewsClipper.exe" set "RUN="%%BTheBellNewsClipper.exe""
if not defined RUN if exist "%~dp0dist\TheBellNewsClipper.exe" set "RUN="%~dp0dist\TheBellNewsClipper.exe""
if not defined RUN if exist "%~dp0.venv\Scripts\python.exe" if exist "%~dp0launcher.py" set "RUN="%~dp0.venv\Scripts\python.exe" "%~dp0launcher.py""
if not defined RUN (
    echo [문제] TheBellNewsClipper.exe 를 찾을 수 없습니다.
    echo   이 배치 파일을 실행 파일과 같은 폴더에 두거나, 먼저 빌드.bat 을 실행하세요.
    pause
    exit /b 1
)

%RUN% --auto --dry-run --force
echo.
echo   결과물과 실행 보고서는 archive 폴더의 '오늘 날짜 시험' 폴더에 있습니다.
echo   알림이 오는지만 확인하려면:  TheBellNewsClipper.exe --notify-test
echo.
pause
