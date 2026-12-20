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
