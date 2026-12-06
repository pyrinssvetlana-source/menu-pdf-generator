@echo off
chcp 65001 >nul
py -3 menu_pdf.py --layout layout.json --data items.csv --out out --png --sheet
pause
