#Requires -Version 7.0
<#
.SYNOPSIS
    Install draw.io Desktop mechanically with package-manager and direct GitHub Releases fallback.
.DESCRIPTION
    Checks for an existing draw.io Desktop installation first. If missing, attempts
    winget (Windows) or Homebrew (macOS) unless -PreferDirect or -Portable is set,
    then falls back to downloading the official release asset from GitHub Releases
    (jgraph/drawio-desktop). Supports Windows, macOS, and Linux.
#>
[CmdletBinding()]
param(
    [string]$Version,
    [string]$InstallDir,
    [switch]$Portable,
    [switch]$PreferDirect,
    [string]$DrawioPath,
    [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Find-Drawio {
    param([string]$ExplicitPath, [string]$ExtraDir)
    $candidates = [System.Collections.Generic.List[string]]::new()
    if ($ExplicitPath) { $candidates.Add($ExplicitPath) }
    if ($ExtraDir) {
        if ($IsWindows) {
            $candidates.Add((Join-Path $ExtraDir 'draw.io.exe'))
        } elseif ($IsMacOS) {
            $candidates.Add((Join-Path $ExtraDir 'draw.io.app/Contents/MacOS/draw.io'))
        } else {
            $candidates.Add((Join-Path $ExtraDir 'drawio'))
            $candidates.Add((Join-Path $ExtraDir 'draw.io'))
        }
    }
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
    } else {
        $homeDir = [Environment]::GetFolderPath('UserProfile')
        $candidates.Add((Join-Path $homeDir '.local/bin/drawio'))
        $candidates.Add('/usr/bin/drawio')
        $candidates.Add('/usr/local/bin/drawio')
        $candidates.Add('/opt/drawio/drawio')
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

function Get-DrawioVersion {
    param([string]$Path)
    if (-not $Path) { return $null }
    try {
        if ($IsWindows) {
            return (Get-Item -LiteralPath $Path).VersionInfo.ProductVersion
        }
        $out = & $Path --version 2>$null | Select-Object -First 1
        if ($LASTEXITCODE -eq 0 -and $out) { return ([string]$out).Trim() }
    } catch { }
    return $null
}

function Write-Result {
    param([hashtable]$Data)
    if ($Json) {
        $Data | ConvertTo-Json -Depth 5 | Write-Output
    } else {
        Write-Host "status: $($Data.status)"
        Write-Host "method: $($Data.method)"
        if ($Data.version) { Write-Host "version: $($Data.version)" }
        if ($Data.path) { Write-Host "path: $($Data.path)" }
        if ($Data.sourceUrl) { Write-Host "sourceUrl: $($Data.sourceUrl)" }
        if ($Data.sha256) { Write-Host "sha256: $($Data.sha256)" }
        if ($Data.note) { Write-Host "note: $($Data.note)" }
    }
}

function Invoke-PackageManager {
    param([string]$Program, [string[]]$Arguments)
    if ($Json) {
        & $Program @Arguments 1>$null
    } else {
        Write-Host "+ $Program $($Arguments -join ' ')"
        & $Program @Arguments
    }
    return $LASTEXITCODE
}

function Get-ReleaseAsset {
    param([string]$RequestedVersion, [switch]$UsePortable)
    $headers = @{
        'User-Agent' = 'aws-diagram-install-drawio'
        'Accept'     = 'application/vnd.github+json'
    }
    if ($RequestedVersion) {
        $tag = if ($RequestedVersion.StartsWith('v')) { $RequestedVersion } else { 'v' + $RequestedVersion }
        $apiUrl = "https://api.github.com/repos/jgraph/drawio-desktop/releases/tags/$tag"
    } else {
        $apiUrl = 'https://api.github.com/repos/jgraph/drawio-desktop/releases/latest'
    }
    $release = Invoke-RestMethod -Uri $apiUrl -Headers $headers -TimeoutSec 60
    $assets = @($release.assets)
    if (-not $assets.Count) { throw "No release assets found at $apiUrl" }

    $arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    $patterns = @()
    if ($IsWindows) {
        if ($arch -eq 'arm64') {
            if ($UsePortable) {
                $patterns = @('(?i)-windows-arm64-no-installer\.exe$', '(?i)-windows-arm64.*\.zip$', '(?i)-windows\.zip$')
            } else {
                $patterns = @('(?i)-windows-arm64-installer\.exe$', '(?i)-windows-arm64-no-installer\.exe$', '(?i)-windows-installer\.exe$')
            }
        } else {
            if ($UsePortable) {
                $patterns = @('(?i)(?<!arm64)-windows\.zip$', '(?i)(?<!arm64)-windows-.*\.zip$', '(?i)(?<!arm64)-windows-no-installer\.exe$')
            } else {
                $patterns = @('(?i)(?<!arm64)-windows-installer\.exe$', '(?i)(?<!arm64)-windows\.zip$', '(?i)(?<!arm64)-windows-no-installer\.exe$')
            }
        }
    } elseif ($IsMacOS) {
        if ($arch -eq 'arm64') {
            $patterns = @('(?i)-arm64.*\.dmg$', '(?i)-universal.*\.dmg$', '(?i)\.dmg$')
        } else {
            $patterns = @('(?i)-x64.*\.dmg$', '(?i)-universal.*\.dmg$', '(?i)\.dmg$')
        }
    } else {
        if ($arch -eq 'arm64') {
            $patterns = @('(?i)-arm64.*\.AppImage$', '(?i)-aarch64.*\.AppImage$')
        } else {
            $patterns = @('(?i)-x86_64.*\.AppImage$', '(?i)-amd64.*\.AppImage$', '(?i)\.AppImage$')
        }
    }

    $selected = $null
    foreach ($pattern in $patterns) {
        $selected = $assets | Where-Object {
            $_.name -match $pattern -and $_.name -notmatch '(?i)\.blockmap$' -and ($arch -eq 'arm64' -or $_.name -notmatch '(?i)arm64')
        } | Select-Object -First 1
        if ($selected) { break }
    }
    if (-not $selected) {
        $names = ($assets | ForEach-Object { $_.name }) -join ', '
        throw "Could not find a matching draw.io Desktop asset for this OS/arch ($arch). Available: $names"
    }

    $downloadUri = [Uri]$selected.browser_download_url
    if ($downloadUri.Scheme -ne 'https' -or $downloadUri.Host -notin @('github.com', 'objects.githubusercontent.com')) {
        throw "Refusing to download from unexpected host: $($downloadUri.Host)"
    }

    $expectedSha256 = $null
    if ($selected.PSObject.Properties['digest'] -and $selected.digest -match '^sha256:([0-9a-fA-F]{64})$') {
        $expectedSha256 = $Matches[1].ToLowerInvariant()
    }

    return [PSCustomObject]@{
        Tag            = [string]$release.tag_name
        Name           = [string]$selected.name
        Url            = $downloadUri.AbsoluteUri
        ExpectedSha256 = $expectedSha256
    }
}

function Install-DirectRelease {
    param([string]$RequestedVersion, [string]$TargetDir, [switch]$UsePortable)
    $asset = Get-ReleaseAsset -RequestedVersion $RequestedVersion -UsePortable:$UsePortable
    $tempDir = Join-Path ([IO.Path]::GetTempPath()) ('drawio-install-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    try {
        $file = Join-Path $tempDir $asset.Name
        if (-not $Json) { Write-Host "Downloading $($asset.Url)" }
        Invoke-WebRequest -Uri $asset.Url -OutFile $file -TimeoutSec 300
        $actualSha256 = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($asset.ExpectedSha256 -and $actualSha256 -ne $asset.ExpectedSha256) {
            throw "SHA-256 mismatch for $($asset.Name): expected $($asset.ExpectedSha256), got $actualSha256"
        }

        $installedPath = $null
        if ($IsWindows) {
            if ($asset.Name -match '(?i)\.zip$') {
                $dest = if ($TargetDir) { $TargetDir } else { Join-Path $env:LOCALAPPDATA 'Programs/draw.io' }
                $extractDir = Join-Path $tempDir 'extracted'
                Expand-Archive -LiteralPath $file -DestinationPath $extractDir -Force
                $exe = Get-ChildItem -Path $extractDir -Filter 'draw.io.exe' -File -Recurse | Select-Object -First 1
                if (-not $exe) { throw 'draw.io.exe was not found inside the downloaded ZIP archive.' }
                $sourceRoot = $exe.Directory.FullName
                if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
                New-Item -ItemType Directory -Path (Split-Path $dest -Parent) -Force | Out-Null
                Copy-Item -LiteralPath $sourceRoot -Destination $dest -Recurse -Force
                $installedPath = Join-Path $dest 'draw.io.exe'
                $method = 'direct-zip'
            } elseif ($asset.Name -match '(?i)no-installer\.exe$') {
                $dest = if ($TargetDir) { $TargetDir } else { Join-Path $env:LOCALAPPDATA 'Programs/draw.io' }
                New-Item -ItemType Directory -Path $dest -Force | Out-Null
                $installedPath = Join-Path $dest 'draw.io.exe'
                Copy-Item -LiteralPath $file -Destination $installedPath -Force
                $method = 'direct-portable-exe'
            } else {
                $proc = Start-Process -FilePath $file -ArgumentList @('/S') -Wait -PassThru
                if ($proc.ExitCode -ne 0) {
                    throw "Installer exited with code $($proc.ExitCode). Retry with -Portable to install into user space without the installer."
                }
                $installedPath = Find-Drawio -ExtraDir $TargetDir
                $method = 'direct-installer'
            }
        } elseif ($IsMacOS) {
            $mountPoint = Join-Path $tempDir 'mnt'
            New-Item -ItemType Directory -Path $mountPoint -Force | Out-Null
            & hdiutil attach $file -mountpoint $mountPoint -nobrowse -quiet
            if ($LASTEXITCODE -ne 0) { throw "Failed to mount DMG (exit $LASTEXITCODE)." }
            try {
                $app = Join-Path $mountPoint 'draw.io.app'
                if (-not (Test-Path -LiteralPath $app)) { throw 'draw.io.app was not found in the DMG.' }
                $destRoot = if ($TargetDir) { $TargetDir } elseif (Test-Path -LiteralPath '/Applications') { '/Applications' } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Applications' }
                New-Item -ItemType Directory -Path $destRoot -Force | Out-Null
                $destApp = Join-Path $destRoot 'draw.io.app'
                if (Test-Path -LiteralPath $destApp) { Remove-Item -LiteralPath $destApp -Recurse -Force }
                Copy-Item -LiteralPath $app -Destination $destApp -Recurse -Force
                $installedPath = Join-Path $destApp 'Contents/MacOS/draw.io'
                $method = 'direct-dmg'
            } finally {
                & hdiutil detach $mountPoint -quiet | Out-Null
            }
        } else {
            $dest = if ($TargetDir) { $TargetDir } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) '.local/bin' }
            New-Item -ItemType Directory -Path $dest -Force | Out-Null
            $installedPath = Join-Path $dest 'drawio'
            Copy-Item -LiteralPath $file -Destination $installedPath -Force
            & chmod +x $installedPath
            if ($LASTEXITCODE -ne 0) { throw "Failed to mark $installedPath executable." }
            $method = 'direct-appimage'
        }

        if (-not $installedPath -or -not (Test-Path -LiteralPath $installedPath -PathType Leaf)) {
            throw 'draw.io installation finished, but the executable could not be located.'
        }

        return @{
            status    = 'installed'
            method    = $method
            version   = $asset.Tag
            path      = (Resolve-Path -LiteralPath $installedPath).Path
            sourceUrl = $asset.Url
            sha256    = $actualSha256
        }
    } finally {
        if (Test-Path -LiteralPath $tempDir) {
            Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    if ($DrawioPath -and -not (Test-Path -LiteralPath $DrawioPath -PathType Leaf)) {
        throw "draw.io not found at specified -DrawioPath: $DrawioPath"
    }
    $existing = if ($DrawioPath) {
        (Resolve-Path -LiteralPath $DrawioPath).Path
    } elseif ($InstallDir) {
        $targetExe = if ($IsWindows) { Join-Path $InstallDir 'draw.io.exe' } elseif ($IsMacOS) { Join-Path $InstallDir 'draw.io.app/Contents/MacOS/draw.io' } else { Join-Path $InstallDir 'drawio' }
        if (Test-Path -LiteralPath $targetExe -PathType Leaf) { (Resolve-Path -LiteralPath $targetExe).Path } else { $null }
    } else {
        Find-Drawio
    }
    if ($existing) {
        Write-Result @{
            status  = 'already_installed'
            method  = 'existing'
            version = (Get-DrawioVersion -Path $existing)
            path    = $existing
        }
        exit 0
    }

    if (-not $PreferDirect -and -not $Portable -and -not $Version) {
        if ($IsWindows -and (Get-Command winget -CommandType Application -ErrorAction SilentlyContinue)) {
            $exitCode = Invoke-PackageManager 'winget' @('install', '--id', 'JGraph.Draw', '--exact', '--source', 'winget', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity')
            if ($exitCode -eq 0) {
                $found = Find-Drawio -ExtraDir $InstallDir
                if ($found) {
                    Write-Result @{
                        status  = 'installed'
                        method  = 'winget'
                        version = (Get-DrawioVersion -Path $found)
                        path    = $found
                    }
                    exit 0
                }
            }
            if (-not $Json) { Write-Host "winget failed (exit $exitCode); falling back to GitHub Releases." }
        } elseif ($IsMacOS -and (Get-Command brew -CommandType Application -ErrorAction SilentlyContinue)) {
            $exitCode = Invoke-PackageManager 'brew' @('install', '--cask', 'drawio')
            if ($exitCode -eq 0) {
                $found = Find-Drawio -ExtraDir $InstallDir
                if ($found) {
                    Write-Result @{
                        status  = 'installed'
                        method  = 'homebrew'
                        version = (Get-DrawioVersion -Path $found)
                        path    = $found
                    }
                    exit 0
                }
            }
            if (-not $Json) { Write-Host "Homebrew failed (exit $exitCode); falling back to GitHub Releases." }
        }
    }

    $result = Install-DirectRelease -RequestedVersion $Version -TargetDir $InstallDir -UsePortable:$Portable
    Write-Result $result
    exit 0
} catch {
    if ($Json) {
        @{ status = 'error'; error = [string]$_ } | ConvertTo-Json -Depth 3 | Write-Output
    } else {
        [Console]::Error.WriteLine("ERROR: $_")
        [Console]::Error.WriteLine('Manual download: https://github.com/jgraph/drawio-desktop/releases')
    }
    exit 1
}
