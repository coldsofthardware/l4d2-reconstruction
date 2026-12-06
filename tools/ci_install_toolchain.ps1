# Downloads, hash-verifies, and silently installs Visual C++ 2010 Express
# (MSVC 10.0 / v100), the proven toolchain for the Windows reconstruction.
#
# Source: Internet Archive item `visual_studio_2010_express`, file
# `en_visual_studio_2010_vc_express_x86_dvd_75fbb2e1.iso`
# Size:   416,380,928 bytes
# SHA256: 75252dd4464c5e1f67886215262c6a401f0e5653a6880813f034acfd64f9a946
#
# The ISO is the archived copy of Microsoft's own freely redistributable
# Express edition. Silent install command proven on the reference worker:
#   setup.exe /q /full /norestart   (exit code 0)
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\ci_install_toolchain.ps1 [-CacheDir D:\tctools]
#
# The script is idempotent: if MSVC 10.0 cl.exe already exists it exits 0
# without downloading anything. ISO/mount cleanup always runs.

param(
    [string]$CacheDir = (Join-Path $env:TEMP 'vc2010-express'),
    # Escape hatch: set -NoDetectionSkip (or env P2_NO_DETECTION_SKIP=1) for a
    # genuine full install including the optional chained components.
    [switch]$NoDetectionSkip
)

if ($env:P2_NO_DETECTION_SKIP -eq '1') { $NoDetectionSkip = $true }

$ErrorActionPreference = 'Stop'

$isoUrl = 'https://archive.org/download/visual_studio_2010_express/en_visual_studio_2010_vc_express_x86_dvd_75fbb2e1.iso'
$isoSha256 = '75252DD4464C5E1F67886215262C6A401F0E5653A6880813F034ACFD64F9A946'
$isoSize = 416380928
$clPath = 'C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\bin\cl.exe'

if (Test-Path $clPath) {
    Write-Output "MSVC 10.0 already installed at $clPath - nothing to do."
    exit 0
}

New-Item -ItemType Directory -Force $CacheDir | Out-Null
$isoPath = Join-Path $CacheDir 'en_visual_studio_2010_vc_express_x86_dvd_75fbb2e1.iso'

