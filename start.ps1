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
& $exe @prefixArgs .\doctor.py
if ($LASTEXITCODE -ne 0) { exit 1 }
& $exe @prefixArgs -m src.main
exit $LASTEXITCODE
