param(
    [Parameter(Mandatory=$true)]
    [string]$SourceRoot,

    [ValidateSet('2013', '2012', '2010', '2005')]
    [string]$VisualStudioVersion = '2010',

    [string]$GroupName = 'game',
    [string]$SolutionName = 'game',
    [string[]]$ProjectName = @()
)

$ErrorActionPreference = 'Stop'

$SourceRoot = (Resolve-Path $SourceRoot).Path
$vpcExe = Join-Path $SourceRoot 'devtools\bin\vpc.exe'
if (!(Test-Path $vpcExe)) {
    throw "VPC executable not found: $vpcExe"
}

# VC++ 2010 Express writes its project-type GUID under VCExpress\10.0 rather than
# VisualStudio\10.0; vpc.exe checks Software\Microsoft\VisualStudio\10.0\Projects
# for DefaultProjectExtension when writing .sln files.
foreach ($hive in @('HKLM:\SOFTWARE\Wow6432Node', 'HKLM:\SOFTWARE', 'HKCU:\SOFTWARE')) {
    $projKey = Join-Path $hive 'Microsoft\VisualStudio\10.0\Projects\{8BC9CEB8-8B4A-11D0-8D11-00A0C91BC942}'
    try {
        if (!(Test-Path $projKey)) {
            New-Item -Path $projKey -Force | Out-Null
        }
        New-ItemProperty -Path $projKey -Name 'DefaultProjectExtension' -Value 'vcproj' -PropertyType String -Force | Out-Null
    } catch {}
}

Push-Location $SourceRoot
try {
    $env:VALVE_NO_AUTO_P4 = '1'
    $vpcArgs = @("/$VisualStudioVersion", '/left4dead2', '/f', '/mksln', $SolutionName)
    if ($GroupName) {
        $vpcArgs += "+$GroupName"
    }
    foreach ($proj in $ProjectName) {
        $vpcArgs += "+$proj"
    }
    if ($ProjectName.Count -eq 0 -and $GroupName -eq 'game') {
        $vpcArgs += @(
            '+vaudio_speex', '+valve_avi', '+matchmakingbase_ds', '+matchmaking_ds',
            '-blobulator', '-chromehtml', '-engine_xlsp',
            '-simdtest', '-stdshader_dx6', '-stdshader_dx7', '-stdshader_dx8',
            '-togl'
        )
    }
    & $vpcExe @vpcArgs
    if ($LASTEXITCODE -ne 0) {
        throw "vpc.exe exited with code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

$solutionPath = Join-Path $SourceRoot "$SolutionName.sln"
if (!(Test-Path $solutionPath)) {
    throw "VPC reported success but did not create $solutionPath"
}

$toolset = @{
    '2013' = 'v120'
    '2012' = 'v110'
    '2010' = 'v100'
    '2005' = 'v80'
}[$VisualStudioVersion]

$stamped = 0
$resourceInclude = Join-Path $SourceRoot 'public'
foreach ($project in Get-ChildItem -Path $SourceRoot -Recurse -Filter '*.vcxproj' -File) {
    $text = [System.IO.File]::ReadAllText($project.FullName)
    $updated = $text
    if ($updated -notmatch '<PlatformToolset>') {
        $updated = $updated -replace '<ConfigurationType>', "<PlatformToolset>$toolset</PlatformToolset>`r`n    <ConfigurationType>"
    }
    if ($updated -match '<ResourceCompile>' -and $updated -notmatch [regex]::Escape($resourceInclude)) {
        $updated = $updated -replace '<ResourceCompile>', "<ResourceCompile>`r`n      <AdditionalIncludeDirectories>$resourceInclude;%(AdditionalIncludeDirectories)</AdditionalIncludeDirectories>"
    }
    if ($updated -ne $text) {
        [System.IO.File]::WriteAllText($project.FullName, $updated)
        $stamped++
    }
}

$solutionText = [System.IO.File]::ReadAllText($solutionPath)
if ($solutionText -notmatch '(?m)^Global\r?$') {
    $builder = New-Object System.Text.StringBuilder
    [void]$builder.AppendLine('Global')
    [void]$builder.AppendLine("`tGlobalSection(SolutionConfigurationPlatforms) = preSolution")
    [void]$builder.AppendLine("`t`tDebug|Win32 = Debug|Win32")
    [void]$builder.AppendLine("`t`tRelease|Win32 = Release|Win32")
    [void]$builder.AppendLine("`tEndGlobalSection")
    [void]$builder.AppendLine("`tGlobalSection(ProjectConfigurationPlatforms) = postSolution")
    foreach ($match in [regex]::Matches($solutionText, '(?m)^Project\("\{[^}]+\}"\) = "[^"]+", "[^"]+", "(\{[^}]+\})"')) {
        $guid = $match.Groups[1].Value
        foreach ($configuration in @('Debug|Win32', 'Release|Win32')) {
            [void]$builder.AppendLine("`t`t$guid.$configuration.ActiveCfg = $configuration")
            [void]$builder.AppendLine("`t`t$guid.$configuration.Build.0 = $configuration")
        }
    }
    [void]$builder.AppendLine("`tEndGlobalSection")
    [void]$builder.AppendLine("`tGlobalSection(SolutionProperties) = preSolution")
    [void]$builder.AppendLine("`t`tHideSolutionNode = FALSE")
    [void]$builder.AppendLine("`tEndGlobalSection")
    [void]$builder.AppendLine('EndGlobal')
    [System.IO.File]::AppendAllText($solutionPath, $builder.ToString())
}

$runtimeRoot = Join-Path (Split-Path $SourceRoot -Parent) 'game'
foreach ($relativeOutputDir in @('bin', 'left4dead2\bin', 'left4dead2\bin\gc')) {
    New-Item -ItemType Directory -Force (Join-Path $runtimeRoot $relativeOutputDir) | Out-Null
}

Write-Host "Generated $solutionPath (stamped $stamped project(s) with PlatformToolset $toolset)"
