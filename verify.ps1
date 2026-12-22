# 指语连心 · 一键回归门禁
# 用法: pwsh -NoProfile -File .\verify.ps1
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
python -B -m compileall -q app desktop_app tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -B tests\run_all.py
exit $LASTEXITCODE
