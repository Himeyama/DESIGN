#Requires -Version 7.0
<# .SYNOPSIS Validate an AWS architecture diagram with uv or Python. #>
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)][string]$InputPath,
    [string]$Source,
    [string]$Requirements,
    [string]$LibraryDir,
    [string]$RenderedSvg,
    [ValidateRange(0.25, 1000)][double]$MaxWhitespace = 8,
    [switch]$Json
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$arguments = @((Join-Path $PSScriptRoot 'validate.py'), $InputPath)
if ($Source) { $arguments += @('--source', $Source) }
if ($Requirements) { $arguments += @('--requirements', $Requirements) }
if ($LibraryDir) { $arguments += @('--library-dir', $LibraryDir) }
if ($RenderedSvg) { $arguments += @('--rendered-svg', $RenderedSvg) }
$arguments += @('--max-whitespace', $MaxWhitespace.ToString([Globalization.CultureInfo]::InvariantCulture))
if ($Json) { $arguments += '--json' }

$uv = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($uv) {
    $versionText = & $uv.Source --version 2>$null
    if ($LASTEXITCODE -eq 0 -and $versionText -match '^uv\s+(\d+)\.(\d+)\.(\d+)' -and [version]($Matches[1..3] -join '.') -ge [version]'0.8.0') {
        & $uv.Source run --quiet --no-project --python '>=3.9' @arguments
        exit $LASTEXITCODE
    }
    [Console]::Error.WriteLine('uv 0.8.0 or newer is required; checking Python instead.')
}
$python = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($python) {
    $versionText = & $python.Source --version 2>&1
    if ($LASTEXITCODE -eq 0 -and $versionText -match '^Python\s+(\d+)\.(\d+)\.(\d+)' -and [version]($Matches[1..3] -join '.') -ge [version]'3.9.0') {
        & $python.Source @arguments
        exit $LASTEXITCODE
    }
}
[Console]::Error.WriteLine('Install uv 0.8.0+ or Python 3.9+ to run the validator.')
exit 2
