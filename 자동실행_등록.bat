@echo off
chcp 65001 >nul
setlocal
title 더벨 News Clipper - 자동 실행 등록
cd /d "%~dp0"
echo ============================================================
echo    매일 아침 자동 클리핑 등록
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

set "AT=%~1"
if "%AT%"=="" set /p AT=실행 시각을 입력하세요 [HH:MM, 그냥 Enter 는 10:10]: 
if "%AT%"=="" set "AT=10:10"

echo.
echo [1/2] 실행 전 점검
%RUN% --auto-preflight
echo.
echo [2/2] 작업 스케줄러 등록 - 평일 %AT%
%RUN% --install-schedule --time %AT%
echo.
echo   - 이 PC 가 켜져 있고 Windows 에 로그인돼 있으면 됩니다. 화면 잠금은 괜찮습니다.
echo   - 그 시각에 꺼져 있었으면 켜고 로그인하는 대로 시작합니다.
echo   - 프로그램의 설정 화면 [자동화] 에서도 똑같이 켜고 끌 수 있습니다.
echo   - 지금 한 번 시험해 보려면:  자동실행_시험.bat
echo   - 해제하려면:               자동실행_해제.bat
echo.
pause
