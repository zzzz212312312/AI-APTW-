# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [int]$Port = 8080
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

docker compose --env-file .env -f docker-compose.target.yml ps

$healthUrl = "http://localhost:$Port/actuator/health"
Write-Host "检查应用健康接口：$healthUrl"

try {
    $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 10
} catch {
    throw "应用尚未就绪或健康检查失败：$($_.Exception.Message)"
}

if ($health.status -ne "UP") {
    throw "应用健康状态不是 UP，实际返回：$($health | ConvertTo-Json -Compress)"
}

Write-Host "应用健康状态：UP" -ForegroundColor Green
Write-Host "接口文档：http://localhost:$Port/swagger-ui/index.html"
Write-Host "下一步：用 JMeter 打开 jmeter/target-login-smoke.jmx，亲手完成登录冒烟验证。"
