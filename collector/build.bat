@echo off
setlocal
cd /d "%~dp0"
rem Gera dist\coletor.exe: um arquivo so, sem console, o menor possivel.
rem Precisa de Python 3.10+; a janela usa o WebView2 que ja vem no Windows 11.

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo Python 3.10+ nao encontrado. Instale com: winget install Python.Python.3.12
        pause
        exit /b 1
    )
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller
if errorlevel 1 (
    echo Falha ao instalar dependencias.
    pause
    exit /b 1
)

rem Cortes de tamanho: bytecode otimizado (--optimize 2), sem os modulos da biblioteca padrao e as outras interfaces
rem do pywebview que o programa nao usa, e sem UPX (antivirus costuma reclamar de exe comprimido).
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --noconsole --optimize 2 ^
    --name coletor --add-data "ui;ui" ^
    --exclude-module tkinter --exclude-module unittest --exclude-module pydoc --exclude-module doctest ^
    --exclude-module test --exclude-module setuptools --exclude-module pip ^
    --exclude-module numpy --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 --exclude-module PySide6 ^
    --exclude-module qtpy --exclude-module gi --exclude-module cefpython3 --exclude-module sqlite3 ^
    --exclude-module xmlrpc --exclude-module lib2to3 --exclude-module curses ^
    coletor.py
if errorlevel 1 (
    echo Falha ao gerar o exe.
    pause
    exit /b 1
)
for %%F in (dist\coletor.exe) do echo. & echo Pronto: %%~fF  ^(%%~zF bytes^)
if /i not "%~1"=="nopause" pause
