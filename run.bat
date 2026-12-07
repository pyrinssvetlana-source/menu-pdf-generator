@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem ищем Python: сначала ланчер py, затем python из PATH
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

rem первый запуск: доставляем зависимости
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

%PY% menu_pdf.py --layout layout.json --data items.csv --out out --png --sheet
if errorlevel 1 pause
