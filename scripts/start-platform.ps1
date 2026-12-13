# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$network = docker network ls --filter "name=^perfpilot-target$" --format "{{.Name}}"
if (-not $network) {
    throw "未找到 perfpilot-target 网络，请先启动靶场：scripts/start-target.ps1"
}

docker compose -f docker-compose.platform.yml up -d --build
if ($LASTEXITCODE -ne 0) {
    throw "平台组件启动失败，请保留上方错误日志。"
}

docker compose -f docker-compose.platform.yml ps
Write-Host ""
Write-Host "PerfPilot UI:   http://localhost:8081"
Write-Host "PerfPilot API:  http://localhost:8000/api/health"
Write-Host "API 文档:       http://localhost:8000/docs"
Write-Host "PostgreSQL:     localhost:15432 (perfpilot/perfpilot, 库 perfpilot)"
Write-Host "下一步：运行 scripts/verify-phase2.ps1 检查健康状态与数据表。"
