# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)

function Wait-HttpOk {
    param([string]$Url, [string]$Name)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -TimeoutSec 5 -UseBasicParsing
            if ($resp.StatusCode -eq 200) {
                Write-Host "$Name OK: $Url" -ForegroundColor Green
                return
            }
        } catch {
            Start-Sleep -Seconds 3
        }
    }
    throw "$Name 在 $TimeoutSeconds 秒内未就绪：$Url"
}

Wait-HttpOk -Url "http://localhost:8428/health" -Name "VictoriaMetrics"
Wait-HttpOk -Url "http://localhost:9090/-/ready" -Name "Prometheus"
Wait-HttpOk -Url "http://localhost:3000/api/health" -Name "Grafana"

Write-Host "等待抓取目标变为 UP..."
$allUp = $false
while ((Get-Date) -lt $deadline) {
    try {
        $targets = Invoke-RestMethod -Uri "http://localhost:9090/api/v1/targets" -TimeoutSec 5
        $active = $targets.data.activeTargets
        $down = $active | Where-Object { $_.health -ne "up" }
        if ($active.Count -gt 0 -and $down.Count -eq 0) {
            $allUp = $true
            break
        }
    } catch {
    }
    Start-Sleep -Seconds 5
}

if (-not $allUp) {
    $targets = Invoke-RestMethod -Uri "http://localhost:9090/api/v1/targets" -TimeoutSec 5
    $targets.data.activeTargets |
        Select-Object scrapePool, health, @{n = "target"; e = { $_.labels.instance } } |
        Format-Table | Out-String | Write-Host
    throw "存在未 UP 的抓取目标，请先处理再继续。"
}

Write-Host "所有抓取目标均为 UP" -ForegroundColor Green

$queries = @{
    "mysql_up" = "mysql_up"
    "redis_up" = "redis_up"
    "node_cpu" = "node_cpu_seconds_total"
}
foreach ($name in $queries.Keys) {
    $encoded = [uri]::EscapeDataString($queries[$name])
    $found = 0
    while ((Get-Date) -lt $deadline) {
        $result = Invoke-RestMethod -Uri "http://localhost:8428/api/v1/query?query=$encoded" -TimeoutSec 10
        $count = @($result.data.result).Count
        if ($count -gt 0) {
            $found = $count
            break
        }
        Start-Sleep -Seconds 3
    }
    if ($found -eq 0) {
        throw "VictoriaMetrics 中查不到指标：$($queries[$name])"
    }
    Write-Host "指标可用：$name（序列数 $found）" -ForegroundColor Green
}

Write-Host ""
Write-Host "阶段 1 基础设施验收通过。" -ForegroundColor Green
Write-Host "打开 Grafana 查看 PerfPilot 概览：http://localhost:3000"
