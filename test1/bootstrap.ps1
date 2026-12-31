# Windows PowerShell 5.1
$ErrorActionPreference = 'Stop'
$packages = Get-Content -LiteralPath "$PSScriptRoot\tools.json" -Raw | ConvertFrom-Json

function Test-Archive($file,$spec) {
    return ((Get-Item -LiteralPath $file).Length -eq $spec.size -and
            (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -eq $spec.hash)
}

function Receive-Package($spec,$archive) {
    & "$env:SystemRoot\System32\curl.exe" --fail --location --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 30 --progress-bar --output $archive $spec.url
    if ($LASTEXITCODE -ne 0) { throw '다운로드 실패. 인터넷 연결과 디스크 여유를 확인하세요.' }
}

function Install-Portable($spec,$data) {
    $dest = Join-Path $data $spec.key
    if (Test-Path -LiteralPath $dest) { throw "기존 폴더를 덮어쓰지 않습니다. $dest" }
    $work = Join-Path $data ('setup-' + [guid]::NewGuid())
    $archive = Join-Path $work 'package'
    $stage = Join-Path $work 'unpack'
    [void][IO.Directory]::CreateDirectory($stage)
    try {
        Write-Host "받는 중 $($spec.name)"
        Receive-Package $spec $archive
        if (!(Test-Archive $archive $spec)) { throw '크기 또는 SHA-256 불일치. 설치를 중단했습니다. 최신 공개본을 확인하세요.' }
        & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $stage
        if ($LASTEXITCODE -ne 0) { throw '압축 해제 실패. 경로 길이와 여유 공간을 확인하세요.' }
        $source = [IO.Path]::GetFullPath((Join-Path $stage $spec.folder))
        if (!(Test-Path -LiteralPath (Join-Path $source $spec.exe) -PathType Leaf)) { throw "배포본 구조 오류 $($spec.name)" }
        [IO.Directory]::Move($source,$dest)
    } finally {
        if ((Split-Path -Parent $work) -eq $data -and (Split-Path -Leaf $work) -match '^setup-[a-f0-9-]{36}$') {
            Remove-Item -LiteralPath $work -Force -Recurse -ErrorAction SilentlyContinue
        }
    }
}

function Get-Setting($name,$fallback) {
    $v = [Environment]::GetEnvironmentVariable($name)
    if ($v) { return $v }
    if ($settings[$name]) { return $settings[$name] }
    return $fallback
}

function Get-LocalTags([int]$port) {
    $req = [Net.WebRequest]::Create("http://127.0.0.1:$port/api/tags")
    $req.Proxy = $null
    $req.AllowAutoRedirect = $false
    $req.Timeout = 3000
    $req.ReadWriteTimeout = 3000
    try { $resp = $req.GetResponse() }
    catch [Net.WebException] {
        if ($_.Exception.Status -eq [Net.WebExceptionStatus]::ConnectFailure) { return $null }
        throw "로컬 Ollama $port 응답 오류. 포트와 서버 상태를 확인하세요."
    }
    try {
        $reader = New-Object IO.StreamReader($resp.GetResponseStream())
        $reply = $reader.ReadToEnd() | ConvertFrom-Json
        if ($resp.StatusCode -ne 200 -or $null -eq $reply.models) { throw "포트 $port 응답이 Ollama 형식과 다릅니다." }
        return $reply
    } finally { $resp.Dispose() }
}

function Test-Model($tags,$name) {
    return ($null -ne $tags -and @($tags.models | Where-Object { $_.name -eq $name -and $_.size -gt 0 -and $_.digest }).Count -gt 0)
}

function Start-LocalOllama($exe,$port) {
    $env:OLLAMA_HOST = "127.0.0.1:$port"
    $env:OLLAMA_NO_CLOUD = '1'
    $proc = Start-Process -FilePath $exe -ArgumentList 'serve' -WindowStyle Hidden -PassThru
    for ($n=0; $n -lt 40; $n++) {
        if ($proc.HasExited) { break }
        Start-Sleep -Milliseconds 500
        if ($null -ne (Get-LocalTags $port)) { return }
    }
    throw "Ollama 시작 실패. 로컬 포트 $port 및 실행 파일을 확인하세요."
}

function Sync-Model($item,$exe) {
    $port = $item.port
    $tags = Get-LocalTags $port
    if ($null -eq $tags) {
        Start-LocalOllama $exe $port
        $tags = Get-LocalTags $port
    }
    if (Test-Model $tags $item.name) { return }
    if (!$item.approved) { throw '모델 상태가 달라졌습니다. 다시 실행해 다운로드에 동의하세요.' }
    $env:OLLAMA_HOST = "127.0.0.1:$port"
    & $exe pull $item.name | Out-Host
    if ($LASTEXITCODE -ne 0 -or !(Test-Model (Get-LocalTags $port) $item.name)) {
        throw "모델 확인 실패 $($item.name). 연결과 디스크 공간을 확인하고 다시 실행하세요."
    }
}

function Find-Tool($spec,$data) {
    # Windows PowerShell 5.1 maps native stderr to ErrorRecord even for successful version probes.
    $ErrorActionPreference = 'Continue'
    $private = Join-Path (Join-Path $data $spec.key) $spec.exe
    $candidates = @($private)
    $fixed = ''
    if ($spec.key -eq 'python') {
        $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch '\\WindowsApps\\' } | Select-Object -First 1
        if ($launcher -and $launcher.Source -notmatch '\\WindowsApps\\') {
            $found = & $launcher.Source -3 -I -c 'import sys;print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0) { $candidates += $found }
        }
    }
    if ($spec.key -eq 'ffmpeg') {
        $fixed = Get-Setting WISYNC_FFMPEG ''
        if ($fixed) { $candidates = @($fixed) }
    }
    if ($spec.key -eq 'ollama') { $candidates += "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
    if ($spec.key -ne 'postgres' -and !$fixed) {
        $candidates += @(Get-Command (Split-Path -Leaf $spec.exe) -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    }
    foreach ($exe in $candidates) {
        if (!$exe -or $exe -match '\\WindowsApps\\' -or !(Test-Path -LiteralPath $exe -PathType Leaf)) { continue }
        switch ($spec.key) {
            'python' {
                & $exe -I -c 'import sys,venv,ensurepip;sys.exit(not ((3,10)<=sys.version_info[:2]<=(3,14) and sys.maxsize>2**32))' 2>$null
                if ($LASTEXITCODE -eq 0) { return $exe }
            }
            'postgres' {
                $bin = Split-Path -Parent $exe
                foreach ($tool in 'pg_ctl.exe','initdb.exe') {
                    if (!(Test-Path -LiteralPath (Join-Path $bin $tool) -PathType Leaf)) {
                        throw "PostgreSQL 필수 파일 누락 $tool"
                    }
                }
                $v = & $exe --version
                if ($LASTEXITCODE -eq 0 -and $v -match 'PostgreSQL\) (\d+)' -and [int]$Matches[1] -ge 16) { return $exe }
            }
            'ffmpeg' {
                $info = (& $exe -hide_banner -encoders 2>$null) -join ' '
                if ($LASTEXITCODE -eq 0 -and $info -match ' libx264 ' -and $info -match ' aac ') { return $exe }
            }
            'ollama' {
                $env:OLLAMA_HOST = "127.0.0.1:$mainPort"
                $v = (& $exe --version 2>&1 | Out-String)
                if ($v -match '(\d+\.\d+\.\d+)' -and [version]$Matches[1] -ge [version]'0.17.0') { return $exe }
            }
        }
    }
    if ($fixed) { throw 'WISYNC_FFMPEG 경로 및 libx264, AAC를 확인하세요.' }
    if (Test-Path -LiteralPath (Join-Path $data $spec.key)) { throw "기존 $($spec.key) 폴더가 호환되지 않습니다. 보존하고 중단합니다." }
}

function Get-FreeBytes($drive) {
    $disk = New-Object IO.DriveInfo($drive)
    return $disk.AvailableFreeSpace
}

function Confirm-Plan($missing,$models,$data,$pip) {
    [long]$total = 0
    Write-Host "전용 시험 자료 및 프로그램 위치: $data"
    foreach ($spec in $missing) {
        Write-Host ('{0}  {1:N1} MB  -> {2}' -f $spec.name,($spec.size/1e6),(Join-Path $data $spec.key))
        $total += $spec.size
    }
    $cache = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $HOME '.ollama\models' }
    Write-Host "모델 저장소 기본 위치: $cache (이미 실행 중이면 해당 Ollama 설정 우선)"
    foreach ($item in $models) {
        if ($item.approved) {
            Write-Host "$($item.name)  $($item.label)  (서버 시작 후 다시 확인, 없는 경우만 다운로드)"
            $total += $item.size
        } else { Write-Host "$($item.name) 재사용" }
    }
    if (!$total -and !$pip) { return }
    if ($pip) { Write-Host "Python 패키지 설치/갱신 -> $data\venv (pip 의존성 용량 별도)" }
    Write-Host ('예상 다운로드 약 {0:N2} GB + 필요한 pip 패키지. 최초 전체 설치 여유 공간 20 GB 이상 권장.' -f ($total/1e9))
    Write-Host '모델 형식과 태그에 따라 크기가 달라집니다. 도구 및 모델 이용 조건은 README 참고.'
    $need = @{}
    $toolBytes = 0L
    foreach ($spec in $missing) { $toolBytes += 4L * $spec.size }
    if ($pip) { $toolBytes += 1GB }
    $need[[IO.Path]::GetPathRoot($data)] = $toolBytes
    $cacheDrive = [IO.Path]::GetPathRoot($cache)
    if (!$cacheDrive) { throw '모델 위치는 절대 경로로 지정하세요.' }
    foreach ($item in $models) {
        if ($item.approved) { $need[$cacheDrive] += $item.size + 512MB }
    }
    foreach ($drive in $need.Keys) {
        if ((Get-FreeBytes $drive) -lt $need[$drive]) { throw "$drive 여유 공간이 부족합니다. 공간을 확보하거나 자료 위치를 변경하세요." }
    }
    if ((Read-Host '위 프로그램과 모델 및 필요한 패키지를 설치할까요? 동의하면 Y 입력') -ne 'Y') {
        throw '동의하지 않아 설치하지 않았습니다.'
    }
}

function Invoke-TeamStart {
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Windows x64가 필요합니다.' }
    $data = $env:WISYNC_DATA_DIR
    if (!$data) { $data = Join-Path $HOME 'WI-Sync-test1' }
    if ($data -notmatch '^[a-zA-Z]:[\\/]') { throw '로컬 드라이브의 절대 경로를 지정하세요.' }
    $data = [IO.Path]::GetFullPath($data).TrimEnd('\')
    if ($data.Length -le 3) { throw '드라이브 루트 대신 새 하위 폴더를 지정하세요.' }
    $root = $PSScriptRoot
    if (Test-Path -LiteralPath "$root\..\.git") { $root = Split-Path -Parent $root }
    if (($data+'\').StartsWith(($root+'\'),[StringComparison]::OrdinalIgnoreCase) -or (Test-Path -LiteralPath "$data\.git")) {
        throw '저장소 밖에 시험 자료 폴더를 지정하세요.'
    }
    if (!(Test-Path -LiteralPath "$data\.wisync-test1")) {
        foreach ($child in 'venv','postgres-data','postgres-making','postgres-password.txt','files','backups') {
            if (Test-Path -LiteralPath "$data\$child") { throw '기존 자료 보호를 위해 새 시험 폴더를 지정하세요.' }
        }
    }
    $settings = @{}
    if (Test-Path -LiteralPath "$data\.env") {
        foreach ($line in Get-Content -LiteralPath "$data\.env" -Encoding UTF8) {
            if ($line -match '^\s*(\w+)\s*=\s*(.+)$' -and !$settings.ContainsKey($Matches[1])) {
                $settings[$Matches[1]] = $Matches[2].Trim()
            }
        }
    }
    foreach ($key in 'DATABASE_URL','WISYNC_MIGRATION_DATABASE_URL','WISYNC_CONTENT_DIR','WISYNC_BACKUP_DIR','WISYNC_BASE_URL') {
        if (Get-Setting $key '') { throw '외부 DB나 자료 경로가 있습니다. 새 시험 환경을 사용하세요.' }
    }
    if ((Get-Setting WISYNC_HOST '127.0.0.1') -ne '127.0.0.1') { throw '로컬 시험 전용입니다.' }
    $port = [int](Get-Setting WISYNC_PORT 8000)
    $fallback = if (Test-Path -LiteralPath "$data\.env") { 11435 } else { 11434 }
    $mainPort = [int](Get-Setting WISYNC_OLLAMA_PORT $fallback)
    $embedPort = [int](Get-Setting WISYNC_EMBED_PORT 11434)
    foreach ($p in $port,$mainPort,$embedPort) {
        if ($p -lt 1 -or $p -gt 65535) { throw '포트 범위는 1~65535입니다.' }
    }
    if ($port -in @($mainPort,$embedPort)) { throw '앱과 모델 포트를 다르게 지정하세요.' }
    $probe = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback,$port)
    try { $probe.Start() } catch { throw "서버 포트 $port 사용 중. WISYNC_PORT를 빈 포트로 지정하세요." } finally { $probe.Stop() }
    if (Test-Path -LiteralPath "$data\postgres-data\postmaster.pid") { throw '기존 DB 상태를 확인하세요. 잠금 파일을 삭제하지 마세요.' }
    if ((Test-Path -LiteralPath "$data\postgres-making") -or
        ((Test-Path -LiteralPath "$data\postgres-data") -xor (Test-Path -LiteralPath "$data\postgres-password.txt"))) {
        throw '시험 DB 초기화 상태를 확인하세요. 기존 자료를 보존하고 새 폴더를 사용하세요.'
    }
    if ((Test-Path -LiteralPath "$data\postgres-data") -and !(Test-Path -LiteralPath "$data\postgres\bin\postgres.exe")) { throw '기존 DB에 맞는 원래 PostgreSQL을 복구하거나 새 시험 폴더를 사용하세요.' }
    $tools = @{}
    $missing = @()
    foreach ($spec in $packages) {
        $tools[$spec.key] = Find-Tool $spec $data
        if (!$tools[$spec.key]) { $missing += $spec }
        else { Write-Host "재사용 $($spec.key) $($tools[$spec.key])" }
    }
    $models = @(
        @{name='qwen3.5:9b';port=$mainPort;size=6550825550;label='Windows GGUF 약 6.55 GB (별도 MLX 형식 7.6 GB 제외)'}
        @{name='qwen3-embedding:0.6b';port=$embedPort;size=639150858;label='약 639 MB'}
    )
    foreach ($item in $models) {
        $tags = Get-LocalTags $item.port
        $item.approved = !(Test-Model $tags $item.name)
    }
    $wanted = @('requirements.txt','back-end/requirements.txt','ai/requirements.txt','database/requirements.txt') | ForEach-Object {
        [IO.File]::ReadAllText((Join-Path $PSScriptRoot $_)).Replace([Environment]::NewLine,[string][char]10)
    }
    $done = "$data\venv\installed.txt"
    $pip = !(Test-Path -LiteralPath "$data\venv\Scripts\python.exe") -or !(Test-Path -LiteralPath $done) -or
        ([IO.File]::ReadAllText($done).Replace([Environment]::NewLine,[string][char]10) -cne ($wanted -join [char]10))
    if ($missing.Count) {
        foreach ($file in 'tar.exe','curl.exe') {
            if (!(Test-Path -LiteralPath "$env:SystemRoot\System32\$file")) { throw "Windows 기본 도구가 필요합니다. $file" }
        }
    }
    Confirm-Plan $missing $models $data $pip
    foreach ($spec in $missing) {
        Install-Portable $spec $data
        $tools[$spec.key] = Find-Tool $spec $data
        if (!$tools[$spec.key]) { throw "실행 확인 실패 $($spec.name)" }
    }
    foreach ($item in $models) { Sync-Model $item $tools.ollama }
    $env:WISYNC_DATA_DIR = $data
    $env:WISYNC_FFMPEG = $tools.ffmpeg
    $env:WISYNC_OLLAMA_PORT = [string]$mainPort
    $env:WISYNC_EMBED_PORT = [string]$embedPort
    & $tools.python "$PSScriptRoot\back-end\start.py" --desktop
    if ($LASTEXITCODE -ne 0) { throw '실행 오류. 위 메시지와 README의 해결표를 확인하세요.' }
}

if ($MyInvocation.InvocationName -ne '.') {
    try { Invoke-TeamStart } catch { Write-Host $_.Exception.Message -ForegroundColor Red; exit 1 }
}
