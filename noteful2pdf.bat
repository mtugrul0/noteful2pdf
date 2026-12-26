@echo off
rem Drag and drop .noteful or .zip files onto this file to convert them to PDF.
chcp 65001 >nul
py "%~dp0noteful2pdf.py" --ask %*
pause
