$ErrorActionPreference = 'Stop'
$python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts\setup.ps1 first.' }
& $python (Join-Path $PSScriptRoot 'local_ai.py') start
if ($LASTEXITCODE -ne 0) { throw 'Local AI server stopped with an error.' }
