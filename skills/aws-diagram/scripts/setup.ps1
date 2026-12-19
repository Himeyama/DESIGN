#Requires -Version 7.0
<#
.SYNOPSIS
    Diagnose and prepare the AWS architecture diagram environment.
.DESCRIPTION
    Run without options to diagnose. Use -Install to install draw.io Desktop,
    -DownloadIcons to download the AWS official icon ZIP, and -CheckOnline to
    check the draw.io shape index. PNG export is tested when draw.io is found.
#>
[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$DownloadIcons,
    [switch]$RegisterIcons,
    [switch]$CheckOnline,
    [string]$DrawioPath,
    [string]$CacheDir = (Join-Path ([Environment]::GetFolderPath('UserProfile')) '.cache/aws-diagram'),
    [string]$SmokeOutput
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Find-Drawio {
    param([string]$ExplicitPath)
    $candidates = [System.Collections.Generic.List[string]]::new()
    if ($ExplicitPath) { $candidates.Add($ExplicitPath) }
    foreach ($name in @('draw.io', 'drawio')) {
        $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command) { $candidates.Add($command.Source) }
    }
    if ($IsWindows) {
        if ($env:ProgramFiles) { $candidates.Add((Join-Path $env:ProgramFiles 'draw.io/draw.io.exe')) }
        if ($env:LOCALAPPDATA) { $candidates.Add((Join-Path $env:LOCALAPPDATA 'Programs/draw.io/draw.io.exe')) }
        foreach ($key in @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
                'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
                'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*')) {
            $entries = @(Get-ItemProperty $key -ErrorAction SilentlyContinue | Where-Object { $_.PSObject.Properties['DisplayName'] -and $_.DisplayName -like '*draw.io*' })
            foreach ($entry in $entries) {
                if ($entry.PSObject.Properties['InstallLocation'] -and $entry.InstallLocation) {
                    $candidates.Add((Join-Path $entry.InstallLocation 'draw.io.exe'))
                }
                if ($entry.PSObject.Properties['DisplayIcon'] -and $entry.DisplayIcon) {
                    $candidates.Add(($entry.DisplayIcon -split ',')[0].Trim('"'))
                }
            }
        }
        foreach ($drive in [System.IO.DriveInfo]::GetDrives()) {
            if ($drive.DriveType -eq [System.IO.DriveType]::Fixed -and $drive.IsReady) {
                $candidates.Add((Join-Path $drive.RootDirectory.FullName 'Program Files/draw.io/draw.io.exe'))
            }
        }
    } elseif ($IsMacOS) {
        $candidates.Add('/Applications/draw.io.app/Contents/MacOS/draw.io')
        $candidates.Add((Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Applications/draw.io.app/Contents/MacOS/draw.io'))
    }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return (Resolve-Path -LiteralPath $candidate).Path }
    }
    return $null
}

