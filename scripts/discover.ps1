$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (!(Test-Path $Python)) { throw 'Create the project virtual environment first.' }
& $Python clipper.py discover
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python clipper.py rank --limit 30
exit $LASTEXITCODE
