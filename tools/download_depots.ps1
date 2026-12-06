param(
    [Parameter(Mandatory=$true)]
    [string]$SteamUserName,

    [string]$SteamCmdDir = (Join-Path (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)) 'steamcmd')
)

$ErrorActionPreference = 'Stop'

$steamCmdExe = Join-Path $SteamCmdDir 'steamcmd.exe'
if (!(Test-Path $steamCmdExe)) {
    New-Item -ItemType Directory -Force -Path $SteamCmdDir | Out-Null
    $zipPath = Join-Path $SteamCmdDir 'steamcmd.zip'
    Invoke-WebRequest -Uri 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip' -OutFile $zipPath
    Expand-Archive -Force -Path $zipPath -DestinationPath $SteamCmdDir
    Remove-Item $zipPath
}

$steamCmdExe = (Resolve-Path $steamCmdExe).Path

# SteamCMD may prompt for the password or Steam Guard on first use. That prompt
# must be answered interactively; do not put credentials in this script or in
# command-line arguments.
# AppID 550 (Left 4 Dead 2):
#   Depot 551 (6414216332926769076): shared game content / VPKs
#   Depot 552 (2832412114477253308): Windows runtime assets & support DLLs
$steamCmdArgs = @(
    '+@sSteamCmdForcePlatformType', 'windows',
    '+login', $SteamUserName,
    '+download_depot', '550', '551', '6414216332926769076',
    '+download_depot', '550', '552', '2832412114477253308',
    '+quit'
)

& $steamCmdExe @steamCmdArgs
if ($LASTEXITCODE -ne 0) {
    throw "steamcmd exited with code $LASTEXITCODE"
}

$contentRoot = Join-Path $SteamCmdDir 'steamapps\content'
Write-Output "Depot download complete. Expected content roots:"
Write-Output "  $(Join-Path $contentRoot 'app_550\depot_551')"
Write-Output "  $(Join-Path $contentRoot 'app_550\depot_552')"
