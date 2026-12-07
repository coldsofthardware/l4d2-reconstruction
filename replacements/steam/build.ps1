param(
    [string]$SourceRoot = 'C:\Users\Administrator\repos\left-4-dead-2',
    [string]$OutDir = 'C:\Users\Administrator\repos\game\bin'
)

$ErrorActionPreference = 'Stop'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$vcvars = 'C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\vcvars32.bat'
if (!(Test-Path $vcvars)) {
    throw "VC++ 2010 vcvars32.bat not found at $vcvars"
}

New-Item -ItemType Directory -Force $OutDir | Out-Null
$objDir = Join-Path $scriptDir 'build'
New-Item -ItemType Directory -Force $objDir | Out-Null

$cpp = Join-Path $scriptDir 'steam_api_l4d2.cpp'
$def = Join-Path $scriptDir 'steam_api.def'
$obj = Join-Path $objDir 'steam_api_l4d2.obj'
$dll = Join-Path $OutDir 'steam_api.dll'
$pubInc = Join-Path $SourceRoot 'public'

$cmd = "`"$vcvars`" >nul 2>&1 && cl /nologo /O2 /MT /W3 /EHsc /I`"$pubInc`" /c /Fo`"$obj`" `"$cpp`" && link /nologo /DLL /OUT:`"$dll`" /DEF:`"$def`" `"$obj`" ws2_32.lib"
cmd /c $cmd
if ($LASTEXITCODE -ne 0) {
    throw "steam_api.dll build failed with exit code $LASTEXITCODE"
}

Write-Output "Built offline replacement: $dll"
