# 本文件必须保留 UTF-8 BOM，兼容 Windows PowerShell 5。
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "target\mall-tiny"

if (Test-Path (Join-Path $source "pom.xml")) {
    Write-Host "靶场源码已存在：$source"
    return
}

New-Item -ItemType Directory -Force (Join-Path $root "target") | Out-Null
git clone --depth 1 --branch 3.x https://github.com/macrozheng/mall-tiny.git $source
if ($LASTEXITCODE -ne 0) {
    throw "mall-tiny 源码下载失败，请检查网络或 GitHub 访问情况。"
}

Write-Host "靶场源码准备完成：$source"
