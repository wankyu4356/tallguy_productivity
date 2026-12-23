@echo off
chcp 65001 >nul
setlocal
title 더벨 News Clipper - 자동 실행 해제
cd /d "%~dp0"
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

%RUN% --uninstall-schedule
echo.
pause
