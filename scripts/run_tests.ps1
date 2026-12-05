# Bot Chat 服务端：一键「重启服务 + 重跑测试」
#
# 用法:
#   pwsh -File scripts/run_tests.ps1              # 冷库启动（默认，测试可重复）
#   pwsh -File scripts/run_tests.ps1 -KeepDb      # 保留现有数据库
#   pwsh -File scripts/run_tests.ps1 -Port 8766   # 换端口
#
# 退出码: 0 全通过 / 1 有失败 / 2 启动失败
param(
    [int]$Port = 8765,
    [switch]$KeepDb,
    [string]$Python = "C:\Users\ThinkPad\AppData\Local\Programs\Python\Python313\python.exe"
)

$ErrorActionPreference = 'Stop'
$root   = Split-Path -Parent $PSScriptRoot          # bot-chat/
$server = Join-Path $root 'server'
$db     = Join-Path $server 'botchat.db'
$logDir = Join-Path $root '.logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

Write-Host "== 1. 停止占用端口 $Port 的进程 ==" -ForegroundColor Cyan
$conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($conns) {
    foreach ($c in $conns) {
        try { Stop-Process -Id $c.OwningProcess -Force; Write-Host "  已停止 PID $($c.OwningProcess)" }
        catch { Write-Host "  停止 PID $($c.OwningProcess) 失败: $_" }
    }
    Start-Sleep -Seconds 2
} else {
    Write-Host "  端口空闲"
}

Write-Host "== 2. 处理数据库 ==" -ForegroundColor Cyan
if (-not $KeepDb -and (Test-Path $db)) {
    $bak = "$db.bak-" + (Get-Date -Format 'yyyyMMdd-HHmmss')
    Move-Item $db $bak
    Write-Host "  已备份 -> $bak（测试需要冷库，否则「首个用户=owner」必然假失败）"
} elseif (Test-Path $db) {
    Write-Host "  保留现有数据库（-KeepDb）"
} else {
    Write-Host "  无数据库，将自动创建"
}

Write-Host "== 3. 启动服务 ==" -ForegroundColor Cyan
$out = Join-Path $logDir "server-$Port.out.log"
$err = Join-Path $logDir "server-$Port.err.log"
$proc = Start-Process -FilePath $Python `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port", '--log-level', 'info' `
    -WorkingDirectory $server -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput $out -RedirectStandardError $err
Write-Host "  PID $($proc.Id)  日志: $err"

$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
        if ($r.status -eq 'ok') { $ok = $true; break }
    } catch { }
}
if (-not $ok) {
    Write-Host "  启动失败，错误日志尾部:" -ForegroundColor Red
    if (Test-Path $err) { Get-Content $err -Tail 30 }
    exit 2
}
Write-Host "  健康检查通过"

Write-Host "== 4. 跑测试 ==" -ForegroundColor Cyan
$testPy = Join-Path $root 'scripts\test_server.py'
& $Python -X utf8 $testPy --base "http://127.0.0.1:$Port"
$code = $LASTEXITCODE

Write-Host "== 5. 服务保持运行: http://127.0.0.1:$Port/docs ==" -ForegroundColor Cyan
exit $code
