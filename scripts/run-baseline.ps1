# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [int]$Threads = 10,
    [int]$Duration = 60,
    [int]$Ramp = 5,
    [string]$RunId = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not $RunId) {
    $RunId = "run-" + (Get-Date -Format "yyyyMMddHHmmss")
}

$jar = Join-Path $root "listener\target\perfpilot-jmeter-listener.jar"
if (-not (Test-Path $jar)) {
    powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build-listener.ps1")
}

docker compose -f docker-compose.jmeter.yml build
if ($LASTEXITCODE -ne 0) {
    throw "JMeter Runner 镜像构建失败。"
}

Write-Host "开始压测：run_id=$RunId, threads=$Threads, duration=${Duration}s"
$jmeterArgs = @(
    "-Jtarget_host=mall-tiny",
    "-Jtarget_port=8080",
    "-Jvm_url=http://victoriametrics:8428",
    "-Jthreads=$Threads",
    "-Jramp=$Ramp",
    "-Jduration=$Duration",
    "-Jrun_id=$RunId"
)
# 用 docker run 直接传参，避免 compose run 对 $ 变量做插值
docker run --rm --network perfpilot-target perfpilot/jmeter:5.6.3 @jmeterArgs
if ($LASTEXITCODE -ne 0) {
    throw "压测执行失败。"
}

Write-Host ""
Write-Host "压测完成。查看实时看板：http://localhost:3000/d/perfpilot-overview"
Write-Host "在 Grafana 时间范围选择最近 5 分钟，并确认 run_id=$RunId。"
