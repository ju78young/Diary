@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"
title 누룽지 다이어리 · PC

echo.
echo   누룽지 다이어리 - Windows PC
echo   ------------------------------------
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  where python3 >nul 2>nul && set "PY=python3"
)

if defined PY goto run

echo   이 PC 에 파이썬(Python)이 없어 자동으로 설치를 시도합니다.
echo   (처음 한 번만, 1~2분 걸립니다)
echo.
where winget >nul 2>nul
if errorlevel 1 goto manual

winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
echo.
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if defined PY goto run

:manual
echo   파이썬을 자동으로 설치하지 못했습니다.
echo   아래 주소에서 Python 3 을 받아 "Add Python to PATH" 를 체크하고 설치한 뒤,
echo   이 파일을 다시 실행해 주세요.
echo.
start https://www.python.org/downloads/windows/
echo   설치가 끝나면 이 창을 닫고 [누룽지 다이어리 실행.bat] 을 다시 눌러 주세요.
pause
exit /b 1

:run
%PY% server.py
if errorlevel 1 (
  echo.
  echo   다이어리를 시작하지 못했습니다. 위 오류 내용을 확인해 주세요.
  pause
)
exit /b 0
