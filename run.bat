@echo off
setlocal enabledelayedexpansion

set "fileList="

for %%f in (*.csv) do (
    echo %%f | findstr /I /B /C:"out_" >nul
    if errorlevel 1 (
        if defined fileList (
            set "fileList=!fileList! "%%f""
        ) else (
            set "fileList="%%f""
        )
    )
)

if defined fileList (
    echo Processing !fileList!
    python3.9.exe .\bank_csv_converter.py !fileList!
) else (
    echo No CSV files found.
)
