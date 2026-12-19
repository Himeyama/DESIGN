#Requires -Version 7.0
<# .SYNOPSIS Validate an AWS architecture diagram with uv, Python, or Node.js. #>
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)][string]$InputPath,
    [string]$Source,
    [string]$Requirements,
    [string]$LibraryDir,
    [string]$RenderedSvg,
    [ValidateRange(0.25, 1000)][double]$MaxWhitespace = 8,
    [ValidateSet('auto', 'python', 'node')][string]$Runtime = 'auto',
    [switch]$Json
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$commonArguments = @($InputPath)
if ($Source) { $commonArguments += @('--source', $Source) }
if ($Requirements) { $commonArguments += @('--requirements', $Requirements) }
if ($LibraryDir) { $commonArguments += @('--library-dir', $LibraryDir) }
if ($RenderedSvg) { $commonArguments += @('--rendered-svg', $RenderedSvg) }
$commonArguments += @('--max-whitespace', $MaxWhitespace.ToString([Globalization.CultureInfo]::InvariantCulture))
if ($Json) { $commonArguments += '--json' }

if ($Runtime -in @('auto', 'python')) {
    $pyArguments = @((Join-Path $PSScriptRoot 'validate.py')) + $commonArguments
    $uv = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($uv) {
        $versionText = & $uv.Source --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $versionText -match '^uv\s+(\d+)\.(\d+)\.(\d+)' -and [version]($Matches[1..3] -join '.') -ge [version]'0.8.0') {
            & $uv.Source run --quiet --no-project --python '>=3.9' @pyArguments
            exit $LASTEXITCODE
        }
        [Console]::Error.WriteLine('uv 0.8.0 or newer is required; checking Python instead.')
    }
    $python = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($python) {
        $versionText = & $python.Source --version 2>&1
        if ($LASTEXITCODE -eq 0 -and $versionText -match '^Python\s+(\d+)\.(\d+)\.(\d+)' -and [version]($Matches[1..3] -join '.') -ge [version]'3.9.0') {
            & $python.Source @pyArguments
            exit $LASTEXITCODE
        }
    }
    if ($Runtime -eq 'python') {
        [Console]::Error.WriteLine('Install uv 0.8.0+ or Python 3.9+ to run the Python validator.')
        exit 2
    }
}

if ($Runtime -in @('auto', 'node')) {
    $node = Get-Command node -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($node) {
        $versionText = & $node.Source --version 2>$null
        if ($LASTEXITCODE -eq 0 -and $versionText -match '^v(\d+)\.(\d+)\.(\d+)' -and [version]($Matches[1..3] -join '.') -ge [version]'20.0.0') {
            if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'node_modules/saxes') -PathType Container)) {
                [Console]::Error.WriteLine("Node.js dependencies are missing; run: npm ci --prefix `"$PSScriptRoot`"")
                exit 2
            }
            $nodeArguments = @((Join-Path $PSScriptRoot 'validate.mjs')) + $commonArguments
            & $node.Source @nodeArguments
            exit $LASTEXITCODE
        }
        [Console]::Error.WriteLine('Node.js 20.0.0 or newer is required to run the Node.js validator.')
        if ($Runtime -eq 'node') { exit 2 }
    } elseif ($Runtime -eq 'node') {
        [Console]::Error.WriteLine('Install Node.js 20+ (and run npm ci in scripts/) to run the Node.js validator.')
        exit 2
    }
}

[Console]::Error.WriteLine('Install uv 0.8.0+, Python 3.9+, or Node.js 20+ (with npm ci in scripts/) to run the validator.')
exit 2
