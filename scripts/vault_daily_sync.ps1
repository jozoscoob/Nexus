# 매일 07:00 KST 작업 스케줄러 진입점 — ① 상시 서버에 볼트 내보내기 요청 ② 결과를 내려받아 ③ Drive 볼트로 복사
# 2026-11-24: 실행 주체가 상시 서버로 이동(노트북 runner 정지). 서버 접속은 ~/.ssh/config 별칭 nexus-oracle(주소·키는 저장소에 없음).
# 서버 runner가 다른 작업 중(409)이면 1분 간격으로 최대 45분 기다린다(06:00 통합 실행과 겹칠 수 있음).
param([string]$VaultDir = $env:OBSIDIAN_VAULT_DIR, [string]$ServerAlias = "nexus-oracle")
$ErrorActionPreference = "Stop"
$repo = Resolve-Path (Join-Path $PSScriptRoot "..")
$log = Join-Path $repo "docker\logs\vault_daily_sync.log"
function Write-Log($m) { $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m"; Add-Content -Path $log -Value $line -Encoding utf8; Write-Output $line }
# 2026-12-12: 12-11 실행이 로그 한 줄 없이 종료 코드 1로 끝남 — Windows PowerShell 5.1에서 $ErrorActionPreference=Stop이면
#   ssh가 stderr에 한 줄만 써도(접속 지연·서버 runner 재시작 중 오류) 2>&1 리다이렉트가 종료 오류로 바뀌어 기록 전에 중단된다.
#   ① 예기치 않은 중단도 원인을 로그에 남기고 ② 원격 호출은 stderr를 일반 출력으로 받아 상태로 판정한다.
trap { Write-Log "[오류] 예기치 않은 중단: $($_.Exception.Message)"; exit 1 }
function Invoke-Remote([string[]]$SshArgs) {
    $ErrorActionPreference = "Continue"
    $out = @(& ssh @SshArgs 2>&1 | ForEach-Object { "$_" })
    return @{ Code = $LASTEXITCODE; Lines = $out }
}
# 동시 실행 방지 — 세션을 가리지 않는 이름(Global\)이라 예약 작업과 대화형 실행도 서로 막는다. 잠금은 프로세스가
#   끝나면(정상·exit·중단 모두) 운영체제가 풀며, 비정상 종료로 버려진 잠금은 다음 실행이 넘겨받는다.
$got = $false
try {
    $lock = New-Object System.Threading.Mutex($false, "Global\NexusVaultDailySync")
    try { $got = $lock.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $got = $true }
} catch [System.UnauthorizedAccessException] { $got = $false }   # 다른 계정의 실행이 잡고 있음
if (-not $got) { Write-Log "[정보] 다른 볼트 동기화가 실행 중 — 이번 실행 건너뜀"; exit 0 }
# 잠금을 잡은 뒤의 모든 경로(정상·exit·오류)에서 잠금을 풀고 핸들을 닫는다 — 대화형 실행 뒤에도 잠금이 남지 않게.
try {
# 이전 실행이 교체 도중 끊겨 보기가 비어 있으면 잠금 안에서 먼저 되돌린다(백업 중 가장 최근 것).
$view = Join-Path $repo "data\vault_view"
if (Test-Path $view) {
    $prev = @(Get-ChildItem -Directory $view -Filter ".previous_*" | Sort-Object LastWriteTime -Descending)
    if (-not (Test-Path (Join-Path $view "Nexus")) -and $prev.Count -gt 0) {
        Move-Item $prev[0].FullName (Join-Path $view "Nexus"); $prev = @($prev | Select-Object -Skip 1)
        Write-Log "[경고] 지난 실행이 교체 중 끊겨 비어 있던 보기를 백업에서 되돌림"
    }
    $prev | ForEach-Object { Remove-Item -Recurse -Force $_.FullName }
    Get-ChildItem -Directory $view -Filter ".staging_*" | ForEach-Object { Remove-Item -Recurse -Force $_.FullName }
}
function Format-Detail($lines) { ((@($lines) | Select-Object -Last 1) -join "") -replace '\d{1,3}(\.\d{1,3}){3}', '<서버>' }
# 실행마다 다른 이름. 서버 쪽 파일은 mktemp -d로 만든 본인 전용 폴더(권한 700)에 두고 끝나면 폴더째 지운다
#   — 공용 /tmp의 예측 가능한 경로를 다른 계정이 건드릴 수 없게(Codex 12-12 검토).
$stamp = "$(Get-Date -Format 'yyyyMMddHHmmss')_$PID"
$cpy = "/tmp/vx_$stamp.py"   # 컨테이너 안 경로(컨테이너 /tmp는 서버의 다른 계정과 공유되지 않음)

$py = "import urllib.request,urllib.error,json,os`ntry:`n r=urllib.request.urlopen(urllib.request.Request('http://localhost:8000/run/vault_export',method='POST',headers={'X-Runner-Token':os.environ.get('RUNNER_TOKEN','')}),timeout=1800)`n d=json.loads(r.read()); print('FAILED' if d.get('failed') else 'OK')`nexcept urllib.error.HTTPError as e:`n print('BUSY' if e.code==409 else f'HTTP{e.code}')`nexcept (urllib.error.URLError, OSError) as e:`n print('RETRY')"
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($py))
$state = "BUSY"; $detail = ""
# BUSY(다른 작업 중)·RETRY(runner 재시작 중)·CONN(접속·원격 명령 실패)은 1분 간격으로 다시 시도(최대 45회).
# 상태는 출력 중 '상태 줄'(OK·FAILED·BUSY·RETRY·HTTPnnn)만 인정하고, 종료 코드가 0이 아니면 접속 실패로 본다.
for ($i = 0; $i -lt 45 -and $state -ne "OK" -and $state -ne "FAILED" -and $state -notlike "HTTP*"; $i++) {
    $r = Invoke-Remote @("-o", "ConnectTimeout=20", $ServerAlias, "d=`$(mktemp -d /tmp/nexusvault.XXXXXXXX) || exit 97; echo $b64 | base64 -d > `$d/vx.py && docker cp `$d/vx.py docker-runner-1:$cpy && docker exec docker-runner-1 python $cpy; rc=`$?; rm -rf `$d 2>/dev/null || echo CLEANUP_HOST_FAIL; docker exec docker-runner-1 rm -f $cpy >/dev/null 2>&1 || echo CLEANUP_CTR_FAIL; exit `$rc")
    $cleanFail = @($r.Lines | Where-Object { $_ -match '^CLEANUP_(HOST|CTR)_FAIL$' })
    if ($cleanFail) { Write-Log "[경고] 서버 임시 파일 정리 실패($($cleanFail -join ', ')) — 내보내기 결과와 별개로 확인 필요" }
    $status = @($r.Lines | Where-Object { $_ -match '^(OK|FAILED|BUSY|RETRY|HTTP\d{3})$' }) | Select-Object -Last 1
    if ($r.Code -eq 0 -and $status) { $state = "$status" }
    else { $state = "CONN"; $detail = "종료 코드 $($r.Code): $(Format-Detail $r.Lines)" }
    if ($state -in @("BUSY", "RETRY", "CONN")) { Start-Sleep -Seconds 60 }
}
if ($state -ne "OK") { Write-Log "[오류] 서버 볼트 내보내기 실패($state$(if ($detail) { ': ' + $detail })) — 이전 보기를 유지하고 복사하지 않음"; exit 1 }

# 서버 → 노트북: 압축 파일로 받아 풂(PowerShell 파이프는 바이너리를 깨므로 파일 경유).
# 각 단계의 종료 코드를 확인하고, 임시 폴더에 푼 뒤 확인되면 기존 보기와 교체한다(중간 실패 시 이전 보기 유지).
$tmp = Join-Path $env:TEMP "nexus_vault_view_$stamp.tgz"
$r = Invoke-Remote @($ServerAlias, "d=`$(mktemp -d /tmp/nexusvault.XXXXXXXX) || exit 97; tar czf `$d/view.tgz -C /opt/nexus/data/vault_view Nexus || { rc=`$?; rm -rf `$d 2>/dev/null || echo CLEANUP_HOST_FAIL; exit `$rc; }; echo `"RDIR=`$d`"")
$rdir = (@($r.Lines | Where-Object { $_ -match '^RDIR=/tmp/[A-Za-z0-9._]+$' }) | Select-Object -Last 1) -replace '^RDIR=', ''
if ($r.Code -ne 0 -or -not $rdir) {
    Write-Log "[오류] 서버 볼트 보기 압축 실패(종료 코드 $($r.Code): $(Format-Detail $r.Lines)) — 이전 보기 유지"; exit 1
}
$scpCode = & { $ErrorActionPreference = "Continue"; & scp -q "${ServerAlias}:$rdir/view.tgz" $tmp 2>&1 | Out-Null; $LASTEXITCODE }
$rm = Invoke-Remote @($ServerAlias, "rm -rf '$rdir'")
if ($rm.Code -ne 0) { Write-Log "[경고] 서버 임시 압축 폴더 삭제 실패(종료 코드 $($rm.Code)) — 서버에 남은 임시 파일 확인 필요" }
if ($scpCode -ne 0 -or -not (Test-Path $tmp)) {
    if (Test-Path $tmp) { Remove-Item -Force $tmp }
    Write-Log "[오류] 볼트 보기 내려받기 실패(종료 코드 $scpCode) — 이전 보기 유지"; exit 1
}
$stage = Join-Path $view ".staging_$stamp"
New-Item -ItemType Directory -Force $stage | Out-Null
$tarCode = & { $ErrorActionPreference = "Continue"; & tar -xzf $tmp -C $stage 2>&1 | Out-Null; $LASTEXITCODE }
Remove-Item -Force $tmp
if ($tarCode -ne 0 -or -not (Test-Path -PathType Container (Join-Path $stage "Nexus"))) {
    Remove-Item -Recurse -Force $stage
    Write-Log "[오류] 볼트 보기 압축 해제 실패(종료 코드 $tarCode) — 이전 보기 유지"; exit 1
}
# 교체: 기존 보기를 백업 이름으로 옮긴 뒤 새 보기를 넣고, 실패하면 백업을 되돌린다(보기가 비는 순간 없음).
$cur = Join-Path $view "Nexus"; $bak = Join-Path $view ".previous_$stamp"
try {
    if (Test-Path $cur) { Move-Item $cur $bak }
    Move-Item (Join-Path $stage "Nexus") $cur
} catch {
    if ((Test-Path $bak) -and -not (Test-Path $cur)) { Move-Item $bak $cur }
    Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue
    Write-Log "[오류] 볼트 보기 교체 실패: $($_.Exception.Message) — 이전 보기 복원"; exit 1
}
if (Test-Path $bak) { Remove-Item -Recurse -Force $bak }
Remove-Item -Recurse -Force $stage
Write-Log "[정보] 서버 볼트 보기 수신"

$syncArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $PSScriptRoot "sync_obsidian_vault.ps1"))
if ($VaultDir) { $syncArgs += @("-VaultDir", $VaultDir) }
$out = & { $ErrorActionPreference = "Continue"; & powershell @syncArgs 2>&1 | ForEach-Object { "$_" } }
$syncCode = $LASTEXITCODE
Write-Log ($out | Out-String).Trim()
if ($syncCode -ne 0) { Write-Log "[오류] Drive 볼트 복사 실패(종료 코드 $syncCode)"; exit 1 }
} finally {
    if ($got) { try { $lock.ReleaseMutex() } catch {} }
    if ($lock) { $lock.Dispose() }
}
