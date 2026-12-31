# Run in a separate Windows PowerShell process. No network, database or program installation.
. "$PSScriptRoot\..\bootstrap.ps1"
function Assert-Result($value,$message) { if (!$value) { throw $message } }
function Assert-Failure([scriptblock]$action,$pattern) {
    try { & $action } catch {
        if ($_.Exception.Message -match $pattern) { return }
        throw
    }
    throw "Expected failure: $pattern"
}
$workRoot = Join-Path ([IO.Path]::GetTempPath()) ('wi-test-' + [guid]::NewGuid())
$testData = Join-Path $workRoot '한글 공백'
[void][IO.Directory]::CreateDirectory($testData)
try {
    $sample = Join-Path $workRoot 'sample'
    [void][IO.Directory]::CreateDirectory("$sample\pgsql\bin")
    [IO.File]::WriteAllText("$sample\pgsql\bin\sample.txt",'sample')
    $zip = Join-Path $workRoot 'sample.zip'
    Compress-Archive -LiteralPath "$sample\pgsql" -DestinationPath $zip
    $mock = @{name='mock';key='demo';folder='pgsql';exe='bin/sample.txt';size=(Get-Item $zip).Length;hash=(Get-FileHash $zip).Hash}
    function Receive-Package($spec,$archive) { Copy-Item -LiteralPath $zip -Destination $archive }
    Install-Portable $mock $testData
    Assert-Result (Test-Path -LiteralPath "$testData\demo\bin\sample.txt") 'ZIP layout'
    Assert-Failure { Install-Portable $mock $testData } '덮어쓰지'
    $mock.key='tamper'
    $mock.hash='wrong'
    Assert-Failure { Install-Portable $mock $testData } 'SHA-256'
    Assert-Result (!(Test-Path "$testData\tamper")) 'Hash mismatch'
    function Receive-Package { throw 'offline' }
    Assert-Failure { Install-Portable $mock $testData } 'offline'
    Assert-Result (@(Get-ChildItem $testData -Filter 'setup-*').Count -eq 0) 'Cleanup'
    $script:promptCount = 0
    function Read-Host { $script:promptCount++; return $script:answer }
    function Get-FreeBytes { return 100GB }
    $script:answer = 'N'
    Assert-Failure { Confirm-Plan $packages @() $testData $true } '동의하지'
    $script:answer='Y'
    Confirm-Plan @() @() $testData $false
    Assert-Result ($script:promptCount -eq 1) 'Cached setup should not prompt'
    function Get-FreeBytes { return 0 }
    Assert-Failure { Confirm-Plan $packages @() $testData $true } '부족'
    $script:running=$false
    $script:pulled=0
    function Get-LocalTags {
        if (!$script:running) { return $null }
        if (!$script:pulled) { return @{models=@()} }
        return @{models=@(@{name='demo';size=100;digest='mock'})}
    }
    function Start-LocalOllama { $script:running=$true }
    $item=@{port=11434;name='demo';approved=$false}
    $fakeCli={ param($verb,$model)
        Assert-Result ($verb -eq 'pull' -and $model -eq 'demo') 'Unexpected CLI arguments'
        $script:pulled++
        $global:LASTEXITCODE=0
    }
    Assert-Failure { Sync-Model $item $fakeCli } '동의'
    $item.approved=$true
    Sync-Model $item $fakeCli
    Sync-Model $item $fakeCli
    Assert-Result ($script:pulled -eq 1) 'Reused model'
    $script:pulled=0
    Assert-Failure { Sync-Model $item { $global:LASTEXITCODE=1 } } '모델 확인 실패'
    function Get-FreeBytes { return 100GB }
    function Find-Tool { param($spec,$data) if ($script:installed -contains $spec.key) { return { $global:LASTEXITCODE=0 } } }
    function Install-Portable { param($spec,$data) $script:installed += $spec.key }
    function Sync-Model { param($item,$exe) $script:synced += $item.name }
    $script:installed=@()
    $script:synced=@()
    $env:WISYNC_DATA_DIR=$testData
    $listener = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback,0)
    $listener.Start()
    $env:WISYNC_PORT=[string]$listener.LocalEndpoint.Port
    try { Assert-Failure { Invoke-TeamStart } '사용 중' } finally { $listener.Stop() }
    Invoke-TeamStart
    Assert-Result ($script:installed.Count -eq 4 -and $script:synced.Count -eq 2 -and $script:promptCount -eq 2) 'Combined consent'
    [void][IO.Directory]::CreateDirectory("$testData\venv\Scripts")
    [IO.File]::WriteAllText("$testData\.wisync-test1",'')
    [IO.File]::WriteAllText("$testData\venv\Scripts\python.exe",'mock')
    $files = @('requirements.txt','back-end/requirements.txt','ai/requirements.txt','database/requirements.txt')
    $requirements = $files | ForEach-Object { [IO.File]::ReadAllText("$PSScriptRoot\..\$_") }
    [IO.File]::WriteAllText("$testData\venv\installed.txt",($requirements -join [Environment]::NewLine))
    function Get-LocalTags {
        return @{models=@(@{name='qwen3.5:9b';size=100;digest='mock'},@{name='qwen3-embedding:0.6b';size=50;digest='mock'})}
    }
    Invoke-TeamStart
    Assert-Result ($script:installed.Count -eq 4 -and $script:promptCount -eq 2) 'Cached rerun'
    Write-Host 'Mock bootstrap tests passed'
} finally {
    if ((Split-Path -Leaf $workRoot) -match '^wi-test-[a-f0-9-]{36}$' -and
        (Split-Path -Parent $workRoot) -eq ([IO.Path]::GetTempPath()).TrimEnd('\')) {
        Remove-Item -LiteralPath $workRoot -Force -Recurse
    }
}
