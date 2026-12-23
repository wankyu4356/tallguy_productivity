@echo off
chcp 65001 >nul
setlocal
title 더벨 보안프로그램 포트 보호
cd /d "%~dp0"
echo ============================================================
echo    더벨 보안프로그램 9999 포트 - 외부 접근 차단
echo ============================================================
echo.
echo   더벨 보안프로그램은 이 PC 의 9999 포트에서 기기 인증키를 내어 줍니다.
echo   같은 네트워크의 다른 PC 가 그 포트에 접근하지 못하도록 방화벽 규칙을
echo   추가합니다. 이 PC 안에서의 더벨 로그인에는 영향이 없습니다.
echo.

net session >nul 2>&1
if errorlevel 1 (
    echo [문제] 관리자 권한이 필요합니다.
    echo   이 파일을 마우스 오른쪽 버튼으로 눌러 "관리자 권한으로 실행" 하세요.
    pause
    exit /b 1
)

netsh advfirewall firewall delete rule name="thebellCert 9999 inbound block" >nul 2>&1
netsh advfirewall firewall add rule name="thebellCert 9999 inbound block" dir=in action=block protocol=TCP localport=9999
if errorlevel 1 (
    echo [문제] 규칙을 추가하지 못했습니다.
    pause
    exit /b 1
)
echo.
echo   완료. 되돌리려면 아래 명령을 관리자 권한 명령 프롬프트에서 실행하세요:
echo   netsh advfirewall firewall delete rule name="thebellCert 9999 inbound block"
echo.
pause
