# Windows Proprietary-Runtime Inventory (`windows` @ `d1f69a7`)

This document records the live 32-bit (WOW64) loaded-module inventory of the validated Windows Left 4 Dead 2 reconstruction runtime (`runtime\left4dead2.exe`) during a live `+map c1m1_hotel` boot, cross-referenced against `steamcmd\steamapps\content\app_550\depot_551`, PE import tables, and 2013 source tree availability.

## 1. Live Capture Method & Summary

- **Command:** `runtime\left4dead2.exe -windowed -w 1280 -h 720 -novid -condebug +mat_queue_mode 0 +map c1m1_hotel` (via `tools/inventory_windows_runtime.py`, zero modifications to `runtime\`).
- **Capture trigger:** `Redownloading all lightmaps` at `t=41.2s` in `runtime\left4dead2\console.log`.
- **Enumeration API:** Win32 `CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)`.
- **Totals:**
  - **148** unique loaded modules: **109** Windows OS DLLs (`C:\Windows\*`), **1** Windows Defender AMSI DLL (`C:\Program Files (x86)\Windows Defender\MpOav.dll`), and **38** game/runtime modules.
  - **0** external Steam client DLLs loaded (`steamclient.dll`, `tier0_s.dll`, `vstdlib_s.dll`, `gameoverlayrenderer.dll` are absent).
  - **0** Bink DLLs loaded (`bin\binkw32.dll` is present on disk only; `bin\valve_avi.dll` is our Bink-free stub).
  - **26 / 38** loaded runtime modules are already **source-built (24)** or **our replacement implementations (2)**.
  - **12 / 38** loaded runtime modules match retail `depot_551` byte-for-byte — collapsing into **3 clusters**: Miles Audio (`8`), `unicode.dll` (`1`), and CEF/ChromeHTML (`3`).
  - **31** additional binaries exist on disk in `runtime\` (`26` `depot_551`, `5` local `srcds`/`dedicated`/`gc`/`matchmaking_ds`/`bsppack`) and were **not** loaded during client `+map c1m1_hotel`.

---

## 2. Classification of All 38 Loaded Non-OS Runtime Modules

### A. Source-Built Reconstruction (24 loaded)

| Relative Path | Size (B) | SHA-256 (prefix) | Non-OS Direct PE Imports |
|---|---:|---|---|
| `left4dead2.exe` | 83,968 | `2e460ecff5ab` | *(loads `bin\launcher.dll` dynamically)* |
| `bin\launcher.dll` | 168,448 | `d86c2719c394` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |
| `bin\tier0.dll` | 267,776 | `9f6f48285a7b` | *(none)* |
| `bin\vstdlib.dll` | 187,392 | `7930a508a899` | `tier0.dll` |
| `bin\filesystem_stdio.dll` | 353,280 | `7b7a5238dc1f` | `tier0.dll`, `vstdlib.dll` |
| `bin\engine.dll` | 4,747,776 | `7f65f1a73c18` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |
| `bin\inputsystem.dll` | 104,960 | `ca480de03259` | `tier0.dll` |
| `bin\materialsystem.dll` | 1,071,616 | `35d05a9a65d6` | `tier0.dll`, `vstdlib.dll` |
| `bin\shaderapidx9.dll` | 1,543,168 | `adc8140a35b3` | `tier0.dll`, `vstdlib.dll` |
| `bin\stdshader_dbg.dll` | 149,504 | `e48679d28749` | `tier0.dll` |
| `bin\stdshader_dx9.dll` | 636,416 | `0bbca43f51cf` | `tier0.dll` |
| `bin\studiorender.dll` | 607,232 | `878cf6b4104f` | `tier0.dll`, `vstdlib.dll` |
| `bin\datacache.dll` | 265,216 | `e25a093f897e` | `tier0.dll` |
| `bin\scenefilecache.dll` | 73,728 | `1ef1ad59ef6c` | `tier0.dll` |
| `bin\soundemittersystem.dll` | 145,408 | `5a6002471d8c` | `tier0.dll`, `vstdlib.dll` |
| `bin\vgui2.dll` | 370,176 | `6fe9838ac16c` | `tier0.dll`, `vstdlib.dll` |
| `bin\vguimatsurface.dll` | 1,285,632 | `35bbebcdb442` | `tier0.dll`, `vstdlib.dll` |
| `bin\vphysics.dll` | 947,200 | `95bff4600ab5` | `tier0.dll` |
| `bin\vscript.dll` | 465,408 | `70dcf2ddcebf` | `tier0.dll`, `vstdlib.dll` |
| `bin\gameui.dll` | 2,193,408 | `599ad6932de3` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |
| `bin\vaudio_speex.dll` | 163,840 | `0dfc556f80e5` | `tier0.dll` |
| `left4dead2\bin\client.dll` | 8,079,360 | `3664974f6320` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |
| `left4dead2\bin\server.dll` | 8,880,640 | `aace89596b91` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |
| `left4dead2\bin\matchmaking.dll` | 450,560 | `51c008cda7e7` | `steam_api.dll`, `tier0.dll`, `vstdlib.dll` |

### B. Our Replacement Implementations (2 loaded)

| Relative Path | Size (B) | SHA-256 (prefix) | Role |
|---|---:|---|---|
| `bin\steam_api.dll` | 182,272 | `26c799c3f40e` | Offline Steamworks + `ISteamNetworking005` UDP transport (`replacements/steam/`) |
| `bin\valve_avi.dll` | 62,976 | `353611630ba6` | Bink-free `IBik` stub (`overlay/avi/bink.cpp`) — prevents `binkw32.dll` load |

### C. Remaining Retail `depot_551` & Third-Party Modules Loaded at Runtime (12 loaded)

| Relative Path | Size (B) | SHA-256 (prefix) | Classification | Company / Description | Non-OS Direct PE Imports | Loaded By |
|---|---:|---|---|---|---|---|
| `bin\unicode.dll` | 84,784 | `2e5667d28f26` | Retail Valve proprietary | *(none)* | `tier0.dll` | `engine/sys_mainwind.cpp:2276` (**HARD**) |
| `bin\vaudio_miles.dll` | 90,416 | `d3d7a7f08a95` | Retail Valve proprietary | *(none)* | `mss32.dll`, `tier0.dll` | `engine.dll` (`VAudio002`, **OPTIONAL**) |
| `bin\mss32.dll` | 434,688 | `3c4cd1fbea91` | Third-party proprietary (RAD) | RAD Game Tools, Inc. / Miles Sound System | *(none)* | Direct import of `vaudio_miles.dll` |
| `bin\mssmp3.asi` | 71,680 | `07771bd9bbe3` | Third-party proprietary (RAD) | *(Miles MP3 ASI plugin)* | *(none)* | Dynamically loaded by `mss32.dll` |
| `bin\mssdolby.flt` | 7,680 | `1bbd70e776ac` | Third-party proprietary (RAD) | RAD Game Tools, Inc. / Miles Sound System | *(none)* | Dynamically loaded by `mss32.dll` |
| `bin\mssds3d.flt` | 12,800 | `a52b19cb7ce9` | Third-party proprietary (RAD) | *(Miles DS3D filter)* | `mss32.dll` | Dynamically loaded by `mss32.dll` |
| `bin\mssdsp.flt` | 55,296 | `b86cc2d4ff48` | Third-party proprietary (RAD) | RAD Game Tools, Inc. / Miles Sound System | *(none)* | Dynamically loaded by `mss32.dll` |
| `bin\msseax.flt` | 55,808 | `e2f0c80d7393` | Third-party proprietary (RAD) | *(Miles EAX filter)* | `mss32.dll` | Dynamically loaded by `mss32.dll` |
| `bin\msssrs.flt` | 12,800 | `4e36208d3941` | Third-party proprietary (RAD) | RAD Game Tools, Inc. / Miles Sound System | *(none)* | Dynamically loaded by `mss32.dll` |
| `bin\chromehtml.dll` | 986,928 | `83e433600a25` | Retail Valve proprietary | *(none)* | `libcef.dll`, `tier0.dll` | `vgui2/src/surface.cpp:1582` (**OPTIONAL**) |
| `bin\libcef.dll` | 20,341,672 | `5826934a10d6` | Third-party FOSS binary (`depot_551`) | Chromium Embedded Framework (CEF) | `WINHTTP.dll`, `urlmon.dll`, `dhcpcsvc.DLL` | Direct import of `chromehtml.dll` |
| `bin\icudt.dll` | 9,955,112 | `a20010e097e5` | Third-party FOSS binary (`depot_551`) | The ICU Project / ICU Data DLL | *(none)* | Loaded by `libcef.dll` |

### D. Disk-Only Binaries Not Loaded During Client `+map c1m1_hotel` (31 total)

- **Local source-built (5, dedicated/tools):** `srcds.exe`, `bin\dedicated.dll`, `left4dead2\bin\matchmaking_ds.dll`, `left4dead2\bin\gc.dll`, `bin\bsppack.dll`.
- **Retail `depot_551` unused by default DX9 client (26):** `bin\binkw32.dll` (226,816 B — bypassed by our `valve_avi.dll` stub), `bin\dxvk_d3d9.dll`, `bin\shaderapivk.dll`, `bin\shaderapidx10.dll`, `bin\shaderapiempty.dll`, `bin\soundsystem.dll`, `bin\adminserver.dll`, `bin\bugreporter.dll`, `bin\bugreporter_public.dll`, `bin\filesystemopendialog.dll`, `bin\icudt42.dll`, `bin\libmysql.dll`, `bin\mdllib.dll`, `bin\msvcr71.dll`, `bin\parsifal.dll`, `bin\rdmwin32.dll`, `bin\serverplugin_empty.dll`, `bin\texturecompile_dll.dll`, `bin\unicows.dll`, `bin\unitlib.dll`, `bin\vtex_dll.dll`, `bin\addoninstaller.exe`, `platform\friends\trackernet.dll`, `platform\friends\trackerui.dll`, `bin\linux32\binkawin.asi`, `bin\linux32\mssmp3.asi`.

---

## 3. Prioritized Replacement Matrix

| Priority | Target Cluster / Module(s) | Runtime Evidence | Hard / Optional | Source Availability | Replacement Strategy | Risk / Effort | Validation Method |
|---:|---|---|---|---|---|---|---|
| **1** | `bin\unicode.dll` (`VENGINEUNICODE001`) | Loaded every boot by `engine/sys_mainwind.cpp:2276` | **Hard** (`Error()` if absent) | Interface header `public/unicode/unicode.h` present; `.cpp` absent | Clean-room Win32 C++ `IUnicodeWindows` delegating directly to native Windows NT `W` APIs (`DefWindowProcW`, `GetMessageW`, etc.) | **Low** (~150 LOC, zero external deps) | Boot menu + `+map c1m1_hotel`, verify Win32 window/input/console + `CreateToolhelp32Snapshot` |
| **2** | `bin\vaudio_miles.dll` + 7 RAD Miles binaries (`mss32.dll`, `mssmp3.asi`, `mss*.flt`) | All 8 loaded solely via `engine.dll` -> `vaudio_miles.dll` -> `mss32.dll` | **Optional** (`VAudio002` MP3 + Bink handle) | Interface header `public/vaudio/ivaudio.h` present; our Linux `vaudio_miles_mpg123.cpp` already validated | Build Win32 `vaudio_miles.dll` (`VAudio002`) using FOSS `minimp3`/`dr_mp3` or `libmpg123`, returning `NULL` for `CreateMilesAudioEngine()`; remove `mss32.dll` + `mss*.flt`/`mssmp3.asi` | **Low** (port of validated Linux replacement) | Direct `VAudio002` MP3 decode harness + `+map c1m1_hotel` audio regression + `0` Miles DLLs in snapshot |
| **3** | `bin\chromehtml.dll` + `bin\libcef.dll` + `bin\icudt.dll` (31.28 MB) | Loaded by `vgui2/src/surface.cpp:1582` | **Optional** (`Warning()` only if absent) | Wrapper source in `vgui2/chromehtml/`; interface in `public/html/ichromehtmlwrapper.h` | Omit from runtime (or provide minimal typed fail-closed `IHTMLChromeController` stub if any UI panel assumes non-null) | **Low** (verify menu/MOTD/console paths) | Boot menu + `+map c1m1_hotel` + two-instance LAN check + `0` CEF/ICU DLLs in snapshot |
| **4** | Disk-only `depot_551` cleanup (`binkw32.dll`, `dxvk_d3d9.dll`, `shaderapivk.dll`, etc.) | **Not loaded** in live capture | Unused in DX9 client | N/A | Omit from `tools/assemble_runtime.ps1` staging list once active runtime reaches `0` retail DLLs | **Trivial** | Re-run `tools/inventory_windows_runtime.py` + `srcds.exe` smoke check |

## 4. Recommended Next Implementation Target

Start with **Priority 1 (`bin\unicode.dll`) + Priority 2 (`bin\vaudio_miles.dll`)**: together they are ~300 lines of clean Win32 C++ with zero proprietary dependencies and immediately eliminate **9 of the 12** remaining loaded retail `depot_551` binaries (the only remaining hard proprietary dependency plus the entire 8-binary RAD Miles stack). Completing Priority 3 (omitting or stubbing optional `chromehtml.dll`/`libcef.dll`/`icudt.dll`) then brings Windows to **0 loaded retail `depot_551` binaries**, matching the Linux milestone.

---

## 5. Implemented & Validated: Win32 `unicode.dll` + `vaudio_miles.dll` Replacements

### Implementations & Build (`replacements/windows/build.ps1`, MSVC 2010 Win32 `/O2 /MT /W3 /EHsc`)

- **`bin\unicode.dll`** (`replacements/windows/unicode_win32.cpp`):
  - Clean-room Win32 implementation of `IUnicodeWindows` (`VENGINEUNICODE001`, 4 virtual methods from `public/unicode/unicode.h`: `DefWindowProcW`, `CreateWindowExW`, `RegisterClassW`, `UnregisterClassW`) delegating directly to native Windows NT `W` APIs (`user32.lib`, single `CreateInterface` export, zero `tier0.dll` or `unicows.dll` dependency).
  - Artifact: **`37,888 B`**, `sha256: c04e382bfcc44b1d3d6690a6ae2a585575b99a6be3feb124c8d0ddddd1ee9226`.
- **`bin\vaudio_miles.dll`** (`replacements/windows/vaudio_miles_drmp3.cpp`):
  - Clean FOSS Win32 implementation of `IVAudio` (`VAudio002`, `CreateMP3StreamDecoder`, `DestroyMP3StreamDecoder`, `CreateMilesAudioEngine` -> `NULL` Bink-only fail-closed, `DestroyMilesAudioEngine` safe no-op, single `CreateInterface` export, zero `mss32.dll` or RAD plugin dependency).
  - Backed by single-header public-domain/MIT-0 **`dr_mp3.h`** (`mackron/dr_libs` commit `dfbebc36e7a17a0f9511798c1bd77d96f0e74413`, SHA-256 `bd539c0cafee96a73b6075607aa3caae375ca1eda7eeb8479b87b33b16212570`), fetched & hash-verified at build time — chosen over `libmpg123` on Windows because MSVC 2010 compiles `dr_mp3.h` natively with zero external DLLs or GNU autotools dependency.
  - Artifact: **`122,368 B`**, `sha256: 218d5f7a9712729abbde41bd358b8fc076b9197adee33af1863daaff11cc8163`.

### Direct Win32 Interface Harness Evidence (`replacements/windows/validate_win32_replacements.py`)

- **`unicode.dll`:** `CreateInterface("VENGINEUNICODE001")` succeeded; `RegisterClassW` -> `CreateWindowExW` (Unicode title `L"L4D2 Unicode Test \x03A9"`) -> `GetWindowTextW` exact match (`title_match=1`) -> `DefWindowProcW(WM_NULL)=0` -> `DestroyWindow` -> `UnregisterClassW=1`.
- **`vaudio_miles.dll`:**
  - `CreateInterface("VAudio002")` succeeded (`rc=0`); `CreateMilesAudioEngine() = NULL`.
  - **44100 Hz stereo MP3** (`tone_44k_stereo.mp3`, `33,017 B`, L=440 / R=660 Hz, 2.000 s): `rate=44100`, `ch=2`, `bits=16`, `decoded=352,800 B` (**exact `2.000 s`**, 87 chunks), `pos=352,800`, `postEof=0`, `rms=10747.8`, `freq=(439.0, 660.0) Hz`; `SetPosition(0)` rewind re-decoded identical `352,800 B` (`rms=10747.8`, `439.0 / 660.0 Hz`).
  - **22050 Hz mono ID3v2 MP3** (`tone_22k_mono_id3.mp3`, `13,014 B`, 880 Hz, 1.500 s): `rate=22050`, `ch=1`, `bits=16`, `decoded=65,758 B` (`1.491 s`, 17 chunks), `pos=65,758`, `postEof=0`, `rms=9404.1`, `freq=879.9 Hz`.
  - **Edge / error cases:** Empty (`0 B`), non-MPEG garbage (`4096 B`), and `NULL` event handler all returned `CreateMP3StreamDecoder() == NULL` cleanly with zero crashes.

### Scratch Runtime Live Validation (`%TEMP%\l4d2-win-scratch-rt`, `+map c1m1_hotel`)

- Substituted both replacement DLLs into a scratch runtime copy (canonical `runtime\` untouched) and deleted all 7 RAD Miles binaries (`mss32.dll`, `mssmp3.asi`, `mssdolby.flt`, `mssds3d.flt`, `mssdsp.flt`, `msseax.flt`, `msssrs.flt`).
- Boot reached `Redownloading all lightmaps` at `t=16.0s` with **`0` `Failed to load sound` warnings** and zero crashes.
- **Live loaded-module diff (`CreateToolhelp32Snapshot(TH32CS_SNAPMODULE|TH32CS_SNAPMODULE32)`):**
  - Replaced: `bin\unicode.dll` (`c04e382bfcc4`, `[LOCAL/REPLACEMENT]`) and `bin\vaudio_miles.dll` (`218d5f7a9712`, `[LOCAL/REPLACEMENT]`) loaded cleanly.
  - Eliminated (**7** RAD Miles binaries -> **`0` loaded**): `mss32.dll`, `mssmp3.asi`, `mssdolby.flt`, `mssds3d.flt`, `mssdsp.flt`, `msseax.flt`, `msssrs.flt`.
  - Remaining retail `depot_551` loaded modules dropped from **12 -> 3** (**ONLY** optional CEF/ChromeHTML: `bin\chromehtml.dll`, `bin\libcef.dll`, `bin\icudt.dll`).
- **Caveats:** `OnSeek` in `CDrMp3AudioStream` does not support `DRMP3_SEEK_END` (not exposed by `IAudioStreamEvent`); live in-engine playback of a game `.mp3` asset was not separately triggered on `c1m1_hotel`.

---

## 6. Validated: Optional CEF / ChromeHTML Omission -> Zero Loaded Retail `depot_551` Binaries on Windows

### Load & Interface Inventory (`vgui2/src/surface.cpp:1582`)

- `vgui2` attempts to load `chromehtml.dll` lazily via `g_pFullFileSystem->LoadModule("chromehtml", "EXECUTABLE_PATH", true)` and queries `CHROMEHTML_CONTROLLER_INTERFACE_VERSION` (`IHTMLChromeController`).
- When absent, `vgui2` logs `Warning("Could not load chromehtml library.")`, leaves `m_pChromeHTMLController = NULL`, and returns `false` without aborting startup. No stub DLL was required.

### Deliberate Omission Validation (`%TEMP%\l4d2-win-scratch-rt`, canonical `runtime\` untouched)

- Removed `bin\chromehtml.dll`, `bin\libcef.dll`, `bin\icudt.dll`, and `bin\icudt42.dll` from the scratch Windows runtime (on top of our replacement `unicode.dll` + `vaudio_miles.dll` and deleted RAD Miles stack).
- **Main menu smoke test (`-windowed -w 1280 -h 720 -novid -condebug +mat_queue_mode 0`):** Stayed alive cleanly (`alive_after_14s=True`), `0` `Failed to load sound` warnings, zero crashes.
- **`+map c1m1_hotel` boot & live Toolhelp audit (`tools/inventory_windows_runtime.py`):**
  - Reached `Redownloading all lightmaps` at `t=17.0s`, `0` `Failed to load sound` warnings, zero crashes.
  - **Live `CreateToolhelp32Snapshot(TH32CS_SNAPMODULE|TH32CS_SNAPMODULE32)` result:** `124` total modules (`94` `C:\Windows\*` OS DLLs + `1` `Windows Defender\MpOav.dll` + **`28` game/runtime modules**).
  - **28 / 28** loaded game/runtime binaries are `[LOCAL/REPLACEMENT]` (**24** source-built from the 2013 tree + **4** clean-room/FOSS replacements: `steam_api.dll`, `valve_avi.dll`, `unicode.dll`, `vaudio_miles.dll`).
  - **`0` retail `depot_551` executable binaries remain mapped at runtime** (`0` Valve proprietary, `0` RAD Miles, `0` Bink, `0` CEF/ChromeHTML, `0` external Steam client DLLs).

### Unavailable / Unvalidated HTML Functionality Limits

- Because ChromeHTML/CEF (`chromehtml.dll`, `libcef.dll`, `icudt.dll`) is intentionally omitted from the validated minimal runtime, embedded HTML VGUI panels are unavailable: HTML server MOTD pages, in-game web browser/Store/Blog/Workshop web views, and any custom HTML HUD/menu panels will not render web content. Core non-HTML VGUI menus, console, D3D9 rendering, audio, and `+map c1m1_hotel` gameplay are unaffected.

---

## 7. Validated: Interactive Single-Player Gameplay on the Zero-Retail Windows Runtime

Validated via `replacements/windows/validate_gameplay_windows.py` against `%TEMP%\l4d2-win-scratch-rt` (canonical `runtime\` untouched; `unicode.dll` + `vaudio_miles.dll` replacements active; RAD Miles and ChromeHTML/CEF omitted; zero binary rebuilds required):

- **Active gameplay & stationary baseline (`+map c1m1_hotel`):**
  - Reached `Survivor unpaused the game` at `t=19.0s`, focused `Valve001` (`Foreground HWND match=True`), waited for the helicopter intro camera to finish, and verified stationary rooftop spawn at `(518.00, 5631.93, 2911.72)`, `yaw=154.99°` (`drift=0.00`).
- **Real Win32 `SendInput` input & rendering validation:**
  - **Mouse-look** (12x relative `MOUSEEVENTF_MOVE` `dx=+30`): `yaw 154.99° -> 107.87°` (**`-47.12°` delta**, `0.00` position drift), **`69.91%`** GDI frame pixel delta.
  - **WASD movement** (`W` held `2.5 s`): `(518.00, 5631.93, 2911.72) -> (417.03, 6177.02, 2911.01)` (**`554.37` Hammer units** horizontal displacement, `0.00°` yaw drift), **`91.19%`** GDI frame pixel delta.
  - **Primary fire** (3x `MOUSEEVENTF_LEFTDOWN`/`UP` with post-map `display_game_events 1`): **`3` `Game Event Fired: weapon_fire`** events logged, **`6.45%`** GDI frame pixel delta.
- **Simulation active:** `Coach`, `Rochelle`, and `Ellis` survivor bots active (`status`), `NextBot tickrate changed from 0 (0.000ms) to 3 (0.100ms)`, `Initiating Reserved Wanderers`.
- **Live Toolhelp audit during active gameplay:** `124` loaded 32-bit modules (`29` non-OS: `28` source-built/replacement game modules + `Windows Defender\MpOav.dll`), **`0` retail `depot_551` executable binaries** (`0` Miles, `0` CEF, `0` Bink, `0` external Steam client).
- **Audio status & limits:** `0` `Failed to load sound` warnings; however, `soundinfo` reported `Sound system not started` and `Unable to initialize DirectSoundCapture` because this headless Windows VM has no Windows audio output/capture endpoint. Physical speaker output and DirectSound mixing remain unvalidated on this VM.

---

## 8. Validated: Two-Instance Windows LAN / Listen-Server Multiplayer on the Zero-Retail Runtime

Validated via `replacements/windows/validate_lan_mp_windows.py` using two zero-retail scratch runtimes (`%TEMP%\l4d2-win-scratch-rt` Host + `%TEMP%\l4d2-win-scratch-rt2` Client; canonical `runtime\` and `windows` branch untouched; zero binary rebuilds):

- **Per-process isolation:** `-multirun` (bypasses `hl2_singleton_mutex`), distinct `L4D2_STEAM_ID` (`76561198000000001` vs `76561198000000002`), distinct `L4D2_PLAYER_NAME` (`WinHost` vs `WinClient`), distinct `TEMP`/`TMP`, distinct UDP ports (`27015`/`27005` vs `27016`/`27006`), connected over non-loopback IPv4 `172.29.192.1:27015`.
- **Connection, offline Steam auth, & legacy Steam sockets:**
  - Host opened `NS_SERVER (virtual port 27015) : listen socket handle(2147483649)` and `NS_CLIENT (virtual port 27005) : listen socket handle(2147483650)`.
  - Client connected over UDP (`Client "WinClient" connected (172.29.192.1:27006).`), passed offline Steam auth, and loaded `c1m1_hotel` (`Redownloading all lightmaps` at `t=24.4s`) with `0` kicks/drops and `0` steady-state packet loss.
- **Replicated multiplayer state (observed on BOTH Host and Client `status`):**
  - Host `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 active loopback`, `# 6 5 "WinClient" STEAM_1:0:19867137 active 172.29.192.1:27006`, `# 4 "Rochelle" BOT active`, `# 5 "Ellis" BOT active`.
  - Client `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 active`, `# 6 5 "WinClient" STEAM_1:0:19867137 active`, `# 4 "Rochelle" BOT active`, `# 5 "Ellis" BOT active` (third survivor bot taken over by `WinClient`, replicated on both sides).
