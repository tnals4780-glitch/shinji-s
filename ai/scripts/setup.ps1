[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

function Install-WISyncPackage([string]$Id) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "WinGet missing. Install $Id manually and rerun. See README.md."
    }
    & winget.exe install --id $Id --exact --source winget
    if ($LASTEXITCODE -ne 0) { throw "Cannot install $Id. See README.md." }
}

function Find-WISyncPython {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        'py.exe', 'python.exe'
    )
    foreach ($candidate in $candidates) {
        $cmd = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        if ($cmd.Source -like '*\WindowsApps\python.exe') { continue }
        $options = @()
        if ($candidate -eq 'py.exe') { $options = @('-3') }
        try {
            $exe = & $cmd.Source @options -c 'import sys; print(sys.executable) if (3,11) <= sys.version_info[:2] <= (3,14) else sys.exit(1)'
        } catch { continue }
        if ($LASTEXITCODE -eq 0 -and $exe) { return $exe }
    }
}

Write-Host '[1/4] Python environment'
if (-not (Test-Path -LiteralPath $python)) {
    if (Test-Path -LiteralPath (Join-Path $root '.venv')) { throw 'Incomplete .venv. Check README.md.' }
    $base = Find-WISyncPython
    if (-not $base) {
        Install-WISyncPackage 'Python.Python.3.12'
        $base = Find-WISyncPython
    }
    if (-not $base) { throw 'Restart PowerShell and run setup again.' }
    & $base -m venv (Join-Path $root '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create .venv' }
}
& $python -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,14) else 1)'
if ($LASTEXITCODE -ne 0) { throw 'Expected Python 3.11-3.14 in .venv' }

Write-Host '[2/4] Python packages'
& $python -m pip --disable-pip-version-check install --quiet -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency conflict in .venv' }

Write-Host '[3/4] Ollama'
if (-not (Get-Command ollama.exe -ErrorAction SilentlyContinue) -and
    -not (Test-Path -LiteralPath "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe")) {
    Install-WISyncPackage 'Ollama.Ollama'
}

Write-Host '[4/4] Local model and inference'
& $python (Join-Path $PSScriptRoot 'local_ai.py') setup
if ($LASTEXITCODE -ne 0) { throw 'AI setup failed. See README.md.' }
Write-Host 'Setup OK. Run .\scripts\start.ps1 to serve the model.'
