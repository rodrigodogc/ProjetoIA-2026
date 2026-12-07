@echo off
setlocal
cd /d "%~dp0"
rem Gera dist\inferidor.exe: um arquivo so, sem console, o menor possivel. Leva dentro o modelo modelos\modelo_real.joblib;
rem modelos colocados na pasta "modelos" ao lado do .exe tem preferencia. Precisa de Python 3.10+.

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

rem Cortes de tamanho: bytecode otimizado (--optimize 2), sem UPX (antivirus costuma reclamar de exe comprimido) e sem os
rem pacotes pesados que o programa nao usa (o scikit-learn so entra para abrir o modelo; scipy/numpy so para o sinal).
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --noconsole --optimize 2 ^
    --name inferidor --add-data "modelos\modelo_real.joblib;modelos" ^
    --hidden-import sklearn.ensemble._forest --hidden-import sklearn.tree._classes --hidden-import sklearn.tree._tree ^
    --exclude-module matplotlib --exclude-module pandas --exclude-module PIL --exclude-module IPython --exclude-module pytest ^
    --exclude-module test --exclude-module setuptools ^
    --exclude-module pip --exclude-module sqlite3 --exclude-module xmlrpc --exclude-module lib2to3 --exclude-module curses ^
    --exclude-module numba --exclude-module torch --exclude-module tensorflow --exclude-module sympy --exclude-module dask ^
    inferidor.py
if errorlevel 1 (
    echo Falha ao gerar o exe.
    pause
    exit /b 1
)
for %%F in (dist\inferidor.exe) do echo. & echo Pronto: %%~fF  ^(%%~zF bytes^)
if /i not "%~1"=="nopause" pause