- **Client input & replication:**
  - Client `W` hold (`2.5 s`) moved `WinClient` from `(636.67, 5710.67, 2910.03)` -> `(750.97, 5730.15, 2912.31)` (**`115.95` Hammer units** at constant `yaw=5.65°`).
  - Host logged `WinClient unpaused the game` and **`10` `weapon_fire` events** during the session.
- **Live 32-bit Toolhelp audit in BOTH PIDs during active multiplayer:**
  - **Host:** `124` loaded modules (`29` non-OS = `28` source-built/replacement game binaries + `Windows Defender\MpOav.dll`), **`0` retail `depot_551` executable binaries**.
  - **Client:** `124` loaded modules (`29` non-OS = `28` source-built/replacement game binaries + `Windows Defender\MpOav.dll`), **`0` retail `depot_551` executable binaries**.
- **Regression & limits:**
  - `0` crashes and `0` `Failed to load sound` warnings on both Host and Client.
  - Client VScript errors: **`0`**. Host VScript errors: **`1`** — pre-existing `windows` baseline `server.dll` error (`the index 'GetMapName' does not exist` in `mapspawn.nuc line [33]`, since `server.dll` was not rebuilt in this milestone; `0` new errors).
  - Headless Windows VM has no audio output/capture endpoint (`DirectSoundCapture` unavailable); audible playback, Windows voice transport, and WAN/lobby matchmaking remain outside this milestone.

