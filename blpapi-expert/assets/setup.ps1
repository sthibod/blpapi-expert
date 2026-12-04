# blpapi-expert setup (Windows convenience wrapper).
# Locates a Python interpreter and runs the cross-platform setup.py, which
# installs blpapi + xbbg if missing and validates against your Terminal.
#
#   pwsh assets/setup.ps1          # install what's missing, then validate
#   pwsh assets/setup.ps1 -Check   # validate only, install nothing
#
# Works in both PowerShell 7+ (pwsh) and Windows PowerShell 5.1.
param([switch]$Check)

$ErrorActionPreference = "Stop"

function Test-Python($cmd) {
    if (-not $cmd) { return $false }
    try { & $cmd.Source --version 2>$null | Out-Null; return ($LASTEXITCODE -eq 0) }
    catch { return $false }
}

# Prefer a real interpreter; skip the Windows Store alias stub, which
# "exists" on PATH but only opens the Store instead of running Python.
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not (Test-Python $py)) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not (Test-Python $py)) {
    Write-Error "No working 'python' or 'py' on PATH (the Windows Store alias does not count). Install Python 3.11+ from python.org and re-run."
    exit 1
}

$setup = Join-Path $PSScriptRoot "setup.py"
$argList = @($setup)
if ($Check) { $argList += "--check" }

& $py.Source @argList
exit $LASTEXITCODE
