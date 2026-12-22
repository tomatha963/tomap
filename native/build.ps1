# Compile le lecteur de dossiers avec Visual C++ (utilisé par GitHub Actions)
$ErrorActionPreference = 'Stop'
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
$bat = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
Push-Location $PSScriptRoot
cmd /c "`"$bat`" >nul && cl /nologo /O2 /W3 /MT /LD tomapscan.c /Fe:tomapscan.dll /link /DYNAMICBASE /NXCOMPAT"
if ($LASTEXITCODE -ne 0) { throw 'compilation du lecteur échouée' }
Remove-Item tomapscan.obj, tomapscan.lib, tomapscan.exp -ErrorAction SilentlyContinue
Pop-Location
