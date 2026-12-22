@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Tomap - construction
echo.
echo  ==============================================
echo    Tomap : creation de Tomap.exe
echo  ==============================================
echo.

rem --- 1. Trouver Python (3.12 / 3.13 de preference : la fenetre integree en a besoin)
set "PY="
for %%v in (3.12 3.13 3.11) do (
  if not defined PY (
    py -%%v --version >nul 2>nul && set "PY=py -%%v"
  )
)
if not defined PY ( py -3 --version >nul 2>nul && set "PY=py -3" )
if not defined PY ( python --version >nul 2>nul && set "PY=python" )
if not defined PY (
  echo  Python n'est pas installe sur ce PC.
  echo.
  choice /c ON /m " L'installer maintenant (Python 3.12, via winget) "
  if errorlevel 2 exit /b 1
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  echo.
  echo  Python est installe. Ferme cette fenetre puis relance build.bat.
  pause
  exit /b 0
)
for /f "delims=" %%i in ('%PY% --version') do echo  Python trouve : %%i
echo.

rem --- 2. Environnement isole + dependances
if not exist ".venv\Scripts\python.exe" (
  echo  [1/3] Creation de l'environnement...
  %PY% -m venv .venv || goto :fail
)
echo  [2/3] Installation des outils (1 a 2 minutes la premiere fois)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet --disable-pip-version-check
".venv\Scripts\python.exe" -m pip install pyinstaller psutil --quiet --disable-pip-version-check || goto :fail
".venv\Scripts\python.exe" -m pip install pywebview --quiet --disable-pip-version-check
if errorlevel 1 (
  echo  ! pywebview n'a pas pu s'installer : Tomap s'ouvrira dans ton navigateur au lieu d'une fenetre.
)

rem --- 3. Construction de l'exe
echo  [3/3] Construction de Tomap.exe...
set "NATIF="
if exist "native\tomapscan.dll" set "NATIF=--add-binary native/tomapscan.dll;."
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name Tomap --icon icon.ico --add-data "web;web" --add-data "version.txt;." %NATIF% app.py >build.log 2>&1 || goto :fail
copy /y "dist\Tomap.exe" "Tomap.exe" >nul
echo.
echo  ==============================================
echo    Termine !  Tomap.exe est dans ce dossier.
echo  ==============================================
echo.
echo  Astuce : clic droit sur Tomap.exe ^> "Executer en tant qu'administrateur"
echo  pour analyser aussi les dossiers proteges par Windows.
echo.
explorer /select,"%~dp0Tomap.exe"
pause
exit /b 0

:fail
echo.
echo  Une erreur s'est produite. Le detail est dans build.log (s'il existe).
pause
exit /b 1
