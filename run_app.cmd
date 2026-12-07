@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem то же, что run_app.bat — на случай, если .bat не открывается
set PY=py -3
%PY% -c "import sys" >nul 2>nul
if errorlevel 1 set PY=python
%PY% -c "import sys" >nul 2>nul
if errorlevel 1 (
    echo Python не найден. Установите его с python.org,
    echo отметив галочку "Add Python to PATH".
    pause
    exit /b 1
)

%PY% -c "import fitz, PIL" >nul 2>nul
if errorlevel 1 (
    echo Первый запуск: устанавливаю pymupdf и pillow...
    %PY% -m pip install --upgrade "pymupdf>=1.24" pillow
    if errorlevel 1 (
        echo.
        echo Не получилось установить. Проверьте интернет и выполните вручную:
        echo   %PY% -m pip install "pymupdf>=1.24" pillow
        pause
        exit /b 1
    )
)

%PY% menu_app.py
if errorlevel 1 pause
