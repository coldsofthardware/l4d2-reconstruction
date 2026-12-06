param(
    [Parameter(Mandatory=$true)]
    [string]$SourceRoot,

    [string]$Configuration = 'Release',
    [string]$Platform = 'Win32',
    [string]$SolutionName = 'game',
    [switch]$SkipSteamReplacement
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$SourceRoot = (Resolve-Path $SourceRoot).Path
$solutionPath = Join-Path $SourceRoot "$SolutionName.sln"
if (!(Test-Path $solutionPath)) {
    throw "Solution not found: $solutionPath. Run tools\generate_projects.ps1 first."
}

$msbuild = 'C:\Windows\Microsoft.NET\Framework\v4.0.30319\MSBuild.exe'
if (!(Test-Path $msbuild)) {
    throw "MSBuild 4.0 not found at $msbuild"
}

$logDir = Join-Path $SourceRoot 'build-logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$logFile = Join-Path $logDir "$SolutionName.log"

$env:VALVE_NO_AUTO_P4 = '1'
& $msbuild $solutionPath /t:Build "/p:Configuration=$Configuration" "/p:Platform=$Platform" /m /v:m /fileLogger "/flp:logfile=$logFile;errorsonly"
if ($LASTEXITCODE -ne 0) {
    throw "MSBuild failed with exit code $LASTEXITCODE (see $logFile)"
}

if (!$SkipSteamReplacement) {
    $outBinDir = Join-Path (Join-Path (Split-Path $SourceRoot -Parent) 'game') 'bin'
    & (Join-Path $repoRoot 'replacements\steam\build.ps1') -SourceRoot $SourceRoot -OutDir $outBinDir
}

Write-Output "Build succeeded: $solutionPath ($Configuration|$Platform)"
