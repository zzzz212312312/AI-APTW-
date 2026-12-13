# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
param(
    [string]$JmeterHome = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "listener")

mvn -q -DskipTests package
if ($LASTEXITCODE -ne 0) {
    throw "Listener 构建失败，请保留上方 Maven 日志。"
}

$jar = Join-Path $root "listener\target\perfpilot-jmeter-listener.jar"
if (-not (Test-Path $jar)) {
    throw "未找到构建产物：$jar"
}
Write-Host "构建成功：$jar" -ForegroundColor Green

if (-not $JmeterHome) {
    $cmd = Get-Command jmeter -ErrorAction SilentlyContinue
    if ($cmd) {
        $JmeterHome = Split-Path (Split-Path $cmd.Source -Parent) -Parent
    }
}

if ($JmeterHome -and (Test-Path (Join-Path $JmeterHome "lib\ext"))) {
    Copy-Item $jar (Join-Path $JmeterHome "lib\ext") -Force
    Write-Host "已安装到：$(Join-Path $JmeterHome 'lib\ext')" -ForegroundColor Green
} else {
    Write-Host "未自动安装。请把 jar 复制到 JMeter 的 lib/ext 目录后重启 JMeter。" -ForegroundColor Yellow
}
