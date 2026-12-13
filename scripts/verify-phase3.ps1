param(
    [string]$RunId = "",
    [string]$BaselineName = "",
    [int]$ScenarioId = 2,
    [int]$EnvId = 1
)

$ErrorActionPreference = "Stop"

$base = "http://localhost:8000/api"

function Invoke-Api {
    param(
        [string]$Method,
        [string]$Path,
        $Body = $null
    )
    $params = @{
        Uri         = "$base$Path"
        Method      = $Method
        ContentType = "application/json; charset=utf-8"
    }
    if ($null -ne $Body) {
        $params.Body = ($Body | ConvertTo-Json -Depth 8)
    }
    $response = Invoke-RestMethod @params
    if ($response.code -ne 0) {
        throw "API 调用失败: $Method $Path -> $($response.message)"
    }
    return $response.data
}

Write-Host "== 1. 选择基线来源任务 =="
$runs = Invoke-Api -Method Get -Path "/scenarios/$ScenarioId/runs/recent?limit=20"
$successes = @($runs | Where-Object { $_.status -eq "SUCCESS" })
if ($successes.Count -eq 0) {
    throw "场景 $ScenarioId 没有成功任务，请先发起一轮压测"
}

$CompareRunId = ""
if (-not $RunId) {
    foreach ($candidate in $successes) {
        $peer = $successes | Where-Object {
            $_.run_id -ne $candidate.run_id -and
            $_.params_json.threads -eq $candidate.params_json.threads -and
            $_.params_json.ramp -eq $candidate.params_json.ramp -and
            $_.params_json.duration -eq $candidate.params_json.duration
        } | Select-Object -First 1
        if ($peer) {
            $RunId = $candidate.run_id
            $CompareRunId = $peer.run_id
            break
        }
    }
    if (-not $RunId) {
        throw "没有找到两轮同参数档位的成功任务，请再发起一轮同参数压测后重试"
    }
}
$run = Invoke-Api -Method Get -Path "/runs/$RunId"
if ($run.status -ne "SUCCESS") {
    throw "任务 $RunId 状态为 $($run.status)，只有成功任务才能设为基线"
}
Write-Host "基线任务: run_id=$RunId params=$($run.params_json | ConvertTo-Json -Compress)"

Write-Host "== 2. 设为基线 =="
if (-not $BaselineName) {
    $BaselineName = "baseline-" + (Get-Date -Format "yyyyMMddHHmmss")
}
$baseline = Invoke-Api -Method Post -Path "/runs/$RunId/baseline" -Body @{ name = $BaselineName }
Write-Host "基线: id=$($baseline.id) name=$($baseline.name)"
Write-Host "稳定段: $($baseline.snapshot_json.window | ConvertTo-Json -Compress)"
Write-Host "基线指标: $($baseline.snapshot_json.metrics | ConvertTo-Json -Compress)"

Write-Host "== 3. 找同参数档位的另一轮成功任务做对比 =="
$baselineParams = $baseline.snapshot_json.params
if (-not $CompareRunId) {
    $peer = $successes | Where-Object {
        $_.run_id -ne $RunId -and
        $_.params_json.threads -eq $baselineParams.threads -and
        $_.params_json.ramp -eq $baselineParams.ramp -and
        $_.params_json.duration -eq $baselineParams.duration
    } | Select-Object -First 1
    if (-not $peer) {
        throw "没有同参数档位的其他成功任务，请再发起一轮同参数压测后重试"
    }
    $CompareRunId = $peer.run_id
}
Write-Host "对比任务: run_id=$CompareRunId"

$compare = Invoke-Api -Method Get -Path "/runs/$CompareRunId/compare?baseline_id=$($baseline.id)"
Write-Host "结论: $($compare.verdict)"
if (@($compare.reasons).Count -gt 0) {
    $compare.reasons | ForEach-Object { Write-Host "  原因: $_" }
}
$compare.diffs | Select-Object metric, baseline, current, delta_pct, status | Format-Table -AutoSize | Out-String | Write-Host

Write-Host "== 4. 基线列表与删除接口 =="
$list = Invoke-Api -Method Get -Path "/baselines?scenario_id=$ScenarioId&env_id=$EnvId"
Write-Host "基线数量: $(@($list).Count)"

$temp = Invoke-Api -Method Post -Path "/runs/$RunId/baseline" -Body @{ name = "tmp-$BaselineName" }
$deleted = Invoke-Api -Method Delete -Path "/baselines/$($temp.id)"
Write-Host "临时基线已删除: id=$($deleted.id) deleted=$($deleted.deleted)"

Write-Host "== 5. 生成并下载报告 =="
$report = Invoke-Api -Method Post -Path "/runs/$CompareRunId/report?baseline_id=$($baseline.id)"
Write-Host "报告结论: $($report.verdict) 下载地址: $($report.download_url)"
$reportJson = Invoke-Api -Method Get -Path "/runs/$CompareRunId/report"
Write-Host "JSON 报告 diff 项: $(@($reportJson.compare.diffs).Count)"
$reportDir = Join-Path (Split-Path -Parent $PSScriptRoot) "reports"
New-Item -ItemType Directory -Force -Path $reportDir | Out-Null
$reportFile = Join-Path $reportDir "$CompareRunId.html"
Invoke-WebRequest -Uri "$base/runs/$CompareRunId/report/download" -OutFile $reportFile
Write-Host "HTML 报告已下载: $reportFile ($((Get-Item $reportFile).Length) 字节)"

Write-Host ""
Write-Host "验收通过：基线、稳定段、diff 判定、报告生成与下载均正常。"
