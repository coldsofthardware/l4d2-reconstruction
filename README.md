# Left 4 Dead 2 Reconstruction (Windows)

Overlay, build tooling, open-source physics port, and offline Steamworks replacement for building and running **Left 4 Dead 2** on Windows (`Release|Win32`, Visual C++ 2010 / `v100`) from the `3kh0/left-4-dead-2` source tree + legally owned Steam depots (`551` + `552`).

Modeled on [`coldsofthardware/portal2-reconstruction`](https://github.com/coldsofthardware/portal2-reconstruction). This repository contains **zero** proprietary Valve assets, VPKs, depot binaries, or credentials.

## Screenshots

Native 1280×720 D3D9 captures from the reconstructed Windows runtime (running without `-insecure` via the offline `steam_api.dll` auth handshake):

| Main Menu | Dead Center (`c1m1_hotel`) | The Parish (`c5m1_waterfront`) |
|---|---|---|
| ![Main Menu](docs/screenshots/main_menu.jpg) | ![Dead Center c1m1_hotel](docs/screenshots/c1m1_hotel.jpg) | ![The Parish c5m1_waterfront](docs/screenshots/c5m1_waterfront.jpg) |

## What Builds

**61/61 `Release|Win32` projects** in `game.sln` plus the offline `steam_api.dll` replacement (**31 locally built binaries** in the hybrid runtime):

- **Executables:** `left4dead2.exe`, `srcds.exe`
- **Engine & Core:** `tier0.dll` (exports zeroed `g_Telemetry` for retail support DLLs), `vstdlib.dll`, `launcher.dll`, `engine.dll`, `dedicated.dll`, `filesystem_stdio.dll`, `datacache.dll`, `inputsystem.dll`, `soundemittersystem.dll`, `scenefilecache.dll`, `bsppack.dll`, `vscript.dll`
- **Renderer & UI:** `materialsystem.dll`, `shaderapidx9.dll`, `stdshader_dx9.dll`, `stdshader_dbg.dll`, `studiorender.dll`, `vgui2.dll` (includes `ILocalize`), `vguimatsurface.dll`, `gameui.dll` (skips incompatible 2020 retail `serverbrowser.dll` and suppresses standalone `-insecure` startup modal), `valve_avi.dll` (`VAvi001`/`VBik001` replacement)
- **Physics & Audio:** `vphysics.dll` (built from open-source IVP + Havana overlay ported to L4D2's ABI), `vaudio_speex.dll`
- **Game Modules:** `left4dead2/bin/client.dll` (CEG DRM stripped), `left4dead2/bin/server.dll`, `left4dead2/bin/matchmaking.dll`, `left4dead2/bin/matchmaking_ds.dll`, `left4dead2/bin/gc.dll`
- **Offline Steamworks Replacement:** `bin/steam_api.dll` — 17 compiler-verified 2013 Steamworks interfaces for AppID `550`, 60 C exports including `SteamInternal_*`, real client/gameserver callback dispatch, offline auth ticket handshake, `ISteamNetworking005` legacy socket handles, and optional `L4D2_STEAM_TRACE` runtime call logging. See [`docs/STEAM_SURFACE.md`](docs/STEAM_SURFACE.md) for the full traced surface inventory.

## Verified Runtime Matrix

| Target | Command | Status |
|---|---|---|
| Main Menu | `left4dead2.exe -windowed -w 1280 -h 720 -novid +mat_queue_mode 0` | Clean 1280×720 menu, zero startup popups |
| Dead Center | `left4dead2.exe ... +map c1m1_hotel` (no `-insecure`) | Full auth, spawn, helicopter intro & live 3D gameplay |
| Dark Carnival | `left4dead2.exe ... +map c2m1_highway` (no `-insecure`) | Full auth, spawn & live server session |
| The Parish | `left4dead2.exe ... +map c5m1_waterfront` (no `-insecure`) | Full auth, spawn & live 3D gameplay |
| Dedicated Server | `srcds.exe -console -game left4dead2 -port 27016 +maxplayers 4 +map c1m1_hotel` | Boots cleanly, loads `server.dll` + `matchmaking_ds.dll`, stays up |

## Repository Layout

- `overlay/` — Minimal patches applied on top of `3kh0/left-4-dead-2` (CEG removal, `vphysics`/IVP port, `valve_avi` replacement, `tier0` telemetry compat export, `gameui` loader/modal hardening, VC++ 2010 project/header fixes)
- `replacements/steam/` — Header-driven offline `steam_api.dll` generator (`gen_steam_api.py`), generated source (`steam_api_l4d2.cpp`), export `.def`, and VC++ 2010 build script (`build.ps1`)
- `tools/` — PowerShell & Python automation (`fetch_win32_lfs_libs.py`, `apply_overlay.ps1`, `generate_projects.ps1`, `build_projects.ps1`, `download_depots.ps1`, `assemble_runtime.ps1`)
- `docs/` — Runtime Steam surface inventory (`STEAM_SURFACE.md`) and native 1280×720 screenshots (`screenshots/`)

## Prerequisites

- Windows x64 with **Visual C++ 2010 (`v100`)** toolchain (`C:\Program Files (x86)\Microsoft Visual Studio 10.0\VC\`) and .NET 4.0 MSBuild (`C:\Windows\Microsoft.NET\Framework\v4.0.30319\MSBuild.exe`)
- Python 3 (for fetching required Win32 LFS `.lib` files and regenerating `steam_api_l4d2.cpp`)
- A Steam account that owns **Left 4 Dead 2** (AppID `550`) to download depots `551` (shared content) and `552` (Windows support binaries) via SteamCMD

## Quick Start

1. **Clone the upstream source tree (skipping LFS smudge):**
   ```powershell
   $env:GIT_LFS_SKIP_SMUDGE = "1"
   git clone --depth 1 https://github.com/3kh0/left-4-dead-2.git C:\Users\Administrator\repos\left-4-dead-2
   ```

2. **Fetch required Win32 `.lib` files and protobuf 2.3.0:**
   ```powershell
   python tools\fetch_win32_lfs_libs.py C:\Users\Administrator\repos\left-4-dead-2
   ```

3. **Apply the reconstruction overlay:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\apply_overlay.ps1 -SourceRoot C:\Users\Administrator\repos\left-4-dead-2
   ```

4. **Generate Visual Studio 2010 (`v100`) projects:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\generate_projects.ps1 -SourceRoot C:\Users\Administrator\repos\left-4-dead-2
   ```

5. **Build `game.sln` (`Release|Win32`) and offline `steam_api.dll`:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\build_projects.ps1 -SourceRoot C:\Users\Administrator\repos\left-4-dead-2
   ```

6. **Download legally owned L4D2 depots (`551` + `552`) via SteamCMD:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\download_depots.ps1 -SteamUsername <your_steam_user>
   ```

7. **Assemble the hybrid runtime (depot content + all 31 locally built binaries) and write `runtime-provenance.csv`:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\assemble_runtime.ps1 `
     -DepotRoot .\steamcmd\steamapps\content\app_550 `
     -BuildGameRoot C:\Users\Administrator\repos\game `
     -RuntimeRoot .\runtime
   ```

8. **Launch:**
   ```powershell
   .\runtime\left4dead2.exe -windowed -w 1280 -h 720 -novid +mat_queue_mode 0
   ```
   Or start a dedicated server:
   ```powershell
   .\runtime\srcds.exe -console -game left4dead2 -port 27016 +maxplayers 4 +map c1m1_hotel
   ```
   Optional environment variables for offline `steam_api.dll`:
   - `L4D2_PLAYER_NAME` — Override local survivor name (default: `"Survivor"`)
   - `L4D2_STEAM_ID` — Override local 64-bit SteamID
   - `L4D2_STEAM_TRACE` — Path to write runtime Steam API call trace + summary counts
