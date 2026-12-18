[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[A-Z][A-Za-z0-9_]*(\.[A-Z][A-Za-z0-9_]*)*$')]
    [string]$Name,
    [string]$Destination = (Get-Location).Path,
    [ValidateSet('x64','x86','ARM64')]
    [string]$Platform = 'x64'
)

$ErrorActionPreference = 'Stop'
if ($Name -cnotmatch '^[A-Z][A-Za-z0-9_]*(\.[A-Z][A-Za-z0-9_]*)*\z' -or
    $Name -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
    throw 'Use a PascalCase project name such as MyApp or Company.MyApp.'
}

$template = Join-Path $PSScriptRoot '..\assets\WinUI3Template'
$target = Join-Path (Get-Item -LiteralPath $Destination).FullName $Name
$null = New-Item -ItemType Directory -Path $target
$encoding = [Text.UTF8Encoding]::new($false)
$platformName = if ($Platform -eq 'ARM64') { 'ARM64' } else { $Platform.ToLowerInvariant() }

foreach ($file in 'App.xaml','App.xaml.cs','MainWindow.xaml','MainWindow.xaml.cs','app.manifest','WinUI3Template.csproj') {
    $source = Join-Path $template $file
    $output = Join-Path $target ($file.Replace('WinUI3Template', $Name))
    $text = [IO.File]::ReadAllText($source).Replace('WinUI3Template', $Name)
    if ($file.EndsWith('.csproj')) {
        $text = $text.Replace('>x64</Platform>', ">$platformName</Platform>")
    }
    [IO.File]::WriteAllText($output, $text, $encoding)
}

$null = New-Item -ItemType Directory -Path (Join-Path $target 'Assets')
Copy-Item -LiteralPath (Join-Path $template 'Assets\AppIcon.ico') -Destination (Join-Path $target 'Assets')
Join-Path $target "$Name.csproj"
