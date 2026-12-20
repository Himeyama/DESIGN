#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)][string]$Source,
    [Parameter(Mandatory, Position = 1)][string]$Output,
    [string]$DrawioPath,
    [ValidateRange(1, 3600)][int]$TimeoutSeconds = 60
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/find-drawio.ps1"

$program = Find-Drawio $DrawioPath
if (-not $program) { throw 'draw.io Desktop executable was not found.' }
$inputFile = (Resolve-Path -LiteralPath $Source).ProviderPath
$outputFile = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
$format = [IO.Path]::GetExtension($outputFile).TrimStart('.').ToLowerInvariant()
if ($format -notin 'png', 'svg') { throw 'The output extension must be .png or .svg.' }
if (Test-Path -LiteralPath $outputFile) { throw "Output already exists: $outputFile" }

# Stage beside the destination so concurrent exports and stale files cannot satisfy the wait.
$staging = Join-Path ([IO.Path]::GetDirectoryName($outputFile)) ('aws-diagram-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $staging | Out-Null
$pending = Join-Path $staging "export.$format"
$process = $null
try {
    $launch = [Diagnostics.ProcessStartInfo]::new($program)
    $launch.UseShellExecute = $false
    $launch.CreateNoWindow = $true
    foreach ($argument in @('--disable-gpu', '-x', '-f', $format, '-e', '-o', $pending, $inputFile)) {
        $launch.ArgumentList.Add($argument)
    }
    if ($format -eq 'png') {
        $launch.ArgumentList.Add('--scale')
        $launch.ArgumentList.Add('4')
    }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $process = [Diagnostics.Process]::Start($launch)
    $lastLength = 0
    $lastWrite = [DateTime]::MinValue
    $stableSince = 0
    while ($timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        if ($process.HasExited -and $process.ExitCode -ne 0) {
            throw "draw.io exited with code $($process.ExitCode) while exporting $Source."
        }
        $file = Get-Item -LiteralPath $pending -ErrorAction SilentlyContinue
        if (-not $file -or $file.Length -eq 0) {
            $lastLength = 0
        } elseif ($file.Length -ne $lastLength -or $file.LastWriteTimeUtc -ne $lastWrite) {
            $lastLength = $file.Length
            $lastWrite = $file.LastWriteTimeUtc
            $stableSince = $timer.ElapsedMilliseconds
        } elseif ($timer.ElapsedMilliseconds - $stableSince -ge 750) {
            try {
                $stream = [IO.File]::Open($pending, 'Open', 'Read', 'Read')
                try {
                    if ($format -eq 'png' -and $stream.Length -ge 20) {
                        $tail = [byte[]]::new(12)
                        $null = $stream.Seek(-12, 'End')
                        $count = $stream.Read($tail, 0, $tail.Length)
                        $complete = $count -eq 12 -and [BitConverter]::ToString($tail) -eq '00-00-00-00-49-45-4E-44-AE-42-60-82'
                    } elseif ($format -eq 'svg') {
                        $svg = [Xml.XmlDocument]::new()
                        $svg.XmlResolver = $null
                        $svg.Load($stream)
                        $complete = $svg.DocumentElement.LocalName -eq 'svg'
                    } else {
                        $complete = $false
                    }
                } finally { $stream.Dispose() }
            } catch [IO.IOException], [Xml.XmlException] {
                $complete = $false
            }
            if ($complete) {
                [IO.File]::Move($pending, $outputFile)
                return
            }
        }
        Start-Sleep -Milliseconds 200
    }
    throw "Timed out after ${TimeoutSeconds}s waiting for a complete $format export: $outputFile"
} finally {
    if ($process) { $process.Dispose() }
    [IO.File]::Delete($pending)
    [IO.Directory]::Delete($staging)
}