try {
    if (!(Test-Path $isoPath)) {
        Write-Output "Downloading Visual C++ 2010 Express ISO ($isoSize bytes)..."
        # curl.exe is dramatically faster than Invoke-WebRequest for large
        # binary payloads and is in-box on Windows Server 2019+.
        & curl.exe --location --fail --silent --show-error --retry 3 --output $isoPath $isoUrl
        if ($LASTEXITCODE -ne 0) { throw "ISO download failed with curl exit code $LASTEXITCODE" }
    }
    $hash = (Get-FileHash $isoPath -Algorithm SHA256).Hash
    if ($hash -ne $isoSha256) {
        throw "ISO hash mismatch: expected $isoSha256, got $hash. Refusing to install."
    }
    Write-Output "ISO hash verified: $hash"

    Write-Output 'Mounting ISO...'
    $mounted = Mount-DiskImage -ImagePath $isoPath -PassThru
    $driveLetter = ($mounted | Get-Volume).DriveLetter
    if (!$driveLetter) { throw 'ISO mounted but no drive letter assigned.' }
    $setupExe = "${driveLetter}:\setup.exe"
    if (!(Test-Path $setupExe)) { throw "setup.exe not found at $setupExe" }

    if (!$NoDetectionSkip) {
        # CI-only build-toolchain optimization: pre-create the exact registry
        # detection keys for optional chained components that are irrelevant to
        # command-line compilation (SQL Server Express, Silverlight, Help
        # Viewer). The ISO baseline.dat documents these keys; the SQL Express
        # keyset mirrors the genuine install on the reference worker. The
        # chainer then treats them as already installed and skips them. They
        # are the largest install cost (SQL Express alone: EstInstallTime 540,
        # 109 MB payload) and the prime hang surface on modern Windows Server.
        # SQL Server Compact is deliberately left genuine. Keys are written in
        # both the 64-bit and Wow6432Node registry views because the chainer's
        # bitness is not guaranteed.
        Write-Output 'Writing detection keys to skip irrelevant optional components (SQL Express, Silverlight, Help)...'
        $hives = @('HKLM:\SOFTWARE', 'HKLM:\SOFTWARE\Wow6432Node')
        foreach ($hive in $hives) {
            # Silverlight 3.0 (baseline.dat gencomp36 FileRegVerCheck)
            $slv = Join-Path $hive 'Microsoft\Silverlight'
            New-Item -Path $slv -Force | Out-Null
            New-ItemProperty -Path $slv -Name 'Version' -Value '3.0.40818.0' -PropertyType String -Force | Out-Null
            # Help Viewer 1.0 x86/x64 (baseline.dat gencomp49/89 FileRegVerCheck)
            $hlp = Join-Path $hive 'Microsoft\Help\v1.0\Setup\1033'
            New-Item -Path $hlp -Force | Out-Null
            New-ItemProperty -Path $hlp -Name 'Version' -Value '1.0.30319' -PropertyType String -Force | Out-Null
            # SQL Server 2008 Express (baseline.dat RegSSEVersion; keys mirror
            # the genuine reference-worker install, Version/PatchLevel 10.1.2531.0)
            $sqlBase = Join-Path $hive 'Microsoft\Microsoft SQL Server'
            $instNames = Join-Path $sqlBase 'Instance Names\SQL'
            New-Item -Path $instNames -Force | Out-Null
            New-ItemProperty -Path $instNames -Name 'SQLEXPRESS' -Value 'MSSQL10.SQLEXPRESS' -PropertyType String -Force | Out-Null
            $sqlSetup = Join-Path $sqlBase 'MSSQL10.SQLEXPRESS\Setup'
            New-Item -Path $sqlSetup -Force | Out-Null
            New-ItemProperty -Path $sqlSetup -Name 'Version' -Value '10.1.2531.0' -PropertyType String -Force | Out-Null
            New-ItemProperty -Path $sqlSetup -Name 'PatchLevel' -Value '10.1.2531.0' -PropertyType String -Force | Out-Null
            New-ItemProperty -Path $sqlSetup -Name 'Edition' -Value 'Express Edition' -PropertyType String -Force | Out-Null
        }
    } else {
        Write-Output 'Detection-skip disabled: performing genuine full install of all optional components.'
    }

    # Program Compatibility Assistant evidence from the first Blacksmith run:
    # setup.exe ran 68 minutes without output and runner cleanup terminated
    # three orphan pcaui processes. PCA blocks legacy installers on invisible
    # compatibility prompts in session 0. Disable it for the ephemeral CI
    # install; no restore needed on a throwaway runner.
    Write-Output 'Disabling Program Compatibility Assistant for the install...'
    $pcaKey = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\AppCompat'
    New-Item -Path $pcaKey -Force | Out-Null
    New-ItemProperty -Path $pcaKey -Name 'DisablePCA' -Value 1 -PropertyType DWord -Force | Out-Null
    Stop-Service -Name PcaSvc -Force -ErrorAction SilentlyContinue
    Set-Service -Name PcaSvc -StartupType Disabled -ErrorAction SilentlyContinue

    Write-Output "Running silent install: $setupExe /q /full /norestart"
    $proc = Start-Process -FilePath $setupExe -ArgumentList '/q', '/full', '/norestart' -Wait -PassThru
    Write-Output "setup.exe exit code: $($proc.ExitCode)"
    if ($proc.ExitCode -ne 0 -and $proc.ExitCode -ne 3010) {
        throw "Silent install failed with exit code $($proc.ExitCode)"
    }

    Dismount-DiskImage -ImagePath $isoPath | Out-Null
    Write-Output 'ISO dismounted.'

    if (!(Test-Path $clPath)) {
        throw "Install reported success but $clPath is missing."
    }
    $clVersion = (& $clPath 2>&1 | Select-Object -First 1)
    Write-Output "MSVC 10.0 installed: $clVersion"
    exit 0
} finally {
    # Belt-and-braces cleanup: never leave the ISO mounted or multi-hundred-MB
    # payloads behind on an ephemeral runner.
    try { Dismount-DiskImage -ImagePath $isoPath -ErrorAction SilentlyContinue | Out-Null } catch {}
}
