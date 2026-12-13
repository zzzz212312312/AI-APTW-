# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [Parameter(Mandatory = $true)][string]$RunId,
    [int]$WindowMinutes = 10
)

$ErrorActionPreference = "Stop"
$window = "${WindowMinutes}m"

$items = @(
    @{ name = "原始样本数"; q = "sum(count_over_time(jmeter_sample_duration_ms{run_id=`"$RunId`"}[$window]))" },
    @{ name = "P95(ms)"; q = "quantile_over_time(0.95, jmeter_sample_duration_ms{run_id=`"$RunId`"}[$window])" },
    @{ name = "最近一秒TPS"; q = "sum(jmeter_requests_count{run_id=`"$RunId`"})" },
    @{ name = "错误数"; q = "sum(jmeter_requests_errors{run_id=`"$RunId`"})" },
    @{ name = "活跃线程"; q = "sum(jmeter_active_threads_value{run_id=`"$RunId`"})" }
)

$rawCount = 0
foreach ($item in $items) {
    $encoded = [uri]::EscapeDataString($item.q)
    $result = Invoke-RestMethod -Uri "http://localhost:8428/api/v1/query?query=$encoded" -TimeoutSec 10
    if (@($result.data.result).Count -eq 0) {
        Write-Host "$($item.name) = NO_DATA" -ForegroundColor Yellow
        continue
    }
    $value = $result.data.result[0].value[1]
    if ($item.name -eq "原始样本数") {
        $rawCount = [double]$value
    }
    Write-Host "$($item.name) = $value" -ForegroundColor Green
}

if ($rawCount -le 0) {
    throw "run_id=$RunId 没有原始样本，请检查 Listener 是否加载、vm_url 是否正确。"
}

Write-Host ""
Write-Host "指标查询通过。打开看板：http://localhost:3000/d/perfpilot-overview" -ForegroundColor Green
