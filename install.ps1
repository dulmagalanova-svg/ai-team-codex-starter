# Windows PowerShell 5.1+; keep this file ASCII for legacy consoles.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
if ($launcher) {
    $exe = $launcher.Source
    $prefixArgs = @('-3')
} else {
    $launcher = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue
    if (-not $launcher) { throw 'Install Python 3.9+ and reopen PowerShell.' }
    $exe = $launcher.Source
    $prefixArgs = @()
}
& $exe @prefixArgs -m src.compat
if ($LASTEXITCODE -ne 0) { exit 1 }
if (-not (Get-Command codex.exe,codex.cmd -CommandType Application -ErrorAction SilentlyContinue)) {
    throw 'Install Codex CLI and reopen PowerShell.'
}
& $exe @prefixArgs -m unittest discover -s tests -q
if ($LASTEXITCODE -ne 0) { exit 1 }
if (-not (Test-Path -LiteralPath '.\.env')) {
    & $exe @prefixArgs .\configure.py
    if ($LASTEXITCODE -ne 0) { exit 1 }
} else {
    Write-Host 'Keeping your existing .env and workspace.'
}
& $exe @prefixArgs .\doctor.py
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host 'OK. Run: .\start.ps1'
