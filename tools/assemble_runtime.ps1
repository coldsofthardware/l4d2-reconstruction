param(
    [string]$SteamCmdDir = '',
    [string]$RuntimeDir = '',
    [string]$BuildRuntimeDir = '',
    [string]$InventoryPath = ''
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (!$SteamCmdDir) { $SteamCmdDir = Join-Path $repoRoot 'steamcmd' }
if (!$RuntimeDir) { $RuntimeDir = Join-Path $repoRoot 'runtime' }
if (!$BuildRuntimeDir) { $BuildRuntimeDir = Join-Path (Split-Path $repoRoot -Parent) 'game' }
if (!$InventoryPath) { $InventoryPath = Join-Path $repoRoot 'runtime-provenance.csv' }

function Copy-Tree {
    param([string]$Source, [string]$Destination)
    & robocopy.exe $Source $Destination /E /NFL /NDL /NJH /NJS /NC /NS | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy failed copying $Source to $Destination with code $LASTEXITCODE"
    }
}

function Get-Sha256OrEmpty {
    param([string]$Path)
    if (Test-Path $Path) {
        return (Get-FileHash -Algorithm SHA256 $Path).Hash.ToLowerInvariant()
    }
    return ''
}

$SteamCmdDir = (Resolve-Path $SteamCmdDir).Path
$depot551 = Join-Path $SteamCmdDir 'steamapps\content\app_550\depot_551'
$depot552 = Join-Path $SteamCmdDir 'steamapps\content\app_550\depot_552'
foreach ($required in @($depot551, $depot552, $BuildRuntimeDir)) {
    if (!(Test-Path $required)) {
        throw "Required input directory missing: $required"
    }
}

$markerPath = Join-Path $RuntimeDir '.l4d2-reconstruction-runtime'
if (Test-Path $RuntimeDir) {
    if (!(Test-Path $markerPath)) {
        throw "Refusing to replace unmarked runtime directory: $RuntimeDir"
    }
    Remove-Item $RuntimeDir -Recurse -Force
}
New-Item -ItemType Directory -Force $RuntimeDir | Out-Null
New-Item -ItemType File -Force $markerPath | Out-Null

# Depot 551 is shared content/VPKs; Depot 552 supplies Windows support binaries
# (e.g., mss32.dll, binkw32.dll, valve_avi.dll, vaudio_miles.dll).
Copy-Tree $depot551 $RuntimeDir
Copy-Tree $depot552 $RuntimeDir

$BuildRuntimeDir = (Resolve-Path $BuildRuntimeDir).Path
$RuntimeDir = (Resolve-Path $RuntimeDir).Path
$localFiles = @{}
foreach ($file in Get-ChildItem $BuildRuntimeDir -Recurse -File | Where-Object { $_.Extension -in '.exe', '.dll' }) {
    $relative = $file.FullName.Substring($BuildRuntimeDir.Length + 1)
    $destination = Join-Path $RuntimeDir $relative
    New-Item -ItemType Directory -Force (Split-Path $destination -Parent) | Out-Null
    Copy-Item $file.FullName $destination -Force
    $localFiles[$relative.Replace('/', '\')] = $true
}

# Write steam_appid.txt for standalone launch without Steam client
Set-Content -Path (Join-Path $RuntimeDir 'steam_appid.txt') -Value '550' -Encoding ASCII

$rows = New-Object System.Collections.Generic.List[object]
foreach ($file in Get-ChildItem $RuntimeDir -Recurse -File | Where-Object { $_.Extension -in '.exe', '.dll' } | Sort-Object FullName) {
    $relative = $file.FullName.Substring($RuntimeDir.Length + 1)
    $normalized = $relative.Replace('/', '\')
    $finalHash = (Get-FileHash -Algorithm SHA256 $file.FullName).Hash.ToLowerInvariant()
    $provenance = 'unknown'
    if ($localFiles.ContainsKey($normalized) -and $finalHash -eq (Get-Sha256OrEmpty (Join-Path $BuildRuntimeDir $relative))) {
        $provenance = 'local-build'
    }
    elseif ($finalHash -eq (Get-Sha256OrEmpty (Join-Path $depot552 $relative))) {
        $provenance = 'depot-552'
    }
    elseif ($finalHash -eq (Get-Sha256OrEmpty (Join-Path $depot551 $relative))) {
        $provenance = 'depot-551'
    }

    $rows.Add([pscustomobject]@{
        RelativePath = $normalized
        Provenance = $provenance
        SizeBytes = $file.Length
        Sha256 = $finalHash
    })
}

$rows | Export-Csv -NoTypeInformation -Encoding UTF8 $InventoryPath
$counts = $rows | Group-Object Provenance | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Count)" }
Write-Output "Assembled runtime at $RuntimeDir"
Write-Output "Wrote provenance inventory to $InventoryPath"
Write-Output "DLL/EXE provenance: $($counts -join ', ')"
$global:LASTEXITCODE = 0
