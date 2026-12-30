@echo off
setlocal enabledelayedexpansion

if not "%~1"=="" goto explicit_files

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
    call :run_converter !fileList!
    exit /b !errorlevel!
) else (
    echo No CSV files found.
    exit /b 1
)

:explicit_files
set "fileList="
set "converterOptions="
:collect_files
if "%~1"=="" goto run_explicit_files
if "%~1"=="--preserve-repeated-rows" goto preserve_repeated_rows
set "fileList=!fileList! "%~1""
shift
goto collect_files

:preserve_repeated_rows
set "converterOptions=--preserve-repeated-rows"
shift
goto collect_files

:run_explicit_files
if not defined fileList exit /b 2
echo Processing explicitly selected files: !fileList!
call :run_converter !fileList! --output out_combined.csv !converterOptions!
exit /b !errorlevel!

:run_converter
if defined BANK_CONVERTER_PYTHON (
    "%BANK_CONVERTER_PYTHON%" "%~dp0bank_csv_converter.py" %*
) else (
    python3.9.exe "%~dp0bank_csv_converter.py" %*
)
exit /b %errorlevel%