function Invoke-Native {
    param([string]$Program, [string[]]$Arguments)
    Write-Host "+ $Program $($Arguments -join ' ')"
    $quoted = @($Arguments | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' })
    $process = Start-Process -FilePath $Program -ArgumentList $quoted -Wait -PassThru -NoNewWindow
    if ($process.ExitCode -ne 0) { throw "Command failed ($($process.ExitCode)): $Program" }
}

function Save-OfficialIcons {
    param([string]$Destination)
    $pageUrl = 'https://aws.amazon.com/architecture/icons/'
    $page = (Invoke-WebRequest -Uri $pageUrl -TimeoutSec 45).Content
    $page = [System.Net.WebUtility]::HtmlDecode($page)
    $matchesFound = [regex]::Matches($page, 'https://[^\s"''<>]+?\.zip(?:\?[^\s"''<>]*)?', 'IgnoreCase')
    $urls = @($matchesFound | ForEach-Object { $_.Value } | Where-Object {
        $uri = [Uri]$_
        $uri.Host -in @('d1.awsstatic.com', 'aws.amazon.com') -and $_ -match '(?i)(asset|icon)[-_ ]?package'
    } | Select-Object -Unique)
    if ($urls.Count -ne 1) { throw "Could not identify a unique official icon ZIP on $pageUrl" }
    $url = $urls[0]
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    $target = Join-Path $Destination ([IO.Path]::GetFileName(([Uri]$url).AbsolutePath))
    $temp = Join-Path $Destination ('.download-' + [Guid]::NewGuid().ToString('N') + '.zip')
    try {
        Invoke-WebRequest -Uri $url -OutFile $temp -TimeoutSec 300
        $archive = [IO.Compression.ZipFile]::OpenRead($temp)
        try {
            if (-not ($archive.Entries | Where-Object { $_.FullName -match '\.svg$' } | Select-Object -First 1)) {
                throw 'The AWS archive contains no SVG files.'
            }
        } finally { $archive.Dispose() }
        $hash = (Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash.ToLowerInvariant()
        Move-Item -LiteralPath $temp -Destination $target -Force
        @{ source_page = $pageUrl; url = $url; file = [IO.Path]::GetFileName($target); sha256 = $hash } |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Destination 'icons-manifest.json') -Encoding utf8
        Write-Host "Official AWS icon ZIP: $target"
        Write-Host "SHA-256: $hash"
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
    }
}

function New-AwsLibraries {
    param([string]$Destination)
    $manifestPath = Join-Path $Destination 'icons-manifest.json'
    if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'Official icon manifest is missing; run with -DownloadIcons first.' }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    $zipPath = Join-Path $Destination ([IO.Path]::GetFileName([string]$manifest.file))
    if (-not (Test-Path -LiteralPath $zipPath) -or (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash -ne $manifest.sha256) {
        throw 'Official icon ZIP is missing or its hash does not match the manifest.'
    }
    $sourceUri = [Uri]$manifest.url
    if ($sourceUri.Scheme -ne 'https' -or $sourceUri.Host -notin @('d1.awsstatic.com', 'aws.amazon.com')) { throw 'The manifest does not point to an AWS official distribution host.' }
    $libraryDir = Join-Path $Destination 'libraries'
    New-Item -ItemType Directory -Path $libraryDir -Force | Out-Null
    $archive = [IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        $groups = @($archive.Entries | Where-Object {
            $_.FullName -match '(?i)\.svg$' -and $_.FullName -notmatch '(^|/)__MACOSX/' -and $_.Name -notlike '._*'
        } | Group-Object { ($_.FullName -split '/')[0] })
        if ($groups.Count -eq 0) { throw 'No SVG icons were found in the archive.' }
        $libraryPaths = [System.Collections.Generic.List[string]]::new()
        foreach ($group in $groups) {
            $items = [System.Collections.Generic.List[object]]::new()
            foreach ($entry in $group.Group) {
                $stream = $entry.Open()
                $buffer = [IO.MemoryStream]::new()
                try { $stream.CopyTo($buffer); $svg = $buffer.ToArray() } finally { $stream.Dispose(); $buffer.Dispose() }
                $title = ($entry.FullName -split '/', 2)[-1] -replace '\.svg$', ''
                $items.Add(@{ data = 'data:image/svg+xml;base64,' + [Convert]::ToBase64String($svg); w = 48; h = 48; title = $title; aspect = 'fixed' })
            }
            $name = ($group.Name -replace '_\d+$', '') -replace '[^a-zA-Z0-9_-]', '-'
            $path = Join-Path $libraryDir ("AWS-Official-$name.xml")
            $json = ConvertTo-Json -InputObject @($items.ToArray()) -Depth 5 -Compress
            $escaped = [System.Security.SecurityElement]::Escape($json)
            [IO.File]::WriteAllText($path, "<mxlibrary>$escaped</mxlibrary>", [Text.UTF8Encoding]::new($false))
            $libraryPaths.Add([IO.Path]::GetFullPath($path))
            Write-Host "Library: $path ($($items.Count) SVGs)"
        }
        return ,$libraryPaths.ToArray()
    } finally { $archive.Dispose() }
}

function Test-EmbeddedPng {
    param([string]$Path, [string]$Source)
    $bytes = [IO.File]::ReadAllBytes($Path)
    $signature = [byte[]](137,80,78,71,13,10,26,10)
    if ($bytes.Length -lt 8 -or [Convert]::ToBase64String($bytes[0..7]) -ne [Convert]::ToBase64String($signature)) { return $false }
    $offset = 8
    while ($offset + 12 -le $bytes.Length) {
        $lengthBytes = $bytes[$offset..($offset + 3)]
        if ([BitConverter]::IsLittleEndian) { [array]::Reverse($lengthBytes) }
        $length = [BitConverter]::ToUInt32($lengthBytes, 0)
        if ($length -gt ($bytes.Length - $offset - 12)) { return $false }
        $kind = [Text.Encoding]::ASCII.GetString($bytes, $offset + 4, 4)
        if ($kind -eq 'zTXt' -and $length -gt 2) {
            $start = $offset + 8
            $end = $start + [int]$length
            $zero = [Array]::IndexOf($bytes, [byte]0, $start, [int]$length)
            if ($zero -ge 0 -and $zero + 2 -lt $end) {
                $key = [Text.Encoding]::ASCII.GetString($bytes, $start, $zero - $start)
                if ($key -in @('mxfile', 'mxGraphModel') -and $bytes[$zero + 1] -eq 0) {
                    $stream = [IO.MemoryStream]::new($bytes, $zero + 2, $end - $zero - 2)
                    $zip = [IO.Compression.ZLibStream]::new($stream, [IO.Compression.CompressionMode]::Decompress)
                    $reader = [IO.StreamReader]::new($zip, [Text.Encoding]::UTF8)
                    try { $text = [Uri]::UnescapeDataString($reader.ReadToEnd()) } finally { $reader.Dispose(); $stream.Dispose() }
                    [xml]$embedded = $text
                    [xml]$original = Get-Content -LiteralPath $Source -Raw
                    $actual = @($embedded.SelectNodes('//mxCell') | ForEach-Object { '{0}|{1}|{2}' -f $_.GetAttribute('id'), $_.GetAttribute('source'), $_.GetAttribute('target') } | Sort-Object)
                    $expected = @($original.SelectNodes('//mxCell') | ForEach-Object { '{0}|{1}|{2}' -f $_.GetAttribute('id'), $_.GetAttribute('source'), $_.GetAttribute('target') } | Sort-Object)
                    return $expected.Count -gt 0 -and -not (Compare-Object $expected $actual)
                }
            }
        }
        $offset += 12 + [int]$length
    }
    return $false
}

try {
    Write-Host "PowerShell: $($PSVersionTable.PSVersion)"
    $drawio = Find-Drawio -ExplicitPath $DrawioPath
    if ($DrawioPath -and -not (Test-Path -LiteralPath $DrawioPath -PathType Leaf)) { throw "draw.io not found: $DrawioPath" }
    Write-Host "draw.io: $(if ($drawio) { $drawio } else { 'missing' })"
    if ($Install -and -not $drawio) {
        if ($IsWindows -and (Get-Command winget -ErrorAction SilentlyContinue)) {
            Invoke-Native 'winget' @('install','--id','JGraph.Draw','--exact','--source','winget','--accept-package-agreements','--accept-source-agreements','--disable-interactivity')
        } elseif ($IsMacOS -and (Get-Command brew -ErrorAction SilentlyContinue)) {
            Invoke-Native 'brew' @('install','--cask','drawio')
        } else { throw 'Install draw.io Desktop manually: https://github.com/jgraph/drawio-desktop/releases' }
        $drawio = Find-Drawio
        if (-not $drawio) { throw 'draw.io was installed but not found; specify -DrawioPath.' }
    }
    if ($DownloadIcons) { Save-OfficialIcons -Destination $CacheDir; $RegisterIcons = $true }
    $previousConfig = $env:DRAWIO_CONFIG
    $previousConfigFile = $env:DRAWIO_CONFIG_FILE
    if ($RegisterIcons) {
        if (-not $drawio) { throw 'draw.io Desktop must be installed before registering the libraries.' }
        if (-not $IsWindows) { throw 'Automatic persistent library registration currently supports Windows only.' }
        $version = (Get-Item -LiteralPath $drawio).VersionInfo.ProductVersion
        if (-not $version -or ([version]($version -split '[-+]')[0]) -lt [version]'32.8.8') { throw "draw.io Desktop 32.8.8 or newer is required; found: $version" }
        $configPath = [IO.Path]::GetFullPath((Join-Path $CacheDir 'drawio-config.json'))
        $userConfigFile = [Environment]::GetEnvironmentVariable('DRAWIO_CONFIG_FILE', 'User')
        $userConfig = [Environment]::GetEnvironmentVariable('DRAWIO_CONFIG', 'User')
        if ($env:DRAWIO_CONFIG -or $userConfig -or ($env:DRAWIO_CONFIG_FILE -and $env:DRAWIO_CONFIG_FILE -ne $configPath) -or ($userConfigFile -and $userConfigFile -ne $configPath)) { throw 'Existing DRAWIO_CONFIG settings detected. Preserve them and configure the generated libraries manually.' }
        if (Get-Process -Name 'draw.io' -ErrorAction SilentlyContinue) { throw 'Close all draw.io windows before registering the libraries, then rerun with -RegisterIcons.' }
        $paths = New-AwsLibraries -Destination $CacheDir
        $ids = @($paths | ForEach-Object { 'S' + [Uri]::EscapeDataString($_) })
        $configuration = @{ defaults = @{ defaultCustomLibraries = $ids } } | ConvertTo-Json -Depth 5
        [IO.File]::WriteAllText($configPath, $configuration, [Text.UTF8Encoding]::new($false))
        [Environment]::SetEnvironmentVariable('DRAWIO_CONFIG_FILE', $configPath, 'User')
        if (-not ('AwsDiagramEnvironmentNotification' -as [type])) {
            Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class AwsDiagramEnvironmentNotification {
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern IntPtr SendMessageTimeout(IntPtr window, uint message, UIntPtr wParam,
        string lParam, uint flags, uint timeout, out UIntPtr result);
}
'@
        }
        $notificationResult = [UIntPtr]::Zero
        [void][AwsDiagramEnvironmentNotification]::SendMessageTimeout([IntPtr]0xffff, 0x1a, [UIntPtr]::Zero, 'Environment', 2, 5000, [ref]$notificationResult)
        $env:DRAWIO_CONFIG_FILE = $configPath
        Write-Host "Registered draw.io configuration: $configPath"
        Write-Host 'Restart existing launchers or sign out and in if needed to refresh their environment.'
    }
    if ($CheckOnline) {
        $index = Invoke-RestMethod 'https://cdn.jsdelivr.net/gh/jgraph/drawio-mcp@main/shape-search/search-index.json' -TimeoutSec 45
        $count = @($index | Where-Object { $_.tags -match 'aws4' }).Count
        Write-Host "Online AWS shape index entries: $count"
        if (-not $count) { throw 'No AWS entries in online shape index.' }
    }
    if ($drawio) {
        $tempDir = Join-Path ([IO.Path]::GetTempPath()) ('aws-diagram-' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tempDir | Out-Null
        try {
            $png = Join-Path $tempDir 'test.drawio.png'
            $source = Join-Path (Split-Path $PSScriptRoot -Parent) 'examples/web-server.drawio'
            Invoke-Native $drawio @('--disable-gpu','-x','-f','png','-e','-o',$png,$source)
            if (-not (Test-Path -LiteralPath $png) -or -not (Test-EmbeddedPng $png $source)) { throw 'PNG missing or embedded cells differ from source.' }
            Write-Host 'PNG embedded cell IDs and connections match the source.'
            if ($SmokeOutput) { Copy-Item -LiteralPath $png -Destination $SmokeOutput -Force; Write-Host "Smoke test image: $SmokeOutput" }
            Write-Host 'Inspect AWS shapes and visual quality separately.'
        } finally {
            Remove-Item -LiteralPath $tempDir -Recurse -Force
            if ($RegisterIcons) { $env:DRAWIO_CONFIG = $previousConfig; $env:DRAWIO_CONFIG_FILE = $previousConfigFile }
        }
    } else { throw 'draw.io is missing; export test skipped.' }
    Write-Host "Icon manifest: $(Join-Path $CacheDir 'icons-manifest.json')"
} catch {
    [Console]::Error.WriteLine("ERROR: $_")
    exit 1
}
