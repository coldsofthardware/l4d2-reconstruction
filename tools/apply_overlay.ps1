param(
    [Parameter(Mandatory=$true)]
    [string]$SourceRoot,

    [string]$OverlayRoot
)

$ErrorActionPreference = 'Stop'

if (!$OverlayRoot) {
    $OverlayRoot = Join-Path $PSScriptRoot '..\overlay'
}

$SourceRoot = (Resolve-Path $SourceRoot).Path
$OverlayRoot = (Resolve-Path $OverlayRoot).Path

if (!(Test-Path (Join-Path $SourceRoot 'vpc_scripts\projects.vgc'))) {
    throw "SourceRoot does not look like the Left 4 Dead 2 source tree: $SourceRoot"
}

$manifestPath = Join-Path $OverlayRoot 'MANIFEST.txt'
if (Test-Path $manifestPath) {
    $missing = @()
    foreach ($entry in Get-Content $manifestPath | Where-Object { $_ -match '\S' }) {
        $relativeEntry = $entry -replace '^overlay[\\/]', ''
        if (!(Test-Path (Join-Path $OverlayRoot $relativeEntry))) {
            $missing += $entry
        }
    }
    if ($missing.Count -ne 0) {
        throw "Overlay manifest lists $($missing.Count) missing file(s); first missing entry: $($missing[0])"
    }
}

$files = Get-ChildItem -Path $OverlayRoot -Recurse -File | Where-Object { $_.Name -ne 'MANIFEST.txt' }
$copied = 0

foreach ($file in $files) {
    $relative = $file.FullName.Substring($OverlayRoot.Length).TrimStart('\', '/')
    $destination = Join-Path $SourceRoot $relative
    $destinationDir = Split-Path $destination -Parent
    if (!(Test-Path $destinationDir)) {
        New-Item -ItemType Directory -Force -Path $destinationDir | Out-Null
    }
    Copy-Item -Force -Path $file.FullName -Destination $destination
    $copied++
}

Write-Host "Applied $copied Windows overlay files to $SourceRoot"
