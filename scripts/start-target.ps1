# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "已从 .env.example 创建 .env，请按本机端口情况检查配置。"
}

& (Join-Path $PSScriptRoot "prepare-target.ps1")

docker compose --env-file .env -f docker-compose.target.yml up -d --build
if ($LASTEXITCODE -ne 0) {
    throw "靶场启动失败，请保留上方错误日志。"
}

docker compose --env-file .env -f docker-compose.target.yml ps
Write-Host ""
Write-Host "启动命令已执行。请运行 scripts/verify-phase0.ps1 验证应用健康状态。"