---

## 9. Validated: Windows `server.dll` VScript Parity (Zero VScript Errors Across Single-Player & LAN Multiplayer)

Ported the 5 platform-clean VScript parity overlay files from `linux-togl-replacement` (`dfc612c`, `c39850b`) directly into `overlay/game/server/` and rebuilt Win32 `server.dll` with MSVC 2010 (`server_left4dead2.vcxproj`, `Configuration=Release`, `Platform=Win32`, zero errors):

- **Ported shared overlay files (MSVC 2010 C++98 compatible, zero platform divergence):**
  - `overlay/game/server/terror/director.h` & `overlay/game/server/terror/director.cpp` (31 `CDirector` VScript bindings)
  - `overlay/game/server/vscript_server.cpp` (`HasPlayerControlledZombies` + global/NetProps registration)
  - `overlay/game/server/vscript_global_parity_l4d2.h` (28/30 global VScript helpers incl. `GetMapName`)
  - `overlay/game/server/netpropmanager_l4d2.h` (`NetProps` singleton manager)
- **Rebuilt Win32 artifact (scratch only; canonical `runtime\` untouched):**
  - `server.dll`: **`8,920,576 B`**, `sha256: 19783ffc525a947357c5d8dc0eaa097028eae571b18b9a86d784530e365aa463`.
- **Layered validation results:**
  - **Single-player `+map c1m1_hotel`:** `ready=True` (`t=21.2s`), **`0` VScript errors**, `0` `Failed to load sound`.
  - **Single-player `+map c2m1_highway`:** `ready=True` (`t=23.1s`), **`0` VScript errors**, `0` `Failed to load sound`.
  - **Two-instance Windows LAN multiplayer (`validate_lan_mp_windows.py`, `+map c1m1_hotel`):**
    - **Host VScript errors dropped `1 -> 0`**, **Client VScript errors: `0`**, `Failed to load sound: 0` on both.
    - Connection, offline Steam auth, bot takeover replicated on both Host & Client `status` (`WinHost STEAM_1:1:19867136` + `WinClient STEAM_1:0:19867137`, `Rochelle` + `Coach` bots), `WinClient` `W`-hold displacement **`430.52` Hammer units** (`(494.24, 5783.43) -> (417.03, 6206.97)`), **`9` `weapon_fire` events** logged on Host, `0` kicks/drops.
    - **Live 32-bit Toolhelp audit in BOTH PIDs:** Host `124` modules (`29` non-OS, **`0` retail `depot_551` hits**); Client `124` modules (`29` non-OS, **`0` retail `depot_551` hits**).
- **Remaining script parity limits:** Matches the Linux parity boundary (`28/30` global helpers; mutation/community scripts invoking the 2 unimplemented helpers or untested campaign finale scripts remain outside this scope).

---

## 10. Validated: Narrow Cross-Platform Offline `ISteamMatchmaking009` Lobby Backend

Implemented a narrow, cross-platform local-filesystem lobby backend in our replacement Steam layer (`replacements/steam/steam_matchmaking_l4d2.h`, wired into `replacements/steam/steam_api_l4d2.cpp`), preserving strict fail-closed behavior for all internet/WAN matchmaking and server-browser APIs:

- **Source/runtime inventory (`matchmaking/` + `L4D2_STEAM_TRACE`):**
  - `matchmaking.dll` (`matchmaking/sys_session.h/.cpp`, `match_searcher.cpp`, `player.cpp`, `mm_netmsgcontroller.cpp`, `mm_framework.cpp`) requests `SteamMatchMaking009` and `SteamMatchMakingServers002`.
  - Exact L4D2 host/client lifecycle observed in source:
    - Host (`CSysSessionHost`): `CreateLobby()` -> `CCallResult<LobbyCreated_t>` (which registers `STEAM_CALLBACK_MANUAL` for `LobbyEnter_t` *inside* `OnLobbyCreated`) -> `LobbyEnter_t` -> `SetLobbyData`/`SetLobbyMemberLimit`/`SetLobbyType`/`SetLobbyJoinable`/`SetLinkedLobby` -> binary `SendLobbyChatMsg`/`GetLobbyChatEntry` -> `SetLobbyGameServer` -> `LeaveLobby`.
    - Searcher (`CMatchSearcher`): `AddRequestLobbyList*Filter` -> `RequestLobbyList()` -> `CCallResult<LobbyMatchList_t>` -> `GetLobbyByIndex` -> `GetLobbyData`/`GetNumLobbyMembers`/`GetLobbyMemberLimit`.
    - Client (`CSysSessionClient`): `JoinLobby()` -> `LobbyEnter_t` -> `LobbyChatUpdate_t` / `LobbyDataUpdate_t` / `LobbyChatMsg_t` / `LobbyGameCreated_t` -> `LeaveLobby`.
  - **Comparison with Portal 2 replacement:** L4D2 uses `ISteamMatchmaking009` + `matchmaking.dll`'s `CSysSessionHost`/`CSysSessionClient` which relies heavily on binary `SendLobbyChatMsg` / `GetLobbyChatEntry` packets and `CCallResult` -> `LobbyEnter_t` ordering (dispatching `CCallResult` entries before broadcast `CCallback` entries in `SteamAPI_RunCallbacks()`).
- **Implemented cross-platform backend (`replacements/steam/steam_matchmaking_l4d2.h` + `steam_api_l4d2.cpp`):**
  - Added real `SteamAPI_RegisterCallResult` / `SteamAPI_UnregisterCallResult` / `QueueCallResultImpl` dispatch in `steam_api_l4d2.cpp` (dispatched ahead of broadcast callbacks in `SteamAPI_RunCallbacks()`).
  - Shared local lobby registry (`L4D2_STEAM_LOBBIES_DIR`, defaulting to `%LOCALAPPDATA%\l4d2_steam_lobbies` on Windows or `/tmp/l4d2_steam_lobbies` on Linux): atomic `lobby_<hex64>.ini` state files + append-only binary `lobby_<hex64>.chat` files (supporting embedded NUL bytes up to 4096 B).
  - Implemented `ISteamMatchmaking009` methods: `CreateLobby`, `JoinLobby`, `LeaveLobby`, `RequestLobbyList`, `AddRequestLobbyListStringFilter`, `AddRequestLobbyListNumericalFilter`, `AddRequestLobbyListFilterSlotsAvailable`, `AddRequestLobbyListResultCountFilter`, `GetLobbyByIndex`, `GetNumLobbyMembers`, `GetLobbyMemberByIndex`, `GetLobbyData`, `SetLobbyData`, `GetLobbyDataCount`, `GetLobbyDataByIndex`, `DeleteLobbyData`, `GetLobbyMemberData`, `SetLobbyMemberData`, `SendLobbyChatMsg`, `GetLobbyChatEntry`, `RequestLobbyData`, `SetLobbyGameServer`, `GetLobbyGameServer`, `SetLobbyMemberLimit`, `GetLobbyMemberLimit`, `SetLobbyType`, `SetLobbyJoinable`, `GetLobbyOwner`, `SetLobbyOwner`, `SetLinkedLobby`.
  - Cross-process polling in `SteamAPI_RunCallbacks()` (`PollJoinedLobby()`) detects member join/leave (`LobbyChatUpdate_t`), metadata rev updates (`LobbyDataUpdate_t`), binary chat appends (`LobbyChatMsg_t`), and game-server binding (`LobbyGameCreated_t`), and cleans up lobby files when the last member leaves.
- **Rebuilt Win32 artifact (scratch only; canonical `runtime\` untouched):**
  - `steam_api.dll`: **`231,936 B`**, `sha256: bd4bca0c00d8cd46ad6e02d40380a774e114dee30dbb38be845805bbf1f21e1f` (MSVC 2010, zero warnings/errors).
- **Validation results:**
  - **Two-process Win32 interface/callback harness (`replacements/steam/validate_matchmaking_win32.py`):**
    - Host (`76561198000000001`) created lobby `109212293622315441` (`IsLobby=1`), fired `CCallResult<LobbyCreated_t>` -> `LobbyEnter_t` in exact `CSysSessionHost` order, published `Game:mode=coop` / `Game:campaign=L4D2C1` / `System:network=LIVE`.
    - Client (`76561198000000002`) discovered lobby via filtered `RequestLobbyList()` (`LobbyMatchList_t` count=1), read metadata, joined (`GetNumLobbyMembers=2`, Host received `LobbyChatUpdate_t(Entered)`), exchanged binary chat messages with embedded NUL/`0xFF` bytes in both directions, received `LobbyGameCreated_t(0xAC1DC001:27015)` + `GetLobbyGameServer` match, and left cleanly (Host received `LobbyChatUpdate_t(Left)` and `0` lobby files remained on disk).
    - Verified `ISteamMatchmakingServers::RequestInternetServerList()` fails closed (`NULL`).
  - **Two-instance Windows LAN direct-connect regression (`validate_lan_mp_windows.py` with rebuilt `steam_api.dll`):**
    - Host & Client both active (`WinHost STEAM_1:1:19867136`, `WinClient STEAM_1:0:19867137`), bot takeover replicated (`Coach` taken over), `WinClient` `W`-hold displacement **`422.04` Hammer units**, **`8` `weapon_fire` events** logged on Host, **`0` Host VScript errors**, **`0` Client VScript errors**, `0` failed sound loads, and **`0` retail `depot_551` hits** in both PIDs (`124` loaded modules each).
- **Remaining fail-closed surfaces & layer boundary:**
  - Fail-closed: `ISteamMatchmakingServers002` WAN/internet server browser queries (`RequestInternetServerList`, etc.), `InviteUserToLobby`, Steam favorites/history (`GetFavoriteGame*`/`AddFavoriteGame`), `ISteamUserStats` leaderboards/achievements, cloud/HTTP/workshop.
  - Layer boundary: two-process offline lobby creation/enumeration/join/chat/game-server binding is proven at the `ISteamMatchmaking009` DLL ABI/callback boundary, and full two-instance gameplay is proven via LAN direct-connect; end-to-end automated VGUI menu driving through L4D2's "Play Online -> Create Campaign Lobby -> Start Game" UI panels remains unautomated.

---

## 11. Validated: End-to-End Game-Driven Windows UI Lobby -> Quick Match -> Start Game -> Active Multiplayer

Extended validation from the ABI harness to **two live zero-retail `left4dead2.exe` instances** driven entirely through the real L4D2 VGUI menus (`replacements/windows/validate_lobby_ui_windows.py`), with **zero manual `connect ip` and zero prewritten lobby IDs**:

- **Two narrow real-game backend fixes exposed by live `matchmaking.dll`:**
  1. **Case-insensitive lobby data keys/values (`replacements/steam/steam_matchmaking_l4d2.h`):** Live `matchmaking.dll` publishes `Game:Mode=coop` (capital `M`), while `CMatchSearcher` filters on `Game:mode=coop` (lowercase `m`). Switching `FindLobbyDataVal` and `RequestLobbyList` string comparisons to case-insensitive `StrCaseCmp` (`_stricmp`/`strcasecmp`) and handling missing keys under `k_ELobbyComparisonNotEqual` enabled live `Quick Match` discovery immediately.
  2. **Cross-process persona name lookup (`replacements/steam/steam_matchmaking_l4d2.h` + `steam_api_l4d2.cpp`):** Persisted `persona_<steamid>.txt` in `L4D2_STEAM_LOBBIES_DIR` so `ISteamFriends::GetFriendPersonaName(steamIDFriend)` returns the remote peer's actual name (`WinHost` / `WinClient`) inside the Campaign Lobby UI.
- **Rebuilt Win32 artifact (scratch only; canonical `runtime\` untouched):**
  - `steam_api.dll`: **`233,984 B`**, `sha256: eabe4a3648c3be5ca3092423698cb6bbc0d123a9d9fcee56bb7c57adf124290e` (MSVC 2010, zero warnings/errors).
- **Exact game-driven UI flow & evidence (`replacements/windows/validate_lobby_ui_windows.py`):**
  1. **Host (`WinHost`, `76561198000000001`):** Clicked `Play Campaign -> Play With Friends -> Create New Campaign Lobby -> Permissions: Public Game -> Server Type: Local Server -> Create Lobby`. Live `matchmaking.dll` created `lobby_018400009eba39b1.ini` (`991 B`, `type=2`, `Options:server=listen`, `Game:Mode=coop`, `Game:campaign=L4D2C1`).
  2. **Client (`WinClient`, `76561198000000002`):** Clicked `Play Campaign -> Quick Match`. Production `CMatchSearcher` called `RequestLobbyList()`, discovered Host's lobby, joined it (`Members:numMachines=2`, `Members:numPlayers=2`, both SteamIDs in `lobby_018400009eba39b1.ini`), and completed **`1,259 B`** of real `matchmaking.dll` binary lobby chat handshake.
  3. **Host clicked `START THE GAME`:** Host started listen server on `c1m1_hotel`; Client automatically connected via lobby reservation (`Connecting to public(172.16.255.2:27015)`, `RememberIPAddressForLobby: lobby 18400009eba39b1 from address 172.16.255.2:27015`); both loaded `c1m1_hotel` (`Redownloading all lightmaps` at `t=20.0s`).
  4. **Active gameplay & replication:** Both Host and Client `status` listed `# 2 1 "WinHost" STEAM_1:1:19867136 active` and `# 3 2 "WinClient" STEAM_1:0:19867137 active` (`Ellis` + `Nick` bots); Client rooftop `W`-hold moved **`374.38` Hammer units** (`(585.86, 5597.71, 2911.52) -> (226.59, 5703.03, 2910.03)` at `yaw=165.72`); Host logged `WinClient unpaused the game` and Client's `say lobby_replication_ok` (note: L4D2 intentionally blocks `sv_cheats 1` on real lobby-launched listen servers).
  5. **Regression & zero-retail runtime:** **`0` Host / `0` Client VScript errors**, **`0` `Failed to load sound`**, live 32-bit Toolhelp audit: **Host `125` modules (`30` non-OS, `0` retail `depot_551` hits)**, **Client `125` modules (`30` non-OS, `0` retail `depot_551` hits)**.
- **Linux assessment:** The exact same two fixes (`StrCaseCmp` + `PersonaFilePath`) are 100% platform-clean and ready to cherry-pick onto `linux-togl-replacement` (`libsteam_api.so`); running the identical VGUI UI flow on Linux is feasible via `xvfb-run` + `xdotool` mouse clicks against two Linux instances, and the underlying `ISteamMatchmaking009` ABI/callback layer is already verified cross-platform.

---

## 12. Validated: 15-Map Official Campaign Runtime Matrix & Shared VScript Parity (`validate_campaign_matrix_windows.py`)

Ported the exact 4 byte-for-byte shared overlay files from `linux-togl-replacement` (`997de33`) with **zero platform divergence**:
- `overlay/game/server/baseentity.h` & `overlay/game/server/baseentity.cpp` (`CBaseEntity::ScriptGetModelName()` bound as `"GetModelName"`)
- `overlay/game/server/entityoutputs_l4d2.h` (`CScriptEntityOutputs` / `EntityOutputs` singleton)
- `overlay/game/server/vscript_global_parity_l4d2.h` (`EntityOutputs` registration)

- **Rebuilt Win32 `server.dll` (MSVC 2010 `Release|Win32`, zero errors; installed to scratch only, canonical `runtime\` untouched, not committed):**
  - Size: **`8,926,720 B`**, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`.
- **15-map zero-retail Windows campaign matrix (`replacements/windows/validate_campaign_matrix_windows.py`, `%TEMP%\l4d2-win-scratch-rt`, live 32-bit Toolhelp audit per map):**

| Campaign | Map | Role | Boot | Load (s) | VScript Err | Sound Err | NextBot | Toolhelp Audit |
|---|---|---|---|---:|---:|---:|---|---|
| Dead Center | `c1m1_hotel` | start | PASS | 17.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Dead Center | `c1m4_atrium` | finale | PASS | 15.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Dark Carnival | `c2m1_highway` | start | PASS | 14.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Dark Carnival | `c2m5_concert` | finale | PASS | 11.0 | 0 | 0 | Active | 124 mods (29 game, 0 retail) |
| Swamp Fever | `c3m1_plankcountry` | start | PASS | 18.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Swamp Fever | `c3m4_plantation` | finale | PASS | 17.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Hard Rain | `c4m1_milltown_a` | start | PASS | 14.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| Hard Rain | `c4m5_milltown_escape` | finale | PASS | 13.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| The Parish | `c5m1_waterfront` | start | PASS | 17.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| The Parish | `c5m5_bridge` | finale | PASS | 17.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| The Passing | `c6m1_riverbank` | start | PASS | 18.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| The Passing | `c6m3_port` | finale | PASS | 17.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| No Mercy | `c8m1_apartment` | start | PASS | 18.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |
| The Last Stand | `c14m1_junkyard` | start | PASS | 12.0 | 0 | 0 | Active | 124 mods (29 game, 0 retail) |
| The Last Stand | `c14m2_lighthouse` | finale | PASS | 18.0 | 0 | 0 | Active | 125 mods (29 game, 0 retail) |

- **Post-rebuild two-instance Windows LAN direct-connect regression (`replacements/windows/validate_lan_mp_windows.py`):**
  - Passed cleanly (`WinHost STEAM_1:1:19867136` + `WinClient STEAM_1:0:19867137` active on both sides, `Coach` + `Ellis` bots, Client `W`-hold displacement **`67.06` Hammer units**, **`10`** `weapon_fire` events logged on Host, **`0` Host / `0` Client VScript errors**, **`0` Host / `0` Client `Failed to load sound`**, live Toolhelp audit: **Host `124` mods (`29` non-OS, `0` retail)**, **Client `124` mods (`29` non-OS, `0` retail)**).
- **Remaining gaps:** Matches Linux — mid-map crescendo/finale event progressions, remaining 42 intermediate/DLC maps, deferred VScript methods not triggered on spawn (`QueueSpeak`, `RushVictim`), and headless VM audio output/capture remain outside this boot matrix.

---

## 13. Validated: Campaign Finale Progression (`c2m5_concert` & `c1m4_atrium`, `validate_finale_progression_windows.py`)

Ported the Linux finale progression harness (`8eecad2`) to Windows (`replacements/windows/validate_finale_progression_windows.py`) and executed both `c2m5_concert` (Dark Carnival Concert Finale, `type=2` `FINALE_CUSTOM_SCRIPTED`) and `c1m4_atrium` (Dead Center Atrium Scavenge Finale, `type=4` `FINALE_SCAVENGE`) on the zero-retail Windows scratch runtime (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary rebuilds needed**):

- **`c2m5_concert` (Dark Carnival Concert Finale):**
  - Entity I/O & progression: `stage_lights_button Press` -> `stage_escape_button Enable` + `ForceFinaleStart` -> `AdvanceFinaleState` -> `FinaleEscapeStarted` + `FinaleEscapeVehicleReadyForSurvivors`.
  - Observed events & state: **`explain_stage_finale_start`**, live common infected active (`Director.GetCommonInfectedCount() == 8..10`), **`finale_vehicle_incoming`**, **`finale_vehicle_ready`**; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
  - Live 32-bit Toolhelp audit during active finale state: **`125` modules (`29` game, `0` retail `depot_551` hits)**.
  - Divergence from Linux: higher native Windows FPS populated `8..10` common infected immediately (`0` on ~3 FPS Linux software OpenGL during the short wait), while `left_safe` remained `false` on `c2m5_concert` because the fast Windows boot fired `setpos` before the safe-area trigger settled (vs `left_safe=true` on Linux and on Windows `c1m4_atrium`).
- **`c1m4_atrium` (Dead Center Atrium Scavenge Finale):**
  - Entity I/O & progression: `button_elev_3rdfloor Press` -> `trigger_finale Enable` + `ForceFinaleStart` -> `@director runscriptcode "DirectorScript.MapScript.LocalScript.GasCanPoured()"` -> `FinaleEscapeStarted` + `FinaleWon`.
  - Observed events & state: `4x player_left_checkpoint`, **`finale_start`**, **`explain_scavenge_goal`** (`GetScavengeItemsGoal() == 13`, `GetScavengeItemsRemaining() == 13`), **`player_left_start_area`** (`left_safe == true`), live common infected active (`common=6 -> 10`), `GasCanPoured()` callback clean, **`finale_vehicle_incoming`**; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
  - Live 32-bit Toolhelp audit during active finale state: **`125` modules (`29` game, `0` retail `depot_551` hits)**.
- **Proven vs cheat-assisted boundary & remaining gaps:**
  - **Proven production behavior:** Real `CFinaleTrigger` state machine, map entity I/O (`stage_lights_button`, `stage_escape_button`, `button_elev_3rdfloor`, `trigger_finale`, `@director`), Director/Scavenge VScript queries & `GasCanPoured()` callback, live common infected population, fired game events, and zero-retail Toolhelp status during active finale state.
  - **Cheat-assisted steps:** Positioning and trigger dispatch used `sv_cheats 1`, `god 1`, `setpos`, `warp_all_survivors_here`, and `ent_fire`; full real-time multi-minute combat, pouring all 13 physical gascans into `pour_target`, and boarding the rescue vehicle for `finale_win` remain unautomated.

---

## 14. Validated: Physical Scavenge Finale Completion (`c1m4_atrium`, 13/13 Physical Pours -> `finale_vehicle_ready` -> `finale_win`, `validate_scavenge_physical_windows.py`)

Inventoried the production scavenge entities and C++ gameplay code (`c1m4_atrium.bsp` + `game/shared/terror/weapons/gascan.cpp` + `carriedprop.cpp` + `director.cpp` + `director_scavenge.cpp`), then ran `replacements/windows/validate_scavenge_physical_windows.py` on the zero-retail Windows scratch runtime (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary changes needed**):

- **Production entity/code inventory:**
  - `19` coop `weapon_scavenge_item_spawn` (`gascans_scavenge*`) spawn `13` live `weapon_gascan` (`CGasCan : CCarriedPropWeapon`) entities (`OnItemPickedUp` -> `@director` `GasCanTouched()`).
  - `point_prop_use_target` `pour_target` (`origin = (-4826, -3555, 70)`, `nozzle = gas_nozzle`, `FCAP_PROP_USE_GASCAN`); `CGasCan` requires `gascan_use_range = 65`, `gascan_use_tolerance = 0.1`, and `IN_USE | IN_ATTACK` held for `gas_can_use_duration = 2.0s`.
  - On completion, `CGasCan::OnActionComplete()` calls `TheDirector->IncrementScavengeTeamScore(TEAM_SURVIVOR, player)` -> `OnIncrementTeamScore()` -> `@director OnTeamScored` -> `DirectorScript.MapScript.LocalScript.GasCanPoured()` and fires `gascan_pour_completed`. (Source note: `director_scavenge.cpp:927` only decrements `m_nScavengeItemsRemaining` when `CTerrorGameRules::IsScavengeMode() == true` in PvP Scavenge; in Coop Finale `c1m4_atrium`, `GetScavengeItemsRemaining()` stays `13` while `GasCanPoured()` / `game_scavenge_progress_display` track coop progress and fire `relay_car_ready` on can #13.)
  - `relay_car_ready` fires `trigger_finale FinaleEscapeVehicleReadyForSurvivors` and enables `trigger_escape` (`trigger_multiple`, `entireteam=2`, `origin = (-4753.98, -3494, 48)`); when all 4 living survivors enter `trigger_escape`, `OnEntireTeamStartTouch` fires `relay_car_escape` -> `relay_endgame` -> `trigger_finale FinaleEscapeFinished` -> **`finale_win`**.
- **Exact Windows validation evidence (zero direct `GasCanPoured()` or `FinaleWon` calls):**
  - **13 / 13 real physical gascan pickups & pours:** Real Win32 `SendInput` `E` (`+use`) picked up each live `weapon_gascan` (`active_wep: weapon_pistol -> weapon_gascan`, `free_cans: 13 -> 12 -> ... -> 0`), and real Win32 `SendInput` hold `E` (`3.6s`) at `pour_target` completed all 13 pours (`active_wep: weapon_gascan -> weapon_pistol`, **`13x Game Event Fired: gascan_pour_completed`**).
  - **Automatic finale progression & win:** Production Director/map logic advanced custom finale stages (`stage 5`, `stage 6` with live **`tank_spawn`** / **`spawned_as_tank`** and `6..21` common infected), fired **`Game Event Fired: finale_vehicle_ready`** automatically after physical pour #13, and fired **`Game Event Fired: finale_win`** automatically after all 4 survivors entered `trigger_escape` (`(-4753, -3494, 72)`).
  - **Zero errors & live zero-retail audit:** **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**, live 32-bit Toolhelp audit during active scavenge: **`125` modules (`29` game, `0` retail `depot_551` hits)**.
- **Explicit evidence boundary:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1` during pours, finale trigger start (`ForceFinaleStart`), and survivor positioning next to each `weapon_gascan` / `pour_target` / inside `trigger_escape`.
  - **Real production gameplay:** All 13 physical gascan pickups (`+use`), carry-slot transitions, all 13 physical pours (`hold +use` on `pour_target`), all 13 `gascan_pour_completed` events and `GasCanPoured()` callbacks, automatic custom finale stage/Tank progression, automatic `relay_car_ready` -> `finale_vehicle_ready`, and `trigger_escape` -> `relay_car_escape` -> `relay_endgame` -> **`finale_win`**.
  - **Still outside scope:** Autonomous unaided player/bot pathfinding and live combat without `god 1` / teleportation.

---

## 15. Validated: Production Chapter-Transition (`c1m1_hotel -> c1m2_streets` & `c2m1_highway -> c2m2_fairgrounds`, `validate_chapter_transition_windows.py`)

Inventoried the production end-saferoom checkpoint and level-transition code (`c1m1_hotel.bsp` + `c2m1_highway.bsp` + `game/server/props.cpp` `CPropDoorRotatingCheckpoint` + `game/server/terror/changelevel.cpp` `InfoChangelevel`), then ran `replacements/windows/validate_chapter_transition_windows.py` on the zero-retail Windows scratch runtime (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary changes needed**):

- **Production entity/code inventory:**
  - `c1m1_hotel`: `info_changelevel` `c1m1_c1m2_changelevel` (`map = c1m2_streets`, `landmark = c1m1_c1m2_landmark` at `(2136, 4472, 1248)`), `prop_door_rotating_checkpoint` `checkpoint_entrance` (`models/props_doors/checkpoint_door_-02.mdl`, `origin = (1832, 4618, 1236.37)`, `angles = (0, 180, 0)`, `spawnpos = 2` open at `door_ang = (0, 270, 0)`, `m_eDoorState = 2`).
  - `c2m1_highway`: `info_changelevel` `c2m1_c2m2_changelevel` (`map = c2m2_fairgrounds`, `landmark = c2m1_c2m2_landmark` at `(-880, -2592, -1028)`), `prop_door_rotating_checkpoint` (`origin = (-972, -2436, -1031.73)`, `angles = (0, 180, 0)`, `spawnpos = 2` open at `door_ang = (0, 270, 0)`, `m_eDoorState = 2`, `OnClose -> director EndScript`).
  - `CPropDoorRotatingCheckpoint::OnDoorClosed()` (`props.cpp:8178`) finds the nearest `info_changelevel` and sends `CheckpointDoorClosed`. `InfoChangelevel::OnCheckpointDoorClosed()` (`changelevel.cpp:471`) collects all actors via `InfoChangelevelPlayerCollector` (verifying every living survivor is touching `info_changelevel` on a `SPAWN_CHECKPOINT` nav area, at least one human is inside, no zombies are inside, and `checkpoint->AreAllDoorsClosed()`), then fires **`map_transition`** and triggers **`Host_Changelevel`** with landmark-relative carry/reset.
- **Exact Windows transition evidence (zero direct `changelevel` console commands):**
  - **`c1m1_hotel -> c1m2_streets` (Dead Center):**
    - After chapter-1 intro cutscene release, all 4 survivors positioned inside the end saferoom (`human = (1888, 4574, 1188)`, `door_state = 2`).
    - Single real Win32 `SendInput` **`E`** (`+use`) closed the checkpoint door -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> `round_start_pre_entity` / `round_start` / `round_start_post_nav` -> **`Map: c1m2_streets`**.
    - Post-transition verification: `VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` ran on both maps; `CHAP_TRANS_STATE tag=post_transition map=c1m2_streets survivors=4 hp=100 active_wep=weapon_pistol left_safe=false`; `status`: `map : c1m2_streets at ( 2261, 5212, 510 )`, `# 2 1 "WinChapTrans" STEAM_1:1:19867237 ... active 20000 loopback`; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
    - Post-transition live 32-bit Toolhelp audit: **`125` modules (`29` game, `0` retail `depot_551` hits)**.
  - **`c2m1_highway -> c2m2_fairgrounds` (Dark Carnival):**
    - Same flow (`human = (-916, -2480, -1079)`, `door_state = 2`) -> single real Win32 `SendInput` **`E`** (`+use`) -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> `round_start_pre_entity` / `round_start` / `round_start_post_nav` -> **`Map: c2m2_fairgrounds`**.
    - Post-transition verification: `VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` ran on both maps; `CHAP_TRANS_STATE tag=post_transition map=c2m2_fairgrounds survivors=4 hp=100 active_wep=weapon_pistol left_safe=false`; `status`: `map : c2m2_fairgrounds at ( 1650, 2825, 66 )`, `# 2 1 "WinChapTrans" STEAM_1:1:19867237 ... active 20000 loopback`; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
    - Post-transition live 32-bit Toolhelp audit: **`125` modules (`29` game, `0` retail `depot_551` hits)**.
- **Explicit evidence boundary:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1`, and teleporting all 4 survivors into the end saferoom after the chapter-1 intro cutscene finishes.
  - **Real production gameplay:** Physical `+use` (`E`) closing `prop_door_rotating_checkpoint`, `CPropDoorRotatingCheckpoint::OnDoorClosed()` -> `InfoChangelevel::OnCheckpointDoorClosed()`, `SPAWN_CHECKPOINT` / survivor containment validation, automatic `map_transition`, `Host_Changelevel`, `round_start*` + `mapspawn.nut` / `anv_mapfixes.nut` initialization, survivor/bot continuity (`survivors=4`, `hp=100`, `active_wep=weapon_pistol`, `left_safe=false`), and zero-retail post-transition module state.
  - **Still outside scope:** Autonomous full-chapter traversal/combat, carrying non-default mid-chapter loot/damaged HP states across transitions, and multiplayer client reconnect across `Host_Changelevel`.

---

## 16. Validated: Two-Player Multiplayer Chapter-Transition Continuity (`c1m1_hotel -> c1m2_streets`, `validate_mp_chapter_transition_windows.py`)

Validated two-instance Windows zero-retail multiplayer chapter transition on `c1m1_hotel -> c1m2_streets` using `replacements/windows/validate_mp_chapter_transition_windows.py` (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary changes needed**):

- **Setup path (LAN direct-connect, explicitly distinguished from lobby UI):**
  - Host (`%TEMP%\l4d2-win-scratch-rt`): `WinHost` (`STEAM_1:1:19867136`, UDP `172.16.255.2:27015`), `+sv_lan 1 +map c1m1_hotel`.
  - Client (`%TEMP%\l4d2-win-scratch-rt2`): `WinClient` (`STEAM_1:0:19867137`, UDP `172.16.255.2:27006`), `+connect 172.16.255.2:27015` on `c1m1_hotel` only (**zero manual `connect` after transition**).
- **Exact multiplayer transition evidence (zero direct `changelevel`, zero manual reconnect):**
  - Pre-transition (`c1m1_hotel`): `MP_CHAP_STATE tag=pre_move map=c1m1_hotel survivors=4 humans=2 host_hp=100 host_wep=weapon_pistol client_hp=100 client_wep=weapon_pistol`; all 4 survivors (`WinHost`, `WinClient`, 2 bots) positioned in end saferoom (`host=(1888,4574,1188)`, `client=(2112,4472,1188)`, `door_state=2`).
  - Single real Win32 `SendInput` **`E`** (`+use`) on Host closed `checkpoint_entrance` -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> **`Map: c1m2_streets`** loaded automatically on **BOTH** Host and Client (`VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` on both chapters).
  - Post-transition session continuity (continuous userid `#6` and connection timer `00:33 -> 01:09`, zero disconnect/drop):
    - Host `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 01:26 33 0 active 20000 loopback` and `# 6 5 "WinClient" STEAM_1:0:19867137 01:09 79 0 active 20000 172.16.255.2:27006`.
    - Client `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 01:29 34 0 active 20000` and `# 6 5 "WinClient" STEAM_1:0:19867137 01:12 62 0 active 20000`.
    - Survivor/bot state: `survivors=4 humans=2 host_hp=100 host_wep=weapon_pistol client_hp=100 client_wep=weapon_pistol left_safe=false`.
  - **Post-transition Client -> Host movement replication on `c1m2_streets`:** Real Win32 `W` hold (`1.2s`) on Client displaced Client locally **`154.19` Hammer units** (`(2480.00, 5128.00, 510.03)` -> `(2396.79, 4998.19, 510.03)`) and replicated on Host server-side **`154.78` Hammer units** (`(2480, 5128, 448)` -> `(2396, 4998, 448)`).
  - **Zero errors & post-transition dual Toolhelp zero-retail audits:** Host **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**; Client **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**.
- **Evidence boundary & remaining gaps:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1`, and server-side positioning of all 4 survivors into the `c1m1_hotel` end saferoom.
  - **Real production behavior:** UDP listen-server multiplayer signon, real `+use` (`E`) checkpoint door closure, `InfoChangelevel` 4-survivor (2 human + 2 bot) containment check, `map_transition`, `Host_Changelevel`, automatic Client map transition without reconnect, continuous SteamID/userid/bot ownership, and post-transition Client -> Host movement replication.
  - **Still outside scope:** Lobby-UI-originated session transition (vs LAN direct-connect), non-default mid-chapter loadout/damaged-HP carry across multiplayer transitions, and Linux two-instance multiplayer transition regression.

---

## 17. Validated: Lobby-UI-Originated Session Continuity Across `Host_Changelevel` (`c1m1_hotel -> c1m2_streets`, `validate_lobby_chapter_transition_windows.py`)

Validated full game-UI lobby-originated session & reservation continuity across `Host_Changelevel` (`c1m1_hotel -> c1m2_streets`) on the zero-retail Windows scratch runtimes using `replacements/windows/validate_lobby_chapter_transition_windows.py` (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary changes needed**):

- **100% real game-UI lobby setup (zero `connect` commands anywhere):**
  - Host (`WinHost STEAM_1:1:19867136`): `Play Campaign` -> `Play With Friends` -> `Create New Campaign Lobby` -> `Public Game` + `Local Server` -> `CREATE LOBBY`.
  - Client (`WinClient STEAM_1:0:19867137`): `Play Campaign` -> `Quick Match` (production `CMatchSearcher` discovery & join).
  - Host clicked `START THE GAME` -> both instances loaded `c1m1_hotel` on the lobby-reserved listen server (**`-> Reservation cookie 18400009f6c39b1: reason netsupport`**).
- **Explicit proof boundary (`sv_cheats 0` production enforcement):**
  - Verified live on the lobby-launched listen server: **`"sv_cheats" = "0"`** (production lobby security intentionally blocks `setpos`, `god`, and `script_execute`; we did NOT weaken production server rules). `CChangeChapterIssue::CanCallVote` (`terrorvoteissues.cpp:606`) also restricts `callvote ChangeChapter` to Survival/Scavenge modes.
  - Because cheat-assisted saferoom teleportation is unavailable under `sv_cheats 0` and autonomous 5-floor traversal is an automation boundary (not a runtime/network/session failure), this harness triggers `Host_Changelevel` via the legitimate non-cheat Host console command `changelevel c1m2_streets` (while the real `+use` checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel` trigger was already proven in Sections 15–16).
- **Exact lobby-session continuity evidence across `Host_Changelevel` (zero manual reconnect):**
  - Host `changelevel c1m2_streets` -> **`---- Host_Changelevel ----`** -> **`Map: c1m2_streets`** loaded automatically on **BOTH** Host and Client (`VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` on both chapters).
  - Continuous SteamIDs, userids (`#2`, `#3`), and connection timers across map change (zero disconnect/drop/reservation rejection):
    - Host `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 00:22 -> 00:47 -> 00:55 active 20000 127.0.0.1:27005` + `# 3 2 "WinClient" STEAM_1:0:19867137 00:22 -> 00:47 -> 00:55 active 20000 172.16.255.2:27006`.
    - Client `status`: `# 2 1 "WinHost" STEAM_1:1:19867136 00:24 -> 00:50 active 20000` + `# 3 2 "WinClient" STEAM_1:0:19867137 00:24 -> 00:49 active 20000`.
  - **Post-transition Client replication on `c1m2_streets`:** Real Win32 `W` hold (`2.0s`) displaced Client **`100.26` Hammer units** (`(2479.41, 5051.72, 510.03)` -> `(2519.97, 4960.03, 510.03)`), and Client `say lobby_chap_trans_ok` replicated verbatim to Host (`WinClient :  lobby_chap_trans_ok`).
  - **Zero errors & post-transition dual Toolhelp zero-retail audits:** Host **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**; Client **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**.
- **Remaining gaps:** Autonomous unaided full-chapter traversal under `sv_cheats 0` to reach the end saferoom door in a live lobby session, and the matching Linux lobby-UI-originated transition regression.

---

## 18. Validated: Two-Player Non-Default Campaign Carry-State Preservation (`c1m1_hotel -> c1m2_streets`, `validate_carry_state_windows.py`)

Validated production `PlayerSaveData::Save` / `PlayerSaveData::Restore` (`game/server/terror/playerchangelevel.cpp`) across a real `+use` (`E`) checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel` transition on two-instance Windows LAN scratch runtimes (`server.dll` unchanged from `d4fcc45`: `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`, **zero binary changes needed**):

- **Pre/Post Carry-State Evidence (zero direct `changelevel`, zero manual `connect` after transition, zero post-transition mutation):**

| Player / Identity | Field | Pre-Transition (`c1m1_hotel`) | Post-Transition (`c1m2_streets`) | Notes |
|---|---|---|---|---|
| `WinHost` (`char=0`, `STEAM_1:1:19867136`, `#2`) | Perm HP / Temp HP | `47` / `25.00` | `47` / `20.71` (`19.10` post-move) | Exact perm HP; temp HP preserved with live `0.27 HP/s` production decay |
| `WinHost` | Slot 0 (Primary) | `weapon_rifle_ak47` (`clip=23, res=180`) | `weapon_rifle_ak47` (`clip=23, res=180`) | Exact weapon, clip, reserve ammo |
| `WinHost` | Slot 1 (Secondary) | `weapon_pistol_magnum` (`clip=6`) | `weapon_pistol_magnum` (`clip=5`) | Exact weapon; 1 round fired by post-load focus click |
| `WinHost` | Slots 2 / 3 / 4 | `weapon_molotov` / `weapon_first_aid_kit` / `weapon_pain_pills` | `weapon_molotov` / `weapon_first_aid_kit` / `weapon_pain_pills` | All 3 slots exact |
| `WinClient` (`char=2`, `STEAM_1:0:19867137`, `#3`) | Perm HP / Temp HP | `63` / `18.00` | `63` / `13.82` (`12.22` post-move) | Exact perm HP; temp HP preserved with live `0.27 HP/s` production decay |
| `WinClient` | Slot 0 (Primary) | `weapon_autoshotgun` (`clip=7, res=42`) | `weapon_autoshotgun` (`clip=7, res=42`) | Exact weapon, clip, reserve ammo |
| `WinClient` | Slot 1 (Secondary) | `weapon_pistol_magnum` (`clip=5`) | `weapon_pistol_magnum` (`clip=5`, `4` post-click) | Exact weapon & clip |
| `WinClient` | Slots 2 / 3 / 4 | `weapon_pipe_bomb` / `weapon_defibrillator` / `weapon_adrenaline` | `weapon_pipe_bomb` / `weapon_defibrillator` / `weapon_adrenaline` | All 3 slots exact |

- **Post-transition continuity, movement replication & zero-retail audits:**
  - `Game Event Fired: map_transition` -> `---- Host_Changelevel ----` -> `Map: c1m2_streets` on BOTH Host and Client (`survivors=4 humans=2 left_safe=false`, continuous userids `#2`/`#3`, timers `00:45 -> 01:21` and `00:33 -> 01:09`).
  - Real Win32 `W` hold on Client displaced Client **`22.72` Hammer units** locally and replicated **`22.67` Hammer units** on Host (`(2512,4975,448)` -> `(2495,4960,448)`).
  - Host: **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**; Client: **`0` VScript / `0` sound / `0` crashes**, **`124` modules (`28` game, `0` retail)**.
- **Remaining gaps:** Dead-survivor 50-HP checkpoint respawn path (`playerchangelevel.cpp:1889`), weapon upgrade-pack ammo (incendiary/explosive/laser), and matching Linux carry-state regression.

---

## 19. Validated: Phase 1 Cross-Machine LAN Lobby Discovery & Cross-OS Windows <-> WSL2 Linux Quick Match (`steam_api.dll`)

Ported the Phase 1 LAN-only `ISteamMatchmaking009` backend (`replacements/steam/steam_lan_matchmaking.h`, `steam_matchmaking_l4d2.h`, `steam_api_l4d2.cpp`, `steam_platform_compat.h`, `build.ps1` with `ws2_32.lib` and Win32 `SIO_GET_INTERFACE_LIST` per-interface directed broadcast enumeration) to Win32 (`steam_api.dll` only — **zero changes** to `engine`, `server`, `client`, or `matchmaking`; internet/WAN/server-browser/invite/cloud/workshop/stats remain fail-closed; canonical `windows` untouched).

- **Rebuilt Win32 Artifact (`steam_api.dll`, MSVC 2010 `/O2 /MT`, zero warnings):**
  - Size: **`265,728` bytes**
  - SHA-256: `8750d1638d83b3e0fe2cce8c920331699a5f22840af49856908569a57805c445`
- **1. Windows `lan_only`, Legacy `file_only`, and Cross-OS ABI Proof (`replacements/steam/validate_lan_matchmaking_windows.py`):**
  - **Windows `lan_only` ABI:** Full `ISteamMatchmaking009` lifecycle (`CreateLobby`, filtered `RequestLobbyList`, pre-join `GetLobbyData`, `JoinLobby`, `LobbyChatUpdate_t(Entered)`, `SetLobbyMemberData`, live `SetLobbyData`, bidirectional binary `SendLobbyChatMsg` with edge bytes `0x00,0x0A,0x0D,0x7F,0x80,0xFE,0xFF` exact `14 B` & `13 B` match, `SetLobbyGameServer` -> `LobbyGameCreated_t`, `LeaveLobby` -> `LobbyChatUpdate_t(Left)`), **`host_lobby_files=0 client_lobby_files=0`**.
  - **Windows `file_only` regression:** Identical full lifecycle via shared directory, **`0` remaining lobby files**.
  - **Cross-OS ABI (`Windows Host 172.29.192.1 <-> WSL2 Linux Client 172.29.192.82`, `lan_only`, `0` shared lobby files):** Full lifecycle passed across distinct OSes & IPv4s; WSL2 `eth0` `AF_PACKET` capture recorded `1` UDP `L4D2_LAN_QUERY` (`172.29.192.82 -> 172.29.207.255:27045`, `ttl=1`, `16 B`), `1` UDP `L4D2_LAN_OFFER` (`172.29.192.1:27045 -> 172.29.192.82`, `ttl=1`, `133 B`), and `13` TCP `L4TC` frames (`types 1,2,3,4,5,6,8,10,11`).
- **2. Real Windows Game-UI `lan_only` Quick Match (`replacements/windows/validate_lan_lobby_crossos_windows.py`):**
  - Two live zero-retail `left4dead2.exe` instances (`L4D2_LAN_MM_MODE=lan_only`, **`lobby_files: host=0 client=0`**, **zero manual `connect`**): Host created Public + Local Server lobby -> Client joined via `Play Campaign -> Quick Match` -> Host clicked `START THE GAME` -> both loaded `c1m1_hotel` (`20.0s`), Host `status` showed `WinLanUIHost` + `WinLanUIClient` active, Client movement **`2395.53` Hammer units**, `say win_lan_only_ok` replicated to Host, dual Toolhelp audits **`125` modules (`29` game, `0` retail)** on both PIDs.
- **3. Full Live Cross-OS Game-UI Proof: Windows Host (`172.29.192.1` / `172.16.255.2`) <-> WSL2 Linux Client (`172.29.192.82`, Xvfb `:95`) (`replacements/windows/validate_lan_lobby_crossos_windows.py`):**
  - Distinct OSes, distinct IPv4 addresses, `L4D2_LAN_MM_MODE=lan_only`, **`win_host_lobby_files=0`, `linux_client_lobby_files=0`**, **zero manual `connect`**.
  - Windows Host (`left4dead2.exe`) created Public + Local Server lobby via Win32 UI -> WSL2 Linux Client (`hl2_linux`) discovered & joined via real X11 `Play Campaign -> Quick Match` -> Windows Host clicked `START THE GAME` -> WSL2 Linux Client loaded `c1m1_hotel` (`50.0s`).
  - Live Windows Host `status` confirmed both active: `# 2 1 "WinCrossHost" STEAM_1:1:19867386 active` + `# 3 2 "LinuxCrossClient" STEAM_1:0:19867387 active 172.16.255.2:54038`.
  - Linux Client `W` movement **`2433.11` Hammer units**, `say crossos_lan_ok` replicated to Windows Host (`chat_replicated=True`), Windows Host **`0` VScript / `0` sound errors**, dual zero-retail audits: Windows Host Toolhelp **`125` modules (`29` game, `0` retail)** + Linux Client `/proc/<pid>/maps` **`140` mappings (`27` game, `0` retail)**.
  - **Raw `AF_PACKET` capture on WSL2 `eth0`:** `1` UDP `L4D2_LAN_QUERY` (`172.29.192.82:58780 -> 172.29.207.255:27045`, `ttl=1`, `16 B`), `1` UDP `L4D2_LAN_OFFER` (`172.29.192.1:27045 -> 172.29.192.82:58780`, `ttl=1`, `837 B`), **`59` TCP `L4TC` frames** (`172.29.192.82:44992 <-> 172.29.192.1:60855`), **`1` UDP `C2S_CONNECT`**, and **`209` Client->Host + `939` Host->Client UDP game packets**.
- **4. Post-Rebuild Windows Regressions:**
  - `validate_lan_mp_windows.py` (2-player direct-connect): **PASS** (`49.52` Hammer units, `10` `weapon_fire`, `0` VScript/sound errors, `124` modules / `0` retail on both PIDs).
  - `validate_lobby_ui_windows.py` (legacy file-mode Windows Game UI): **PASS** (`21.0s` load, `117.45` Hammer units, `chat_say=True`, `0` VScript/sound errors, `125` modules / `0` retail on both PIDs).
- **Operational note & remaining limitations:**
  - **Multi-homed Windows Host `+ip`:** Passing `+ip <if_ip>` to a listen-server Host restricts `NS_SERVER` to that IP and prevents the Host's own local client from connecting to `127.0.0.1:27015`; leave `+ip` unset so `NS_SERVER` binds `0.0.0.0:27015`.
  - **Remaining limitations:** Windows Firewall was disabled in this VM (production Windows hosts need inbound allow rules for UDP `27045`, ephemeral TCP lobby port or `L4D2_LAN_MM_TCP_PORT`, and UDP `27015`); Phase 2 `ISteamMatchmakingServers002::RequestLANServerList` (`A2S_INFO`) remains optional/unimplemented.

---

## 20. Validated: Reverse Cross-OS LAN Quick Match — WSL2 Linux Host (`172.29.192.82`) -> Windows Client (`172.29.192.1`) (`validate_lan_lobby_linux_host_win_client.py`)

Closed the reverse cross-OS direction AND caught/fixed a real Winsock2 non-blocking `connect()` compatibility bug in `replacements/steam/steam_lan_matchmaking.h`:

- **Real Winsock2 Compatibility Fix (`steam_lan_matchmaking.h`):**
  - On Winsock2, calling `send()`/`recv()` on a non-blocking TCP socket while `connect()` is still in progress across a real remote peer returns `WSAENOTCONN` (`10057`), not `WSAEWOULDBLOCK` (`10035`), which previously caused `FlushTx()` to close the socket before the 3-way handshake completed.
  - Added `m_clientConnecting` state in `ConnectClientTcp()` / `PollClientTcp()` that completes non-blocking TCP connect cleanly via `select(..., &wfds, &efds, &tv0)` + `getsockopt(..., SOL_SOCKET, SO_ERROR, ...)` before calling `FlushTx()`/`DrainRx()`.
  - Rebuilt Win32 `steam_api.dll` (MSVC 2010 `/O2 /MT`, zero warnings): **`266,240` bytes**, `sha256: e7bce17b914dd9e4028d2a6f4a9e550366d2ae3f9337047795e60e4ac13cfa15`.
- **Host `/etc/hosts` Configuration (zero engine edits):**
  - Stock WSL2/Debian/Ubuntu `/etc/hosts` maps `$(hostname)` (`devinbox`) to `127.0.1.1`. The harness temporarily mapped `172.29.192.82 devinbox.localdomain devinbox` in `/etc/hosts` (restored verbatim in `finally:`), so `engine.so` `NET_GetLocalAddress()` advertised `172.29.192.82:27015` while binding `0.0.0.0:27015`. Required on real Linux listen-server hosts whenever `/etc/hosts` maps `$(hostname)` to `127.0.1.1`.
- **Full Live Reverse Cross-OS Game-UI Evidence (`L4D2_LAN_MM_MODE=lan_only`, `linux_host_lobby_files=0`, `win_client_lobby_files=0`, zero manual `connect`, zero `L4D2_LAN_BROADCAST_IP` override):**
  - WSL2 Linux Host (`hl2_linux`, `172.29.192.82`, Xvfb `:94`) created Public + Local Server lobby via real X11 UI -> Windows Client (`left4dead2.exe`, `172.29.192.1`) auto-discovered it via Win32 `WSAIoctl(SIO_GET_INTERFACE_LIST)` directed broadcast + real Win32 UI `Play Campaign -> Quick Match` -> Linux Host clicked `START THE GAME` -> both loaded `c1m1_hotel` (`60.0s`).
  - Live `status` on BOTH OSes confirmed active session continuity:
    - Linux Host `status`: `# 2 1 "LinuxRevHost" STEAM_1:1:19867436 00:36 active 127.0.0.1:27005` + `# 3 2 "WinRevClient" STEAM_1:0:19867437 00:36 active 172.29.192.1:27006`.
    - Windows Client `status`: `# 2 1 "LinuxRevHost" STEAM_1:1:19867436 00:35 active` + `# 3 2 "WinRevClient" STEAM_1:0:19867437 00:35 active`.
  - Windows Client `W` movement displacement: **`2433.84` Hammer units**, `say rev_crossos_lan_ok` replicated to Linux Host (`chat_rep=True`), **`0` VScript / `0` sound / `0` crash errors** on BOTH OSes.
  - Dual zero-retail audits: Linux Host `/proc/<pid>/maps` **`140` mappings (`27` game, `0` retail)** + Windows Client Toolhelp **`125` modules (`29` game, `0` retail)**.
  - **WSL2 `eth0` `AF_PACKET` capture:** `1` UDP `L4D2_LAN_QUERY` (`172.29.192.1:54750 -> 172.29.207.255:27045`, `ttl=1`, `16 B`), `1` UDP `L4D2_LAN_OFFER` (`172.29.192.82:27045 -> 172.29.192.1:54750`, `ttl=1`, `837 B`), **`58` TCP `L4TC` frames** (`172.29.192.1:60873 <-> 172.29.192.82:38345`), **`1` UDP `C2S_CONNECT`** (`172.29.192.1 -> 172.29.192.82:27015`), and **`870` Client->Host + `396` Host->Client UDP game packets**.
- **Post-Rebuild Regressions:** `validate_lan_matchmaking_windows.py` (`win_lan_only_abi`, `win_file_only_regression`, forward Cross-OS ABI) + reverse Cross-OS ABI (`LinH -> WinC`): **ALL PASS (`0` regressions)**.

---

## 21. Validated: Full 57/57 Campaign Map Matrix & Carry-State Edge Cases (Dead 50-HP Respawn + Upgrade-Pack Ammo)

- **1. Remaining 42 Intermediate & DLC Campaign Maps (`replacements/windows/validate_campaign_matrix_windows.py --remaining`):**
  - Extended the 15-map opening/finale matrix to all **42 remaining intermediate and DLC chapters** across all 14 official campaigns (`c1m2–c1m3`, `c2m2–c2m4`, `c3m2–c3m3`, `c4m2–c4m4`, `c5m2–c5m4`, `c6m2`, `c7m1–c7m3`, `c8m2–c8m5`, `c9m1–c9m2`, `c10m1–c10m5`, `c11m1–c11m5`, `c12m1–c12m5`, `c13m1–c13m4`).
  - **Result: `42/42` PASS (`57/57` total playable official campaign chapters PASS on Windows)** — `42/42` booted (`10.0–18.1s`), **`0` crashes**, **`0` VScript errors**, **`0` missing sounds**, **`42/42` active NextBot**, **`42/42` active `mapspawn.nut` / `anv_mapfixes.nut`**, and **`42/42` zero-retail Toolhelp audits (`125` modules, `29` game, `0` retail)**. Zero binary changes needed (`server.dll` unchanged at `8,926,720 B`, `sha256: 61ae83a4d24f5600e5e60bf969bcc983cb460ce15d6d404ae83a54ab0a9c681d`; `steam_api.dll` unchanged at `266,240 B`, `sha256: e7bce17b914dd9e4028d2a6f4a9e550366d2ae3f9337047795e60e4ac13cfa15`).
- **2. Carry-State Edge Cases Across Real `+use` Checkpoint Transition (`c1m1_hotel -> c1m2_streets`, `replacements/windows/validate_carry_edge_cases_windows.py`):**
  - Deployed real `upgrade_ammo_incendiary` and `upgrade_ammo_explosive` pack entities in the saferoom (`EDGE_DEPLOYED inc_pack=upgrade_ammo_incendiary exp_pack=upgrade_ammo_explosive`), applied upgrades via pack `Use` + partial upgraded ammo, killed both human `WinClient` and bot `Coach` before closing the checkpoint door via real Win32 `'E'` (`+use`), and audited all 4 survivors on `c1m2_streets` (zero direct `changelevel`, zero post-transition mutation, zero binary fixes needed):
    - **`WinHost` (alive):** `weapon_rifle_ak47` (`upg=5 [INCENDIARY_AMMO | LASER_SIGHT]`, `clip=27, uammo=27`) + `slot3=weapon_upgradepack_incendiary` -> preserved as **`upg=5, clip=26, uammo=26`** (1 live incendiary round fired by focus click; decremented to `25` on next click) + **`slot3=weapon_upgradepack_incendiary`**.
    - **`Rochelle` (`bot_alive`):** `weapon_autoshotgun` (`upg=2 [EXPLOSIVE_AMMO]`, `clip=7, uammo=7`) + `slot3=weapon_upgradepack_explosive` -> preserved **exact**: **`upg=2, clip=7, uammo=7`** + **`slot3=weapon_upgradepack_explosive`**.
    - **`WinClient` (human, dead pre-close `life=1`):** respawned ALIVE at **exact `50` HP (`temp_hp=0.00`)** and replicated **`90.75` local / `93.64` Host Hammer units** of `'W'` movement.
    - **`Coach` (`bot_dead`, dead pre-close `life=1`):** respawned ALIVE at **exact `50` HP (`temp_hp=0.00`)**.
    - **`0` VScript / `0` sound / `0` crash errors**; dual Toolhelp audits **`116` modules (`28` game, `0` retail)** on both PIDs.












