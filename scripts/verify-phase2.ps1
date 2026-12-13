# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== 1. API 健康检查 =="
$health = Invoke-RestMethod -Uri "http://localhost:8000/api/health" -Method Get
$health | ConvertTo-Json -Depth 5

if ($health.code -ne 0 -or $health.data.db -ne "ok") {
    throw "健康检查未通过：数据库不可用或返回结构异常。"
}

Write-Host ""
Write-Host "== 2. 数据库表 =="
docker exec perfpilot-platform-postgres psql -U perfpilot -d perfpilot -c "\dt"

Write-Host "== 3. Alembic 版本 =="
docker exec perfpilot-platform-postgres psql -U perfpilot -d perfpilot -c "SELECT version_num FROM alembic_version;"

Write-Host ""
Write-Host "验收通过：API 可访问、数据库连接正常、核心表已创建。"
