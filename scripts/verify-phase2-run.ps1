# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [int]$Threads = 5,
    [int]$Duration = 20,
    [int]$Ramp = 2
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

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

Write-Host "== 1. 准备项目 / 环境 / 场景 =="
$projects = Invoke-Api -Method Get -Path "/projects"
$project = $projects | Where-Object { $_.name -eq "PerfPilot Demo" } | Select-Object -First 1
if (-not $project) {
    $project = Invoke-Api -Method Post -Path "/projects" -Body @{
        name        = "PerfPilot Demo"
        description = "阶段 2 验收用项目"
    }
}
Write-Host "项目: id=$($project.id)"

$environments = Invoke-Api -Method Get -Path "/projects/$($project.id)/environments"
$environment = $environments | Where-Object { $_.name -eq "docker-local" } | Select-Object -First 1
if (-not $environment) {
    $environment = Invoke-Api -Method Post -Path "/projects/$($project.id)/environments" -Body @{
        name     = "docker-local"
        base_url = "http://mall-tiny:8080"
    }
}
Write-Host "环境: id=$($environment.id) base_url=$($environment.base_url)"

$scenarios = Invoke-Api -Method Get -Path "/projects/$($project.id)/scenarios"
$scenario = $scenarios | Where-Object { $_.name -eq "mall-tiny-login-baseline" } | Select-Object -First 1
if (-not $scenario) {
    $scenario = Invoke-Api -Method Post -Path "/scenarios" -Body @{
        project_id  = $project.id
        name        = "mall-tiny-login-baseline"
        params_json = @{ threads = 5; ramp = 2; duration = 20 }
    }
}
Write-Host "场景: id=$($scenario.id)"

Write-Host "== 2. 上传 JMX =="
$uploadRaw = curl.exe -s -X POST -F "file=@jmeter/target-baseline.jmx" "$base/scenarios/$($scenario.id)/jmx"
$upload = $uploadRaw | ConvertFrom-Json
if ($upload.code -ne 0) {
    throw "JMX 上传失败: $uploadRaw"
}
Write-Host "JMX: $($upload.data.jmx_path)"

Write-Host "== 3. 发起压测 =="
$run = Invoke-Api -Method Post -Path "/runs" -Body @{
    scenario_id    = $scenario.id
    environment_id = $environment.id
    params         = @{ threads = $Threads; ramp = $Ramp; duration = $Duration }
}
$runId = $run.run_id
Write-Host "run_id=$runId status=$($run.status)"

Write-Host "== 4. 轮询状态 =="
$deadline = (Get-Date).AddSeconds(180)
do {
    Start-Sleep -Seconds 3
    $run = Invoke-Api -Method Get -Path "/runs/$runId"
    Write-Host "status=$($run.status)"
} while ($run.status -in @("PENDING", "RUNNING") -and (Get-Date) -lt $deadline)

if ($run.status -ne "SUCCESS") {
    Write-Host "== 最后 30 行日志 =="
    $log = Invoke-Api -Method Get -Path "/runs/$runId/log?lines=30"
    $log.lines | ForEach-Object { Write-Host $_ }
    throw "压测未成功，当前状态: $($run.status)"
}

Write-Host "== 5. 汇总结果 =="
$summary = Invoke-Api -Method Get -Path "/runs/$runId/summary"
$summary | ConvertTo-Json -Depth 5

Write-Host "== 6. 实时指标（VictoriaMetrics） =="
# Listener 指标有数秒写入可见性延迟，先等一会再查
Start-Sleep -Seconds 15
foreach ($metric in @("tps", "rt_p95", "errors")) {
    try {
        $series = Invoke-Api -Method Get -Path "/runs/$runId/metrics?metric=$metric"
        $count = @($series.series).Count
        Write-Host "$metric 点数 = $count"
        if ($count -eq 0) {
            Write-Warning "$metric 暂无数据，请确认监控栈已启动且 Listener 正常上报。"
        }
    }
    catch {
        Write-Warning "$metric 查询失败或监控栈未启动：$($_.Exception.Message)"
    }
}

Write-Host ""
Write-Host "验收通过：平台已完成创建场景 -> 上传 JMX -> 发起压测 -> 汇总结果。"
