param(
    [string]$SourceRoot = 'C:\Users\Administrator\repos\left-4-dead-2',
    [string]$OutDir = "$env:TEMP\l4d2-win-repl-out"
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$vcvars = 'C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\vcvars32.bat'
if (!(Test-Path $vcvars)) {
    throw "VC++ 2010 vcvars32.bat not found at $vcvars"
}

$buildDir = Join-Path $env:TEMP 'l4d2-win-repl-build'
New-Item -ItemType Directory -Force $buildDir | Out-Null
New-Item -ItemType Directory -Force $OutDir | Out-Null

# Fetch pinned upstream dr_mp3.h (Public Domain / MIT-0, mackron/dr_libs)
$drMp3Path = Join-Path $buildDir 'dr_mp3.h'
$drMp3Commit = 'dfbebc36e7a17a0f9511798c1bd77d96f0e74413'
$drMp3Url = "https://raw.githubusercontent.com/mackron/dr_libs/$drMp3Commit/dr_mp3.h"
$drMp3ExpectedSha = 'bd539c0cafee96a73b6075607aa3caae375ca1eda7eeb8479b87b33b16212570'

if (!(Test-Path $drMp3Path)) {
    Write-Output "Downloading dr_mp3.h ($drMp3Commit)..."
    Invoke-WebRequest -Uri $drMp3Url -OutFile $drMp3Path
}
$actualSha = (Get-FileHash -Algorithm SHA256 $drMp3Path).Hash.ToLowerInvariant()
if ($actualSha -ne $drMp3ExpectedSha) {
    throw "dr_mp3.h SHA-256 mismatch: got $actualSha, expected $drMp3ExpectedSha"
}

$pubInc = Join-Path $SourceRoot 'public'
$pubTier1 = Join-Path $pubInc 'tier1'

# 1. Build unicode.dll (VENGINEUNICODE001)
$uniCpp = Join-Path $scriptDir 'unicode_win32.cpp'
$uniObj = Join-Path $buildDir 'unicode_win32.obj'
$uniDll = Join-Path $OutDir 'unicode.dll'

$cmdUni = "`"$vcvars`" >nul 2>&1 && cl /nologo /O2 /MT /W3 /EHsc /I`"$pubInc`" /I`"$pubTier1`" /c /Fo`"$uniObj`" `"$uniCpp`" && link /nologo /DLL /OUT:`"$uniDll`" `"$uniObj`" user32.lib"
cmd /c $cmdUni
if ($LASTEXITCODE -ne 0) { throw "unicode.dll build failed ($LASTEXITCODE)" }

# 2. Build vaudio_miles.dll (VAudio002 / dr_mp3)
$vaCpp = Join-Path $scriptDir 'vaudio_miles_drmp3.cpp'
$vaObj = Join-Path $buildDir 'vaudio_miles_drmp3.obj'
$vaDll = Join-Path $OutDir 'vaudio_miles.dll'

$cmdVa = "`"$vcvars`" >nul 2>&1 && cl /nologo /O2 /MT /W3 /EHsc /D_CRT_SECURE_NO_WARNINGS /I`"$buildDir`" /I`"$pubInc`" /I`"$pubTier1`" /c /Fo`"$vaObj`" `"$vaCpp`" && link /nologo /DLL /OUT:`"$vaDll`" `"$vaObj`""
cmd /c $cmdVa
if ($LASTEXITCODE -ne 0) { throw "vaudio_miles.dll build failed ($LASTEXITCODE)" }

foreach ($f in @($uniDll, $vaDll)) {
    $h = (Get-FileHash -Algorithm SHA256 $f).Hash.ToLowerInvariant()
    $sz = (Get-Item $f).Length
    Write-Output "Built: $f ($sz B, sha256=$h)"
}
