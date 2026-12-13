# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# 监控组件要加入靶场网络，才能通过服务名访问 mysql 和 redis
$network = docker network ls --filter "name=^perfpilot-target$" --format "{{.Name}}"
if (-not $network) {
    throw "未找到 perfpilot-target 网络，请先启动靶场：scripts/start-target.ps1"
}

docker compose -f docker-compose.monitoring.yml up -d
if ($LASTEXITCODE -ne 0) {
    throw "监控组件启动失败，请保留上方错误日志。"
}

docker compose -f docker-compose.monitoring.yml ps
Write-Host ""
Write-Host "Grafana:        http://localhost:3000  (admin/admin)"
Write-Host "VictoriaMetrics: http://localhost:8428/vmui"
Write-Host "Prometheus:     http://localhost:9090"
Write-Host "下一步：运行 scripts/verify-phase1.ps1 检查抓取目标与指标。"
