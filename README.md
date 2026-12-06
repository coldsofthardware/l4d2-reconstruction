# Left 4 Dead 2 Reconstruction (Windows)

Overlay, build tooling, and offline Steamworks replacement for rebuilding Left 4 Dead 2 (Windows x86, MSVC 10.0 / `v100`) from the archival source tree, modeled on [`coldsofthardware/portal2-reconstruction`](https://github.com/coldsofthardware/portal2-reconstruction).

Proprietary Valve source files, game assets, Steam depots, and retail binaries are **not** included in this repository.

## What Builds

59/59 `Release|Win32` projects in `game.sln` plus the offline `steam_api.dll` replacement (30 locally built binaries in the hybrid runtime, verified in-game on `c1m1_hotel`):

- **Executables:** `left4dead2.exe`, `srcds.exe`
- **Engine & Core:** `tier0.dll` (exports zeroed `g_Telemetry` for retail support DLLs), `vstdlib.dll`, `launcher.dll`, `engine.dll`, `dedicated.dll`, `filesystem_stdio.dll`, `datacache.dll`, `inputsystem.dll`, `soundemittersystem.dll`, `scenefilecache.dll`, `bsppack.dll`, `vscript.dll`
- **Renderer & UI:** `materialsystem.dll`, `shaderapidx9.dll`, `stdshader_dx9.dll`, `stdshader_dbg.dll`, `studiorender.dll`, `vgui2.dll` (includes `ILocalize`), `vguimatsurface.dll`, `gameui.dll`, `valve_avi.dll` (`VAvi001`/`VBik001` replacement)
- **Physics & Audio:** `vphysics.dll` (built from open-source IVP + Havana overlay), `vaudio_speex.dll`
- **Game Modules:** `left4dead2/bin/client.dll` (CEG DRM stripped), `left4dead2/bin/server.dll`, `left4dead2/bin/matchmaking.dll`, `left4dead2/bin/gc.dll`
- **Offline Replacement:** `bin/steam_api.dll` (17 compiler-verified 2013 Steamworks interfaces for AppID `550`, 60 C exports including `SteamInternal_*`)

## Prerequisites

- **Visual C++ 2010 Express (`v100`)**: install via `tools\ci_install_toolchain.ps1`
- **Python 3** (for fetching required Windows `.lib` LFS objects)
- **A legal copy of Left 4 Dead 2 (AppID `550`)** on Steam for game assets and retail support DLLs (`mss32.dll`, `binkw32.dll`, `valve_avi.dll`, `vaudio_miles.dll`)

## Quick Start

1. Clone the archival source tree with LFS smudge disabled and fetch only the required Windows `.lib` files:

```powershell
$env:GIT_LFS_SKIP_SMUDGE = '1'
git clone https://github.com/3kh0/left-4-dead-2 C:\repos\left-4-dead-2
python tools\fetch_win32_lfs_libs.py C:\repos\left-4-dead-2
```

2. Apply the Windows reconstruction overlay, generate `game.sln`, and build `Release|Win32` + offline `steam_api.dll`:

```powershell
powershell -ExecutionPolicy Bypass -File tools\apply_overlay.ps1 -SourceRoot C:\repos\left-4-dead-2
powershell -ExecutionPolicy Bypass -File tools\generate_projects.ps1 -SourceRoot C:\repos\left-4-dead-2
powershell -ExecutionPolicy Bypass -File tools\build_projects.ps1 -SourceRoot C:\repos\left-4-dead-2
```

3. Download your owned Left 4 Dead 2 depots (`551` + `552`) and assemble the hybrid runtime:

```powershell
powershell -ExecutionPolicy Bypass -File tools\download_depots.ps1 -SteamUserName <your-steam-username>
powershell -ExecutionPolicy Bypass -File tools\assemble_runtime.ps1
```

4. Launch `runtime\left4dead2.exe -novid -console`.
