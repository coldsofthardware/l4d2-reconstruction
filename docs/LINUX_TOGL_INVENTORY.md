# Linux `libtogl.so` Inventory & Feasibility Analysis

Evidence-based inventory of `libtogl.so` in Left 4 Dead 2 (`3kh0/left-4-dead-2` reference tree, Linux x86/i386) and replacement strategy for the proprietary-runtime elimination plan.

## Executive Verdict

**`libtogl.so` is NOT a hard proprietary blocker.**

- **Recommended strategy:** **Build `libtogl.so` from source using Valve's MIT-licensed [`ValveSoftware/ToGL`](https://github.com/ValveSoftware/ToGL) (`7b64367f0e67b29bdc3343f43e440059c591216b`)** adapted to L4D2's `public/togl/linuxwin/` headers.
- Every single one of the **10 core TOGL `.cpp` translation units** present in the shipped `libtogl.so` `.symtab` (`STT_FILE`) exists in full source form in `ValveSoftware/ToGL` under the MIT-equivalent *TOGL Code License* (2011–2014 Valve Corporation), and all **16/16 header files** in `public/togl/linuxwin/` match 1-to-1 with minimal code deltas.
- **Estimated complexity:** Low-to-moderate (**1–2 engineering days** on a Linux x86/multilib build host) — reconcile the small header delta, add `togl.vpc` linking `tier1`/`tier2`/`mathlib`, compile 32-bit `libtogl.so`, and validate against Linux `launcher.so` + `shaderapidx9.so`.

---

## 1. Which Linux Binaries Depend on `libtogl.so`

### VPC Build Graph (`$ImpLib togl` & `DX_TO_GL_ABSTRACTION`)

Searching all `.vpc` files in `left-4-dead-2` for `togl` and `DX_TO_GL_ABSTRACTION` yields exactly **3 link consumers** and **1 shared base script**:

| Target | VPC Path | Relationship |
|---|---|---|
| `shaderapidx9.so` | `materialsystem/shaderapidx9/shaderapidx9.vpc` (lines 24, 142) | **Hard link (`$ImpLib togl`)** + defines `GL_GLEXT_PROTOTYPES;DX_TO_GL_ABSTRACTION` under `$GL`. Primary consumer of D3D9 + TOGL extensions. |
| `launcher.so` | `launcher/launcher.vpc` (line 93) | **Hard link (`$ImpLib togl`)** via `appframework` (`sdlmgr.cpp`). Calls `GetOpenGLEntryPoints`, `ClearOpenGLEntryPoints`, and uses `COpenGLEntryPoints *gGL` for SDL2 GL context setup & FBO backbuffer blit. |
| `appframework.a` (static) | `appframework/appframework.vpc` (line 49) | Declares `$ImpLib togl` for executables/DLLs that link `appframework` (`launcher.so` and GUI tools). |
| `source_video_base.vpc` | `vpc_scripts/source_video_base.vpc` (line 43) | Propagates `GL_GLEXT_PROTOTYPES;DX_TO_GL_ABSTRACTION` under `$GL` to video/shader projects. |

### Other Shipped Linux `.so` Files & Dedicated Server

- Scanning `DT_NEEDED` across every `.so` in `lib/public/linux32/` confirms **zero** other shipped prebuilt libraries (`libMiles.so`, `libSDL2`, `libsteam_api.so`, etc.) link `libtogl.so`.
- **`srcds_linux` / `dedicated.so`** does **not** link `libtogl.so` and does not define `DX_TO_GL_ABSTRACTION`. Headless Linux dedicated server boot has zero TOGL dependency.
- Game logic modules (`client.so`, `server.so`, `engine.so`, `materialsystem.so`, `vphysics.so`, `vgui2.so`, `gameui.so`, `matchmaking.so`) do **not** directly link `libtogl.so`; they talk to `materialsystem.so` -> `shaderapidx9.so`.

---

## 2. Static ELF Evidence (`lib/public/linux32/libtogl.so`)

Inspected `lib/public/linux32/libtogl.so` (3,933,801 bytes):

- **Format:** `ELF 32-bit LSB shared object, Intel 80386, version 1 (SYSV), dynamically linked, BuildID[sha1]=68d1af893e811131610f7a1fabbb9d682518cb55, with debug_info, not stripped`
- **`DT_SONAME`:** *(none)*
- **`DT_NEEDED`:** `libtier0.so`, `libvstdlib.so`, `libm.so.6`, `libdl.so.2`, `libstdc++.so.6`, `libpthread.so.0`, `ld-linux.so.2`, `libc.so.6`
  - Notably does **not** directly link `libGL.so.1`; OpenGL entrypoints are resolved dynamically via `GetOpenGLEntryPoints(GLFuncQueryFn)` using `SDL_GL_GetProcAddress` in `appframework/sdlmgr.cpp`.
- **Dynamic symbol counts:** **283 exported** global/weak symbols (37 non-mangled C/global + 246 mangled C++), **152 imported** undefined symbols (standard libc/libm/libpthread/libdl/libstdc++ plus 18 `libtier0.so`/`libvstdlib.so` helpers: `CommandLine_Tier0`, `KeyValuesSystem`, `Msg`/`DevMsg`/`Warning`/`Error`/`ConMsg`/`ConColorMsg`/`DevWarning`, `Plat_FloatTime`/`Plat_DebugString`/`Plat_GetCommandLineA`/`Plat_IsInDebugSession`, `GetCPUInformation`, `ThreadGetCurrentId`/`ThreadSleep`, `CThreadFastMutex::Lock`).

### Core Translation Units (`STT_FILE` in `.symtab`)

All 10 TOGL-specific source files compiled into `libtogl.so` (excluding `tier1`/`tier2`/`mathlib`/CRT):

1. `dxabstract.cpp` — Direct3D 9 interfaces (`IDirect3D9`, `IDirect3DDevice9`, buffers, textures, surfaces, shaders, queries) + D3DX math helpers
2. `dx9asmtogl2.cpp` — Direct3D 9 SM2/SM3 shader bytecode -> GLSL translator
3. `glmgr.cpp` — `GLMContext` OpenGL state/draw/FBO manager
4. `glmgrbasics.cpp` — GL format tables, enum decoders, basic helpers
5. `glentrypoints.cpp` — `COpenGLEntryPoints` dynamic loader (`GetOpenGLEntryPoints`, `ClearOpenGLEntryPoints`)
6. `cglmbuffer.cpp`, `cglmfbo.cpp`, `cglmprogram.cpp`, `cglmquery.cpp`, `cglmtex.cpp` — OpenGL object wrappers

### Export Surface Breakdown (283 Exported `.dynsym` Symbols)

#### A. Hard-Required C/Global Exports (Boot + Render)

- **Lifecycle & Context:** `ToGLConnectLibraries`, `ToGLDisconnectLibraries`, `GetOpenGLEntryPoints`, `ClearOpenGLEntryPoints`, `Direct3DCreate9`, `toglGetClientRect`
- **D3DX Math / Matrix Stack (used by `shaderapidx9`):** `D3DXCreateMatrixStack`, `D3DXMatrixIdentity`, `D3DXMatrixMultiply`, `D3DXMatrixInverse`, `D3DXMatrixTranspose`, `D3DXMatrixTranslation`, `D3DXMatrixOrthoOffCenterRH`, `D3DXMatrixPerspectiveRH`, `D3DXMatrixPerspectiveOffCenterRH`, `D3DXVec3TransformCoord`, `D3DXVec4Transform`, `D3DXVec4Normalize`, `D3DXPlaneNormalize`, `D3DXPlaneTransform`, `D3DXGetPixelShaderProfile`, `D3DXCompileShader`

#### B. Optional / Debug / Dead Exports

- `GLMDecode` — referenced in `appframework/sdlmgr.cpp:99` inside `CheckGLError()`, which returns immediately on line 89 (`return;` dead code).
- `GLMKnob`, `GLMKnobToggle`, `GLMBeginPIXEvent`, `GLMEndPIXEvent`, `D3DPERF_SetOptions` — profiling/debug hooks; non-fatal if no-op.
- `CreateInterface`, `s_pInterfaceRegs`, `cvar`, `g_pCVar` — standard Source `tier1` ConVar/interface boilerplate.

#### C. Hard-Required C++ Class Exports (246 Symbols)

| Class / Group | Exported Symbols | Key Non-Standard / TOGL-Specific Methods |
|---|---|---|
| `IDirect3DDevice9` | 94 | Standard D3D9 draw/state/resource creation plus TOGL fast-path methods (`SetSamplerStatesNonInline`, `SetStreamSourceNonInline`, `SetVertexShaderConstantFNonInline`, `SetPixelShaderConstantFNonInline`, `SetMaxUsedVertexShaderConstantsHintNonInline`, `LinkShaderPair`, `QueryShaderPair`, `SaveGLState`, `RestoreGLState`, `AcquireThreadOwnership`, `ReleaseThreadOwnership`) |
| `IDirect3D9` | 16 | `CreateDevice`, adapter/mode/format/caps enumeration |
| `IDirect3DTexture9` / `Base` / `Cube` / `Volume` / `Surface` | 44 | Lock/unlock, surface level access, refcounting |
| `IDirect3DVertexBuffer9` / `IndexBuffer9` | 19 | Lock/unlock, discard/nooverwrite streaming |
| `IDirect3DVertexDeclaration9` / `VertexShader9` / `PixelShader9` | 18 | SM2/SM3 shader creation & binding |
| `IDirect3DQuery9` | 8 | Occlusion & event queries |
| `ID3DXMatrixStack`, `ID3DXBuffer`, `D3DXMATRIX`/`VECTOR`/`PLANE`, `IUnknown`/`IDirect3DResource9` | 47 | Matrix stack & COM base RTTI/vtables |

---

## 3. Runtime Boot & Map-Load Dependency

1. **Client (`left4dead2_linux` -> `launcher.so` -> `shaderapidx9.so`):**
   - `appframework/sdlmgr.cpp:681` calls `gGL = GetOpenGLEntryPoints(VoidFnPtrLookup_GlMgr)` during SDL2 window/GL context creation, then immediately invokes `gGL->glGenFramebuffersEXT`, `gGL->glViewport`, `gGL->glScissor`, `gGL->glClear`, and later `gGL->glBlitFramebufferEXT` on every frame present.
   - `materialsystem/shaderapidx9/shaderdevicedx8.cpp:157-163` calls `gGL = ToGLConnectLibraries(factory)` and `m_pD3D = Direct3DCreate9(D3D_SDK_VERSION)` inside `CShaderDeviceMgrDx8::Connect()`.
   - **If `libtogl.so` is absent:** dynamic loader fails to load `launcher.so` and `shaderapidx9.so` before `main` completes.
   - **If `libtogl.so` is stubbed:** `GetOpenGLEntryPoints` returning `NULL` crashes on `gGL->glGenFramebuffersEXT` in `sdlmgr.cpp:702`; `Direct3DCreate9` returning `NULL` aborts `CShaderDeviceMgrDx8::Connect()` with `"Failed to create D3D9!"`.
   - **Conclusion:** Linux client boot and map load **strictly require** a functional `libtogl.so` (or a replacement rendering stack).
2. **Dedicated server (`srcds_linux`):** Does **not** load `libtogl.so`, `launcher.so`, or `shaderapidx9.so`. Boots and runs maps without TOGL.

---

## 4. Upstream `ValveSoftware/ToGL` Comparison & Strategy

Cloning [`https://github.com/ValveSoftware/ToGL`](https://github.com/ValveSoftware/ToGL) (`7b64367f0e67b29bdc3343f43e440059c591216b`, MIT-style *TOGL Code License*) and diffing `public/togl/linuxwin/` against `left-4-dead-2/public/togl/linuxwin/`:

- **File-set match:** 16/16 headers match (`Only in L4D2: []`, `Only in ValveSoftware/ToGL: []`), and all 10 core `.cpp` files in `libtogl.so` are present in `togl/linuxwin/`.
- **Header delta:** Every file in `ValveSoftware/ToGL` adds a 22-line license header; stripping that leaves tiny real code deltas:
  - `cglmbuffer.h`, `cglmfbo.h`, `glmgrext.h`: **1 line** each
  - `cglmprogram.h`, `cglmquery.h`, `glmdebug.h`, `glbase.h`: **3–6 lines** each
  - `dxabstract.h` (1,414 lines): **+36 / -16** (~14 functional lines)
  - `glentrypoints.h` (377 lines): **+60 / -33** (~27 functional lines)
  - `glfuncs.h` (235 lines): **+28 / -0** (6 additional GL entrypoints)
  - `glmgr.h` (2,259 lines): **+173 / -80** (~150 functional lines)

### Options Evaluated

| Option | Feasibility | Effort | Trade-offs |
|---|---|---|---|
| **1. Build `libtogl.so` from MIT `ValveSoftware/ToGL` (Recommended)** | **High** | **1–2 days** | 100% ABI-compatible with L4D2 `shaderapidx9.so` and `launcher.so`; zero renderer/SDL rewrite; MIT-licensed source; keeps SM2/SM3 `dx9asmtogl2.cpp` intact. |
| **2. Replace with DXVK-native (`d3d9` -> Vulkan)** | Medium | 1–2 weeks | Eliminates OpenGL & `dx9asmtogl2`, better modern GPU performance, **but** requires rewriting `appframework/sdlmgr.cpp` (to drop `COpenGLEntryPoints` / `glBlitFramebufferEXT`) and adapting `shaderapidx9` away from TOGL's `*NonInline` / `LinkShaderPair` / `SaveGLState` extensions. Worth considering only *after* Linux baseline boots. |
| **3. Reimplement narrow TOGL shim from scratch** | Not viable | Months | Requires reimplementing 94 `IDirect3DDevice9` methods + a full D3D9 SM2/SM3 bytecode-to-GLSL compiler (`dx9asmtogl2.cpp` is ~120 KB of intricate register/swizzle/centroid/shadow-sampler lowering). |
| **4. Treat as hard proprietary blocker** | Unnecessary | — | Disproved by MIT-licensed `ValveSoftware/ToGL` matching all 10 translation units and 16/16 headers. |

---

## 5. Validation Plan (Next Implementation Milestone)

When Linux build work begins on an x86/multilib Linux host:

1. Vendor/overlay MIT `ValveSoftware/ToGL` (`7b64367`) under `overlay/togl/linuxwin/` with its `LICENSE` preserved, reconcile the ~150-line header delta against L4D2's `public/togl/linuxwin/`, and add `togl.vpc`.
2. Build 32-bit `libtogl.so` and verify exported `.dynsym` coverage against all symbols imported by locally built `launcher.so` and `shaderapidx9.so` (`ldd -r` / `nm -u` zero unresolved symbols).
3. Boot `left4dead2_linux` with locally built `libtogl.so` (removing depot `libtogl.so` from the runtime) through main menu and `+map c1m1_hotel`, verifying shader compilation (`dx9asmtogl2`), FBO blit present, and absence of GL errors.
4. Verify `srcds_linux +map c1m1_hotel` boots independently with no `libtogl.so` present.

---

## 6. MIT `ValveSoftware/ToGL` Replacement Build & `.dynsym` Verification

Implemented in `replacements/togl/` on branch `linux-togl-replacement`:

- **Upstream source:** [`ValveSoftware/ToGL`](https://github.com/ValveSoftware/ToGL) commit `7b64367f0e67b29bdc3343f43e440059c591216b` (MIT-style *TOGL Code License*, preserved at `replacements/togl/LICENSE`).
- **Build path:** `replacements/togl/build_linux.sh` using WSL2 Ubuntu 24.04 (`g++ 13.3.0`, packages `g++-multilib`, `mesa-common-dev`, `libsdl2-dev`) compiling all 10 TOGL `.cpp` files + 18 `tier1`/`tier2`/`mathlib` helper TUs from the local L4D2 source tree as `-m32 -fPIC -O2 -std=gnu++98 -D_GLIBCXX_USE_CXX11_ABI=0`.
- **Minimal source adaptations (4 total):**
  1. `replacements/togl/public/togl/linuxwin/dxabstract_types.h`: added standard public `enum _D3DFORMAT` + vendor FourCC constants (`INTZ`/`RAWZ`/`NULL`/`DF16`/`DF24`/`ATI1`/`ATI2`) and `typedef struct _D3DMATRIX { ... } D3DMATRIX;` so `IDirect3DDevice9::SetTransform` mangling matches L4D2 (`PK10_D3DMATRIX`).
  2. `replacements/togl/public/togl/linuxwin/glmgr.h`: fallback `#define DXABSTRACT_VS_LAST_BONE_SLOT (DXABSTRACT_VS_CLIP_PLANE_BASE - 1)`.
  3. `replacements/togl/linuxwin/glentrypoints.cpp`: fallback to `LINUXMGR_INTERFACE_VERSION` when `SDLMGR_INTERFACE_VERSION` is not defined.
  4. `replacements/togl/linuxwin/glmgrbasics.cpp`: guarded macOS-only `#include <sys/sysctl.h>` with `#ifdef OSX` and skipped duplicate `Plat_Rdtsc()` on Linux (already in L4D2 `tier0/platform.h`).
- **Build artifact (local, not committed):** `/var/tmp/l4d2-togl-build/libtogl.so` (`756 KB`, `ELF 32-bit LSB shared object, Intel 80386`, `sha256: 2baed04533fc8b1d7eb3cba6aec0aa502aaad14747732321a0c588db547dd272`).

### `.dynsym` Comparison vs Reference `lib/public/linux32/libtogl.so`

Verified via `replacements/togl/compare_dynsym.py` and `ldd -r`:

| Metric | Reference `libtogl.so` | Replacement `libtogl.so` | Notes |
|---|---:|---:|---|
| `DT_NEEDED` | `libtier0.so`, `libvstdlib.so`, `libm.so.6`, `libdl.so.2`, `libstdc++.so.6`, `libpthread.so.0`, `ld-linux.so.2`, `libc.so.6` | `libtier0.so`, `libvstdlib.so`, `libstdc++.so.6`, `libm.so.6`, `libgcc_s.so.1`, `libc.so.6` | `ldd -r` against L4D2 `libtier0.so` + `libvstdlib.so` reports **0 unresolved symbols** |
| Exported `.dynsym` | **283** | **274** | **273 common** (100% of all non-inline functional TOGL/D3D9/D3DX exports match) |
| Missing exports | — | **10** | 8 inline base-class dtors/vtables (`IUnknown::~IUnknown` D0/D1/D2, `_ZTV8IUnknown`, `IDirect3DResource9::~IDirect3DResource9` D0/D1/D2, `_ZTV18IDirect3DResource9`) + 2 legacy CRT symbols (`_init`, `_fini`) |
| Extra exports | — | **1** | `D3DXMATRIX::operator!=(D3DXMATRIX const&) const` (`_ZNK10D3DXMATRIXneERKS_`) |
| Undefined imports | **152** | **126** | **91 common**; 35 new are standard glibc/libm/libgcc helpers (`__isoc23_strtol`, `*_chk`, `cosf`/`powf`, `__divdi3`) plus `g_ClockSpeedSecondsMultiplier` (provided by `libtier0.so`) |

### ABI & Versioning Caveats

1. **glibc symbol versions:** Building on Ubuntu 24.04 (`glibc 2.39`) introduces versioned imports up to `GLIBC_2.38` (`__isoc23_strtol`/`strtoul`/`wcstol`), `GLIBC_2.34`, `GLIBC_2.33` (`stat`), `GLIBC_2.29`, and `GLIBC_2.27`. For older Steam Linux Runtime (`scout`/`soldier`) targets, build inside the target runtime container instead.
2. **Shader Model cap delta:** Upstream `ValveSoftware/ToGL` reports `VertexShaderVersion = 0x300` / `PixelShaderVersion = 0x300` in `IDirect3D9::GetDeviceCaps`, whereas L4D2's reference `libtogl.so` reports `0x200` / `0x200`. Keep in mind during full client shader testing.

---

## 7. Controlled Validation Results

### 7.1 `COpenGLEntryPoints` ABI Alignment & 32-bit Stack Realignment

Before runtime testing, the vendored ToGL headers/source were aligned to L4D2's exact `COpenGLEntryPoints` binary layout (targeting drop-in compatibility with existing L4D2-era `launcher.so`/`shaderapidx9.so`):

1. **`replacements/togl/public/togl/linuxwin/glentrypoints.h` + `glfuncs.h` + `linuxwin/glentrypoints.cpp`:**
   - Restored `const char *m_strLibName;` immediately before `m_nOpenGLVersionMajor`.
   - Restored L4D2's 5-argument `GL_GetProcAddressCallbackFunc_t` (`const char *libname, const char *fn, bool &okay, const bool bRequired, void *fallback`) and callback invocation.
   - Removed `glDrawBuffers` from the middle of `glfuncs.h` (which shifted all subsequent GL function-pointer offsets relative to L4D2) and appended it after `#include "glfuncs.inl"` so every L4D2 field offset matches 1:1.
2. **`replacements/togl/build_linux.sh`:**
   - Added `-mstackrealign` alongside `-msse2 -mfpmath=sse`. Without it, GCC 13 emitted an aligned `movaps %xmm4, -0x198(%ebp)` in `GLMContext::GLMContext` (`+0x1e3`) that faulted with `SIGSEGV` when entered with a 4-byte-aligned i386 stack (the calling convention of 2013 Source binaries).
3. **Rebuilt artifact:** `/var/tmp/l4d2-togl-build/libtogl.so` (`756 KB`, `sha256: 2baed04533fc8b1d7eb3cba6aec0aa502aaad14747732321a0c588db547dd272`), `.dynsym` unchanged at **273/283** common exports (0 missing functional symbols) and **0 unresolved imports** via `ldd -r`.

### 7.2 SDL2 + OpenGL + Xvfb Harness (`replacements/togl/test_togl_harness.cpp` / `run_harness.sh`)

Compiled against **L4D2's unmodified `public/togl/` headers** (not `replacements/togl/public/`) and executed under `xvfb-run` + Mesa `llvmpipe` (OpenGL 4.5 Compatibility Profile, Mesa 25.2.8) against both the replacement `libtogl.so` and the shipped reference `lib/public/linux32/libtogl.so`:

| Validation Step | Replacement `libtogl.so` | Reference `libtogl.so` |
|---|---|---|
| `dlopen` (`RTLD_NOW \| RTLD_LOCAL`) | PASS | PASS |
| Resolve 14 C & C++ exports (`GetOpenGLEntryPoints`, `ClearOpenGLEntryPoints`, `ToGLConnectLibraries`, `ToGLDisconnectLibraries`, `Direct3DCreate9`, `D3DX*`, `IDirect3D9::*`, `IDirect3DDevice9::Clear`) | PASS | PASS |
| `GetOpenGLEntryPoints` (L4D2 5-arg callback ABI) + 32 GL extension probes + `ToGLConnectLibraries` | PASS (`GL 4.5.0`, `m_bHave_OpenGL=1`) | PASS (`GL 4.5.0`, `m_bHave_OpenGL=1`) |
| `gGL->glGetString`, `glGenFramebuffersEXT`, `glViewport`, `glClearColor`, `glClear`, `glGetError(0x0)`, `glDeleteFramebuffersEXT` via **unmodified L4D2 struct offsets** | PASS (`fbo=1`, `err=0x0`) | PASS (`fbo=1`, `err=0x0`) |
| `D3DXMatrixTranslation` + `D3DXMatrixMultiply` + `D3DXCreateMatrixStack` + `Release` | PASS (`tx=6, ty=8, tz=10`, `hr=0x0`) | PASS (`tx=6, ty=8, tz=10`, `hr=0x0`) |
| `Direct3DCreate9` + `GetAdapterCount` + `GetAdapterIdentifier` + `GetDeviceCaps` | PASS (`adapters=1`, `hr=0x0`, `MaxTex=4096x4096`, `VS/PS=0x300`) | PASS (`adapters=1`, `hr=0x0`, `MaxTex=4096x4096`, `VS/PS=0x200`) |
| `IDirect3D9::CreateDevice` (320×240 `A8R8G8B8` + `D24S8`) + `IDirect3DDevice9::Clear` | PASS (`hr=0x0` for both, `GLMContext` + FBO + RT created) | `SIGTRAP` (debug-assert trap inside unstripped reference binary under minimal mock `ILauncherMgr` without `g_pFullFileSystem`) |
| `ClearOpenGLEntryPoints` + SDL teardown | PASS (`ALL HARNESS CHECKS PASSED`) | Stopped at `CreateDevice` `SIGTRAP` |

### 7.3 Retail Linux Runtime Substitution (`depot_554`, `replacements/togl/test_retail_linux.sh`)

#### Depot Identification & Scratch Assembly

Querying `steamcmd +app_info_print 550` corrected an earlier depot assumption:

| Depot | Platform (`oslist`) | Manifest ID | Contents |
|---|---|---|---|
| `551` | shared | *(present locally)* | Shared VPKs/assets + Linux `libSDL2-2.0.so.0` |
| `552` | `windows` | *(present locally)* | Windows client binaries |
| `553` | `macos` | `7156914421218846636` | macOS `.dylib` binaries (`libtogl.dylib`, etc.) — **not Linux** |
| `554` | `linux` | `6727840828467256899` | Linux 32-bit ELF binaries (`hl2_linux`, `bin/launcher.so`, `bin/engine.so`, `bin/shaderapidx9.so`, `bin/libtogl.so`, `left4dead2/bin/client.so`, `server.so`) |

- **Retail `depot_554/bin/libtogl.so`:** `sha256: 9065b3ef33b79f1e0223f952ce1cd6dd59c106ccdc5d43db679c410526a2cb6a` (newer 2021 retail build: **226** `.dynsym` exports vs 2013's **283**; **220/226** common with our replacement; the 6 missing are inline `IDirect3DResource9` dtors/vtable + `_init`/`_fini`).
- **WSL2 Ubuntu 24.04 runtime prerequisites:** `libopenal1:i386` (required by `engine.so`), `libfreetype6:i386`, and `libfontconfig1:i386` (required by `vguimatsurface.so`; `depot_551/bin/libfreetype.so.6` links legacy Steam Runtime `libpng12.so.0` and must **not** override system `libfreetype6:i386`). No depot payloads or proprietary binaries are committed.

#### Baseline vs. Replacement Substitution Results

Launched from scratch copy `/var/tmp/l4d2-linux-retail` via `xvfb-run -a -s "-screen 0 640x480x24" ./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -condebug +map c1m1_hotel` under Mesa `llvmpipe` (`LIBGL_ALWAYS_SOFTWARE=1`, `SDL_AUDIODRIVER=dummy`, `SteamAppId=550`):

| Configuration | `bin/libtogl.so` SHA-256 | Outcome & Exact Stage Reached |
|---|---|---|
| **Untouched retail baseline** (`depot_554`) | `9065b3ef33b79f1e0223f952ce1cd6dd59c106ccdc5d43db679c410526a2cb6a` | **Boots past D3D9 device creation (no crash):** SDL2 `x11` -> `GetOpenGLEntryPoints` + 32 GL extension probes -> `engine.so` + `vguimatsurface.so` + `Using shader api: shaderapidx9` -> `GL_NVX_gpu_memory_info` + `GL_MAX_SAMPLES_EXT: 4` -> `IDirect3DDevice9::Create: BackBufWidth: 640, BackBufHeight: 480, D3DFMT: 21` -> `GL sampler object usage: ENABLED` -> `CTexture::LoadTextureBitsFromFile` -> waits/logs `[S_API] SteamAPI_Init(): SteamAPI_IsSteamRunning() did not locate a running instance of Steam.` until 30s timeout (`exit 124`). |
| **Replacement `TOGL_ABI=2013`** (`__stdcall`) | `2baed04533fc8b1d7eb3cba6aec0aa502aaad14747732321a0c588db547dd272` | **Fails earlier than retail (`SIGSEGV` at `0x00000000`):** Passes `GetOpenGLEntryPoints`, `ToGLConnectLibraries`, and `Direct3DCreate9` (non-null), then faults returning from `IDirect3D9::GetAdapterDisplayMode` (`shaderapidx9.so+0x5f101`). Disassembly proves Valve switched retail Linux L4D2 from `__stdcall` (`ret $0xc` in 2013 `libtogl.so`, 130 `ret $imm`) to `__cdecl` (`ret` in 2021 `depot_554/bin/libtogl.so`, 0 `__stdcall` returns). |
| **Replacement `TOGL_ABI=retail`** (`__cdecl`, `-DTOGL_RETAIL_CDECL=1`) | `6e79363ed8486366f38a8668bdb171e8d202b75f96a090f514841d0e43fc9434` | **Passes `IDirect3D9::CreateDevice` (`hr=0x0`), then fails earlier than retail (`SIGSEGV` in `shaderapidx9.so`):** Passes `GetOpenGLEntryPoints`, `ToGLConnectLibraries`, `Direct3DCreate9`, `GetAdapterDisplayMode`, `GetDeviceCaps`, `Using shader api: shaderapidx9`, `GL_NVX_gpu_memory_info`, `GL_MAX_SAMPLES_EXT: 4`, `SteamAPI_Init()` warning, and `IDirect3D9::CreateDevice` (returns `S_OK = 0x0`). Immediately afterward, 2021 retail `shaderapidx9.so` (`0xda46e2e4`) calls `libc` `memcpy(edx + 0x2db0, edi, 0x200)` with `edx = 0x0` (reading an internal `IDirect3DDevice9` struct field whose offset changed between 2013 ToGL and 2021 retail `depot_554` `shaderapidx9.so`). |

#### Classification & Takeaway

- **Classification:** **Replacement fails earlier than untouched retail** when dropped into 2021 retail `depot_554` `shaderapidx9.so`, for two cleanly isolated 2013-to-2021 ABI drift reasons:
  1. **Calling convention (`__stdcall` -> `__cdecl`):** Fixed via `TOGL_ABI=retail` (`-DTOGL_RETAIL_CDECL=1` in `replacements/togl/public/togl/linuxwin/dxabstract_types.h` and `dxabstract.h`), which allowed unmodified 2021 `hl2_linux` to pass all the way through `IDirect3D9::CreateDevice` (`S_OK`).
  2. **Internal `IDirect3DDevice9` struct layout drift (2013 vs. 2021):** 2021 retail `shaderapidx9.so` directly dereferences `IDirect3DDevice9` internal fields at 2021 offsets not matching 2013 `dxabstract.h`.
- **Implication for reconstruction:** Full drop-in substitution into 2021 retail `shaderapidx9.so` is not required for the Linux reconstruction — compiling Linux `launcher.so` and `shaderapidx9.so` from the L4D2 source tree against `replacements/togl/public/` (using the matching `TOGL_ABI=2013` headers) eliminates both ABI mismatches by construction. Full runtime parity is **not** claimed until Linux `shaderapidx9.so` + `launcher.so` boot with replacement `libtogl.so`.

---

## 8. Source-Built Linux `launcher.so` and `shaderapidx9.so` (`replacements/togl/build_consumers_linux.sh`)

Built both TOGL-consuming 32-bit Linux shared libraries directly from the L4D2 source tree against `replacements/togl/public/` and the replacement `libtogl.so` (`TOGL_ABI=2013`, GCC 13.3.0 `-m32` on WSL2 Ubuntu 24.04).

### Build Commands

```bash
# 1. Build replacement libtogl.so (TOGL_ABI=2013)
bash replacements/togl/build_linux.sh /path/to/left-4-dead-2 /var/tmp/l4d2-togl-build

# 2. Build paired launcher.so and shaderapidx9.so against replacements/togl/public/ + libtogl.so
TARGET=all bash replacements/togl/build_consumers_linux.sh \
  /path/to/left-4-dead-2 /var/tmp/l4d2-togl-build /var/tmp/l4d2-linux-consumers
```

### Minimal Source & Header Fixes Required

1. **`replacements/togl/public/togl/linuxwin/glbase.h`:** Defined `LIBGL_SONAME` (`"libGL.so.1"` on Linux) needed by `appframework/sdlmgr.cpp`.
2. **`replacements/togl/public/togl/linuxwin/glentrypoints.h` + `linuxwin/glentrypoints.cpp`:** Added L4D2's 3-arg `CDynamicFunctionOpenGL(libname, fn, fallback)` / 4-arg `(libname, fn, okay, fallback)` constructor overloads for `appframework/sdlmgr.cpp`, and exported `DLL_GLOBAL_EXPORT void *VoidFnPtrLookup_GlMgr(...)` from `libtogl.so` so `launcher.so` resolves it dynamically.
3. **`replacements/togl/public/togl/linuxwin/dxabstract_types.h`:** Declared `ImageLoader::D3DFormatToImageFormat` and `ImageLoader::ImageFormatToD3DFormat` on non-Win32 when `IMAGEFORMAT_H` is included (L4D2's leaked `public/bitmap/imageformat.h` guards these declarations with `#ifdef _WIN32`, even though `bitmap/imageformat.cpp` defines them unconditionally into `bitmap.a`).
4. **`overlay/materialsystem/shaderapidx9/shaderdevicedx8.cpp`:** Fixed leak-tree typo on line 647 (`if ( pVendorID > 0 )` comparing `const char*` to `0` -> `if ( nVendorID > 0 )`, rejected by GCC 13).
5. **`replacements/togl/build_consumers_linux.sh`:** Passed `-include time.h` (GCC 13 missing `<ctime>` in `public/tier0/vcrmode.h`), linked `-l:libSDL2-2.0.so.0` (avoiding Windows git-symlink text file `lib/public/linux32/libSDL2.so`), and linked `replacements/togl/glibc_finite_compat.c` into `shaderapidx9.so` to forward 9 legacy glibc `<2.31` `__*_finite` math symbols (`__pow_finite`, `__log_finite`, `__exp_finite`, `__expf_finite`, `__atan2_finite`, `__atan2f_finite`, `__acos_finite`, `__acosf_finite`, `__asin_finite`) still referenced by prebuilt 2013 `mathlib.a` / `bitmap.a`.

### Build Artifacts & `ldd -r` Verification (Not Committed)

| Artifact | Size | SHA-256 | Key Exports | `libtogl.so` Link | `ldd -r` Unresolved |
|---|---:|---|---|---|---:|
| `/var/tmp/l4d2-togl-build/libtogl.so` | 773,648 B | `4f78ffe449eb71776941891b723e13dcdeb156df635c1d7cb4241a1168fe5839` | `CreateInterface`, `Direct3DCreate9`, `GetOpenGLEntryPoints` (275 total) | *(self)* | **0** |
| `/var/tmp/l4d2-linux-consumers/launcher.so` | 976,388 B | `b714e57908fd08c49b794aad8697c6b08c7a9c9de3c20ecd79657d7d7e821375` | `CreateInterface`, `LauncherMain` (8 total) | `/var/tmp/l4d2-togl-build/libtogl.so` | **0** |
| `/var/tmp/l4d2-linux-consumers/shaderapidx9.so` | 2,824,232 B | `7d5488f9ab819248c5fc45376aa1c97dd3d715549121fec4a7a2061599781087` | `CreateInterface` (17 total) | `/var/tmp/l4d2-togl-build/libtogl.so` | **0** |

### Remaining Notes & Next Steps

- Both `launcher.so` and `shaderapidx9.so` currently link the 2013 prebuilt static archives (`tier1.a`, `tier2.a`, `tier3.a`, `bitmap.a`, `mathlib.a`, `libbz2.a`) from `lib/public/linux32/` (triggering benign `DT_TEXTREL` linker warnings from the old non-PIC objects) and `libtier0.so`/`libvstdlib.so`. Compiling those static libs from source will remove `DT_TEXTREL` and `glibc_finite_compat.c`.

---

## 9. Paired Triplet Boot Test in Scratch Retail Runtime (`replacements/togl/test_triplet_linux.sh`)

Substituted the coherent source-built triplet (`libtogl.so` + `launcher.so` + `shaderapidx9.so`, `TOGL_ABI=2013`) into a fresh scratch copy of legal retail `depot_554` (`/var/tmp/l4d2-linux-retail-triplet`) and booted `hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure +map c1m1_hotel` under WSL2 Ubuntu 24.04 + `xvfb-run` + Mesa `llvmpipe` (`LIBGL_ALWAYS_SOFTWARE=1`), side-by-side against an untouched retail baseline (`/var/tmp/l4d2-linux-retail-baseline`).

### Command

```bash
bash replacements/togl/test_triplet_linux.sh \
  /var/tmp/l4d2-togl-build/libtogl.so \
  /var/tmp/l4d2-linux-consumers/launcher.so \
  /var/tmp/l4d2-linux-consumers/shaderapidx9.so
```

### Two Triplet Bugs Caught & Fixed During Boot Bring-Up

1. **Missing `-D_DLL_EXT=.so` in `replacements/togl/build_consumers_linux.sh`:** Without `_DLL_EXT=.so`, `launcher.so` tried to load `bin/filesystem_steam_DLL_EXT` and popped up an X11 `SDL_ShowSimpleMessageBox` error inside `CSteamApplication::Create()`. Fixed by adding `-D_DLL_EXT=.so` to `COMMON_CXXFLAGS` and rebuilding `launcher.so` (`b714e579...`).
2. **Pre-`GetOpenGLEntryPoints` lookup in `replacements/togl/linuxwin/glentrypoints.cpp`:** L4D2's `CSDLMgr::CreateHiddenGameWindow()` constructs a `CDynamicFunctionOpenGL` before `GetOpenGLEntryPoints()` sets `gGL_GetProcAddressCallback`, causing `VoidFnPtrLookup_GlMgr()` to dereference `NULL`. Fixed by falling back to `dlsym(RTLD_DEFAULT, "SDL_GL_GetProcAddress")` / `dlsym(RTLD_DEFAULT, fn)` when `gGL_GetProcAddressCallback == NULL` and rebuilding `libtogl.so` (`4f78ffe4...`).

### Side-by-Side Boot Progress: Untouched Retail vs. Paired Triplet

| Boot Stage | Untouched Retail (`depot_554`) | Paired Source-Built Triplet (`TOGL_ABI=2013`) |
|---|---|---|
| `ldd -r` inside scratch `bin/` | 0 unresolved | **0 unresolved** |
| `hl2_linux` -> `launcher.so` (`LauncherMain`) | PASS (`333c04f4...`) | **PASS** (`b714e579...`) |
| `CSDLMgr` SDL2 X11 window (`SDL video target is 'x11'`) | PASS | **PASS** |
| `libtogl.so` `GetOpenGLEntryPoints` + `ToGLConnectLibraries` | PASS (`9065b3ef...`) | **PASS** (`4f78ffe4...`) |
| `libtogl.so` `Direct3DCreate9` | PASS | **PASS** |
| Retail `engine.so` load + breakpad + `SteamAPI_Init()` | PASS (logs missing Steam client) | **PASS** (identical Steam log) |
| Retail `materialsystem.so` -> `shaderapidx9.so` `SetAdapter` | PASS (`e23a0b83...`) | **PASS** (`7d5488f9...`) |
| `shaderapidx9.so` -> `libtogl.so` `IDirect3D9::GetDeviceCaps` | PASS | **PASS** (zero calling-convention or struct-offset faults!) |
| `CShaderDeviceMgrBase::ReadDXSupportKeyValues()` | PASS -> `CreateDevice` (`640x480`) -> texture loading -> timeout (`124`) | **SIGABRT (`free(): invalid pointer`)** — 2013 vs. 2021 `libvstdlib.so` `IKeyValuesSystem` vtable shift |

### Exact Blocker Isolated (Retail `libvstdlib.so` ABI Drift)

GDB backtrace and disassembly at `SIGABRT`:

```text
#7  free () from /lib/i386-linux-gnu/libc.so.6
#8  operator delete(void*) () from /lib/i386-linux-gnu/libstdc++.so.6
#9  KeyValues::operator new (iAllocSize=36) at .../tier1/keyvalues.cpp:2731
      0xda6d2f27 <_ZN9KeyValuesnwEj+23>: call *0x4(%edx)
#10 CShaderDeviceMgrBase::ReadDXSupportKeyValues() () from bin/shaderapidx9.so
#11 CShaderDeviceMgrBase::ReadDXSupportLevels(HardwareCaps_t&) () from bin/shaderapidx9.so
#12 CShaderDeviceMgrDx8::InitAdapterInfo() () from bin/shaderapidx9.so
#13 CShaderDeviceMgrDx8::SetAdapter(int, int) () from bin/shaderapidx9.so
#14 materialsystem.so
```

- **Root cause:** 2021 retail `depot_554` `bin/libvstdlib.so` added `CreateDisposableKeyValuesSystem` (absent in 2013 `lib/public/linux32/libvstdlib.so`), which introduced a virtual destructor on `IKeyValuesSystem` (occupying Itanium C++ ABI vtable slots `+0x0` and `+0x4`) and shifted all `IKeyValuesSystem` methods down by 2 slots (`+0x8`).
- When 2013 `shaderapidx9.so` (via `tier1.a` `KeyValues::operator new`) calls slot `+0x4` (`AllocKeyValuesMemory` in 2013), it invokes 2021 `CKeyValuesSystem`'s deleting destructor on the static `g_KeyValuesSystem` singleton -> `operator delete(&g_KeyValuesSystem)` -> `free(): invalid pointer`.
- **Conclusion:** The paired `libtogl.so` + `launcher.so` + `shaderapidx9.so` graphics triplet is **internally coherent** — it cleanly traverses `LauncherMain`, SDL2 X11 context creation, `GetOpenGLEntryPoints`, `ToGLConnectLibraries`, `Direct3DCreate9`, retail `engine.so`/`materialsystem.so` loading, `CShaderDeviceMgrDx8::SetAdapter`, and `IDirect3D9::GetDeviceCaps` without any ToGL/D3D9 ABI fault. The remaining crash is at the 2013-vs-2021 `libvstdlib.so` `IKeyValuesSystem` boundary, confirming that the next Linux reconstruction step is building matching core runtime libraries (`libtier0.so`, `libvstdlib.so`, and then `materialsystem.so` / `engine.so`) from the 2013 source tree rather than mixing 2013 `shaderapidx9.so` with 2021 retail `libvstdlib.so`.

---

## 10. Source-Built Core Runtime (`libtier0.so` + `libvstdlib.so`) & 5-Binary Coherence Test (`replacements/linux/`)

Built matching 32-bit Linux `libtier0.so` and `libvstdlib.so` from the L4D2 source tree (`replacements/linux/build_core_linux.sh`) and tested substituting all 5 coherent source-built binaries (`libtier0.so`, `libvstdlib.so`, `libtogl.so`, `launcher.so`, `shaderapidx9.so`) into a scratch copy of retail `depot_554` (`replacements/linux/test_core5_linux.sh`).

### Build & Test Commands

```bash
# 1. Build 32-bit Linux libtier0.so and libvstdlib.so
bash replacements/linux/build_core_linux.sh /path/to/left-4-dead-2 /var/tmp/l4d2-linux-core

# 2. Test 5-binary core + graphics set in scratch retail runtime
bash replacements/linux/test_core5_linux.sh \
  /var/tmp/l4d2-linux-core/libtier0.so \
  /var/tmp/l4d2-linux-core/libvstdlib.so \
  /var/tmp/l4d2-togl-build/libtogl.so \
  /var/tmp/l4d2-linux-consumers/launcher.so \
  /var/tmp/l4d2-linux-consumers/shaderapidx9.so
```

### Minimal Source Fixes Required

1. **`overlay/tier0/cpu_posix.cpp`:** Guarded `#include <sys/sysctl.h>` with `#if defined(OSX) || defined(__FreeBSD__)` (removed in glibc 2.32+; unused on Linux).
2. **`overlay/tier0/platform_posix.cpp`:** Guarded glibc `<2.34` `__malloc_hook` / `__free_hook` / `__realloc_hook` usage with `#if defined(LINUX) && (!defined(__GLIBC__) || (__GLIBC__ < 2) || (__GLIBC__ == 2 && __GLIBC_MINOR__ < 34))` (hooks removed in glibc 2.34).
3. **`replacements/linux/build_core_linux.sh`:** Omitted `tier1/pathmatch.cpp` (`--wrap=*` case-insensitive shim unused by retail `libtier0.so` / `engine.so`), added `-I/usr/include/SDL2` for `tier0/assert_dialog.cpp`, and built `libtier0.so` without `-DNO_MALLOC_OVERRIDE` so `g_pMemAlloc` is defined and exported.

### Static Input Provenance & 5-Binary `ldd -r` Results (Artifacts Not Committed)

| Artifact | SHA-256 | Source vs. Local Reference Inputs | `ldd -r` Unresolved |
|---|---|---|---:|
| `/var/tmp/l4d2-linux-core/libtier0.so` | `e9b4826fd785805a5e83bbd029c01893007db404591f5286d3cc99c355ff9c10` | **100% source-built** (31 `tier0/*.cpp` TUs; 0 `.a` archives; 0 `DT_TEXTREL`) | **0** |
| `/var/tmp/l4d2-linux-core/libvstdlib.so` | `0e265914fdc2496c2bb2b2eabaa28401ed0dd88916e04cf90859e5bb44c74114` | 6 `vstdlib/*.cpp` TUs from source + local `lib/public/linux32/tier1.a` (replaceable by source `tier1/*.cpp`) | **0** |
| `/var/tmp/l4d2-togl-build/libtogl.so` | `4f78ffe449eb71776941891b723e13dcdeb156df635c1d7cb4241a1168fe5839` | **100% source-built** (10 MIT ToGL + 18 `tier1`/`tier2`/`mathlib` TUs) | **0** |
| `/var/tmp/l4d2-linux-consumers/launcher.so` | `b714e57908fd08c49b794aad8697c6b08c7a9c9de3c20ecd79657d7d7e821375` | 6 `launcher`/`appframework` TUs + local `tier1.a`/`tier2.a`/`tier3.a` | **0** |
| `/var/tmp/l4d2-linux-consumers/shaderapidx9.so` | `7d5488f9ab819248c5fc45376aa1c97dd3d715549121fec4a7a2061599781087` | 17 `shaderapidx9`/`videocfg` TUs + `glibc_finite_compat.c` + local `bitmap.a`/`mathlib.a`/`tier1.a`/`tier2.a`/`libbz2.a` | **0** |

### Boot-Stage Comparison & Definitive 2013-vs-2021 ABI Boundary

| Configuration | Farthest Stage Reached | Exact Blocker |
|---|---|---|
| Untouched retail (`depot_554`) | `IDirect3DDevice9::Create` (`640x480`) -> texture loading -> timeout (`124`) | Missing Steam client (`/root/.steam/sdk32/steamclient.so`) |
| 3-binary triplet + 2021 retail `libtier0`/`libvstdlib` | `LauncherMain` -> SDL X11 -> `GetOpenGLEntryPoints` -> `Direct3DCreate9` -> retail `engine.so` + `materialsystem.so` -> `SetAdapter` -> `GetDeviceCaps` | `SIGABRT` (`free(): invalid pointer`) in `KeyValues::operator new` calling 2013 `IKeyValuesSystem` slot `+0x4` against 2021 retail `libvstdlib.so` |
| **5-binary core+graphics** + 2021 retail `filesystem_stdio`/`materialsystem`/`engine` | `hl2_linux` -> `libtier0.so` + `libvstdlib.so` + `libtogl.so` + `launcher.so` (`LauncherMain`) -> `Sys_LoadModule("bin/filesystem_stdio.so")` | **Dynamic-link ABI mismatch against 2021 retail binaries** (see exact symbols below) |

Exact `ldd -r` and runtime `dlopen` evidence on 2021 retail `depot_554` modules against 2013 source-built `libtier0.so` + `libvstdlib.so`:

```text
# Runtime dlopen failure in launcher.so (via gdb on CLauncherLoggingListener::Log):
failed to dlopen /var/tmp/l4d2-linux-retail-core5/bin/filesystem_stdio.so
  error=/var/tmp/l4d2-linux-retail-core5/bin/filesystem_stdio.so: undefined symbol: CreateDisposableKeyValuesSystem

# ldd -r on 2021 retail modules against 2013 source-built libtier0.so + libvstdlib.so:
filesystem_stdio.so: undefined symbol: CreateDisposableKeyValuesSystem
materialsystem.so:   undefined symbol: CreateDisposableKeyValuesSystem
engine.so:           undefined symbol: TelemetrySetLevel
engine.so:           undefined symbol: TelemetryTick
engine.so:           undefined symbol: CreateDisposableKeyValuesSystem
```

### Conclusion & Next Milestone Justification

Both directions of the 2013-vs-2021 ABI split are now proven with hard evidence:
1. 2013 `shaderapidx9.so` cannot run against 2021 retail `libvstdlib.so` (`IKeyValuesSystem` virtual-destructor vtable shift at `+0x4`).
2. 2021 retail `filesystem_stdio.so`, `materialsystem.so`, and `engine.so` cannot run against 2013 `libtier0.so` + `libvstdlib.so` (missing `CreateDisposableKeyValuesSystem`, `TelemetrySetLevel`, `TelemetryTick`, plus the inverse `IKeyValuesSystem` vtable layout).
3. All 5 source-built 2013 Linux binaries (`libtier0.so`, `libvstdlib.so`, `libtogl.so`, `launcher.so`, `shaderapidx9.so`) link cleanly with **0 unresolved symbols**. Rather than adding fragile cross-era ABI shims, the next justified milestone is building the remaining Linux core/engine modules (`filesystem_stdio.so`, `materialsystem.so`, `stdshader_dx9.so`, `engine.so`, etc.) from the matching 2013 L4D2 source tree.

---

## 11. Source-Built `filesystem_stdio.so`, `materialsystem.so`, and `stdshader_dx9.so` (`replacements/linux/build_modules_linux.sh`)

Built all three next-layer Linux modules from the 2013 L4D2 source tree against our source-built `libtier0.so` + `libvstdlib.so` (`replacements/linux/build_modules_linux.sh`), with **zero source-file overlays required**.

### Build Command

```bash
JOBS=8 TARGET=all bash replacements/linux/build_modules_linux.sh \
  /path/to/left-4-dead-2 /var/tmp/l4d2-linux-core /var/tmp/l4d2-linux-modules
```

### Build Notes & Flags

- **`filesystem_stdio.so` (8 TUs):** Compiled and linked cleanly on first attempt.
- **`materialsystem.so` (23 TUs):** Required `-DUSE_SDL=1 -I/usr/include/SDL2` so `materialsystem/cmaterialsystem.cpp` sees `ILauncherMgr` / `g_pLauncherMgr`, plus `replacements/togl/glibc_finite_compat.c` for legacy glibc `<2.31` `__*_finite` symbols from prebuilt `bitmap.a`/`mathlib.a`.
- **`stdshader_dx9.so` (95 TUs):** Uses the 341 `fxctmp9/*.inc` and 3 `vshtmp9/*.inc` shader headers already present in `materialsystem/stdshaders/`; required `-Wl,--allow-multiple-definition` for GCC 13 (`-fno-common`) duplicate `ConVarRef mat_fullbright` definitions across `lightmappedgeneric_dx9_helper.cpp`, `phong_dx9_helper.cpp`, and `vertexlitgeneric_dx9_helper.cpp`, plus `glibc_finite_compat.c`.

### Artifacts & `ldd -r` Verification (Not Committed)

| Artifact | Size | SHA-256 | `DT_NEEDED` (Source libs) | Exports | `ldd -r` Unresolved |
|---|---:|---|---|---|---:|
| `/var/tmp/l4d2-linux-modules/filesystem_stdio.so` | 1,839,720 B | `d63671ef60a879dfe90603b8e95323617e3baabc40b8acd54acf76a8433def0c` | `libtier0.so`, `libvstdlib.so` | `CreateInterface` (4 total) | **0** |
| `/var/tmp/l4d2-linux-modules/materialsystem.so` | 4,211,576 B | `5d5e73895b4e4c9cb835e5edaf50e454a5caf08cd2c1a906f61964cd44d0daaf` | `libtier0.so`, `libvstdlib.so` | `CreateInterface` (14 total) | **0** |
| `/var/tmp/l4d2-linux-modules/stdshader_dx9.so` | 1,925,704 B | `32612ea50534077e400e1469b93c063abd6d995eb70c20a4924fb5078340a367` | `libtier0.so` | `CreateInterface` (14 total) | **0** |

### Local 2013 Static Archive Provenance Audit (Not Committed)

Every prebuilt `.a` currently linked from local `left-4-dead-2/lib/public/linux32/` is a temporary reference convenience — **all 9 have full source in the tree** and can be replaced by source-built `-fPIC` archives (which will also eliminate `DT_TEXTREL` and `glibc_finite_compat.c`):

| Local `.a` Archive | Linked By | Equivalent Source in `left-4-dead-2` | Status |
|---|---|---|---|
| `tier1.a` | `libvstdlib`, `launcher`, `shaderapidx9`, `filesystem_stdio`, `materialsystem`, `stdshader_dx9` | `tier1/` (18 TUs already built from source in `libtogl.so`) | Temporary; directly replaceable |
| `tier2.a` | `launcher`, `shaderapidx9`, `filesystem_stdio`, `materialsystem` | `tier2/` | Temporary; directly replaceable |
| `tier3.a` | `launcher` | `tier3/` | Temporary; directly replaceable |
| `bitmap.a` | `shaderapidx9`, `materialsystem` | `bitmap/` | Temporary; directly replaceable |
| `mathlib.a` | `shaderapidx9`, `materialsystem`, `stdshader_dx9` | `mathlib/` | Temporary; directly replaceable |
| `vpklib.a` | `filesystem_stdio` | `vpklib/` | Temporary; directly replaceable |
| `shaderlib.a` | `materialsystem`, `stdshader_dx9` | `materialsystem/shaderlib/` | Temporary; directly replaceable |
| `vtf.a` | `materialsystem` | `vtf/` | Temporary; directly replaceable |
| `libbz2.a` | `shaderapidx9` | `utils/bzip2/` (or system `libbz2-dev:i386`) | Temporary; FOSS/replaceable |

---

## 12. `engine.so` Linux Build-Requirements Inventory (`engine/engine.vpc` -> `engine/engine_inc.vpc`)

Static inventory only (compilation not started in this milestone):

- **Translation units:** **276** Linux-eligible C/C++ files in `engine/engine_inc.vpc` (including `engine/audio/private/snd_dev_sdl.cpp`, `snd_posix.cpp`, `voice_mixer_controls_openal.cpp`, `voice_record_openal.cpp`).
- **Missing leak-tree files:** **1** — `public/crtmemdebug.cpp` (Win32 CRT debug-heap helper; not needed on Linux). Zero structural source absences found.
- **Key defines (`engine_inc.vpc`):** `USE_CONVARS`, `VOICE_OVER_IP`, `BUMPMAP`, `__USEA3D`, `_ADD_EAX_`, `ENGINE_DLL`, `VERSION_SAFE_STEAM_API_INTERFACES`, `PROTECTED_THINGS_ENABLE`, `USE_BREAKPAD_HANDLER` (optional/removable for local Linux builds).
- **Source-present static libraries required:** `tier1`, `tier2`, `tier3`, `appframework`, `bitmap`, `dmxloader`, `mathlib`, `matsys_controls`, `videocfg`, `vtf`, `vgui_controls`, `bzip2` (`utils/bzip2/`).
- **External / FOSS Linux i386 dependencies (no Miles/Bink/CEF static links in Linux `engine.so`):**
  - Retail `engine.so` `DT_NEEDED`: `libtier0.so`, `libvstdlib.so`, `libsteam_api.so`, `libSDL2-2.0.so.0`, `libopenal.so.1`, `librt.so.1`, `libm.so.6`, `libdl.so.2`, `libstdc++.so.6`, `libpthread.so.0`, `libc.so.6`.
  - Additional link libs in `engine_inc.vpc`: `jpeglib`, `libz`, `libcurlssl`/`libssl`/`libcrypto` — all replaceable with standard Ubuntu i386 `-dev` packages (`libopenal-dev:i386`, `libjpeg-dev:i386`, `zlib1g-dev:i386`, `libcurl4-openssl-dev:i386`, `libssl-dev:i386`).
  - `libsteam_api.so`: can initially link the local reference `lib/public/linux32/libsteam_api.so` or a Linux port of our Windows offline `steam_api` replacement.

---

## 13. Source-Built 32-bit Linux `engine.so` (`replacements/linux/build_engine_linux.py`)

Built 32-bit Linux `engine.so` from the 2013 L4D2 source tree, coherent with our source-built `libtier0.so`, `libvstdlib.so`, `libtogl.so`, `launcher.so`, `shaderapidx9.so`, `filesystem_stdio.so`, `materialsystem.so`, and `stdshader_dx9.so`.

### Build Command & Prerequisites

```bash
# WSL2 Ubuntu 24.04 i386 FOSS -dev packages installed for engine.so:
apt-get install -y libopenal-dev:i386 zlib1g-dev:i386 libjpeg-dev:i386 libbz2-dev:i386 libcurl4-openssl-dev

JOBS=8 python3 /mnt/c/Users/Administrator/repos/l4d2-reconstruction/replacements/linux/build_engine_linux.py
```

### Source-Built Components (378 TUs Total, Zero Proprietary Source)

1. **`vgui_controls` (`libvgui_controls.a`):** 78/78 Linux TUs compiled from `vgui2/vgui_controls/vgui_controls.vpc` (using existing `vgui2/vgui_controls/generated_proto/htmlmessages.pb.h` + `thirdparty/protobuf-2.3.0/src`).
2. **`matsys_controls` (`libmatsys_controls.a`):** 24/24 Linux TUs compiled from `vgui2/matsys_controls/matsys_controls.vpc`.
3. **`videocfg` (`videocfg/videocfg.cpp`):** 1/1 TU compiled from source.
4. **`engine.so`:** 275/275 Linux-eligible TUs from `engine/engine_inc.vpc` (skipping only Win32-only `public/crtmemdebug.cpp`).

### Focused Fixes Applied

- **`overlay/engine/gl_matsysiface.cpp`:** Fixed GCC 13 pointer-vs-integer-zero comparison `if( s_CrossHairSurfID <= 0 )` -> `if( !s_CrossHairSurfID )`.
- **`overlay/engine/audio/private/voice_record_openal.cpp`:** Guarded macOS `#include "openal/alc.h"` with `#if defined(OSX)` and used `#include <AL/alc.h>` on Linux.
- **`replacements/linux/build_engine_linux.py`:** Added `-DUSE_BREAKPAD_HANDLER=1` (for `SteamAPI_UseBreakpadCrashHandler` in `sys_dll2.cpp`) and `-DBINK_VIDEO=1` (for `sys_mainwind.cpp`'s nullable `g_pBIK` pointer; no Bink library linked).
- **`replacements/togl/glibc_finite_compat.c`:** Added `__logf_finite` and `__powf_finite` forwarders for legacy glibc `<2.31` math references from temporary 2013 static `.a` archives.

### Artifact & `ldd -r` Verification

| Artifact (not committed) | Size | SHA-256 | `DT_NEEDED` (non-system) | Exports | `ldd -r` Unresolved |
|---|---|---|---|---|---|
| `/var/tmp/l4d2-linux-engine/engine.so` | 16,269,100 B | `11b9b2bc425781355a65a828ac5eee849d427c638be993abfeddef4f902f7d5a` | `libtier0.so`, `libvstdlib.so`, `libsteam_api.so`, `libSDL2-2.0.so.0`, `libopenal.so.1`, `libjpeg.so.8` | `CreateInterface` (`005ad000 T`) | **0** |

### Temporary Local `.a` Archives Used for `engine.so` (Not Committed)

- **Source-present in `left-4-dead-2` (source replacement pending):** `appframework.a`, `bitmap.a`, `dmxloader.a`, `mathlib.a`, `tier1.a`, `tier2.a`, `tier3.a`, `vtf.a`, `libbz2.a` (all have full source in the tree; rebuilding as `-fPIC` archives will also clear `DT_TEXTREL` and `glibc_finite_compat.c`).
- **Standard FOSS third-party static libs from local `left-4-dead-2/lib/linux32/` (source/system-package replacement pending):** `libcurlssl.a`, `libssl.a`, `libcrypto.a`, `release/libz.a` (replaceable by Ubuntu i386 system packages `-lcurl -lssl -lcrypto -lz`, matching how `libopenal.so.1` and `libjpeg.so.8` are already dynamically linked).
- **Already replaced by source in `build_engine_linux.py`:** `vgui_controls`, `matsys_controls`, `videocfg`.

*(Runtime boot testing of the full 9-binary source-built core+graphics+engine stack is deferred to the next milestone.)*

---

## 14. 9-Binary Source-Built Stack Runtime Boot Test (`replacements/linux/test_stack9_linux.sh`)

Substituted all 9 coherent source-built binaries (`libtier0.so`, `libvstdlib.so`, `libtogl.so`, `launcher.so`, `shaderapidx9.so`, `filesystem_stdio.so`, `materialsystem.so`, `stdshader_dx9.so`, `engine.so`) into a fresh scratch copy of legal local `depot_554` + `depot_551` under WSL2 Ubuntu 24.04 + Xvfb/Mesa `llvmpipe` (zero runtime payloads committed).

### Exact Command

```bash
# Run 1: temporary validation-only 2013 reference libsteam_api.so
bash /mnt/c/Users/Administrator/repos/l4d2-reconstruction/replacements/linux/test_stack9_linux.sh

# Run 2: retail 2021 libsteam_api.so (isolating the next AppFramework module beyond inputsystem.so)
USE_2013_STEAM_API=0 bash /mnt/c/Users/Administrator/repos/l4d2-reconstruction/replacements/linux/test_stack9_linux.sh
```

### Substituted Artifact Hashes & `ldd -r`

All 9 binaries passed `ldd -r` inside the scratch `bin/` directory with **0 unresolved symbols**:

- `libtier0.so`: `e9b4826fd785805a5e83bbd029c01893007db404591f5286d3cc99c355ff9c10`
- `libvstdlib.so`: `0e265914fdc2496c2bb2b2eabaa28401ed0dd88916e04cf90859e5bb44c74114`
- `libtogl.so`: `4f78ffe449eb71776941891b723e13dcdeb156df635c1d7cb4241a1168fe5839`
- `launcher.so`: `b714e57908fd08c49b794aad8697c6b08c7a9c9de3c20ecd79657d7d7e821375`
- `shaderapidx9.so`: `7d5488f9ab819248c5fc45376aa1c97dd3d715549121fec4a7a2061599781087`
- `filesystem_stdio.so`: `d63671ef60a879dfe90603b8e95323617e3baabc40b8acd54acf76a8433def0c`
- `materialsystem.so`: `5d5e73895b4e4c9cb835e5edaf50e454a5caf08cd2c1a906f61964cd44d0daaf`
- `stdshader_dx9.so`: `32612ea50534077e400e1469b93c063abd6d995eb70c20a4924fb5078340a367`
- `engine.so`: `11b9b2bc425781355a65a828ac5eee849d427c638be993abfeddef4f902f7d5a`

### Boot-Stage Comparison vs Previous Runs

| Run | Substituted Binaries | Farthest Stage Reached | Outcome / Exact Blocker |
|---|---|---|---|
| Retail baseline (`depot_554`) | None | `hl2_linux` -> `launcher` -> `engine` -> `shaderapidx9` -> `IDirect3DDevice9` -> texture load | Logs missing Steam client until timeout |
| 3-binary triplet (`aa59cb6`) | `libtogl`, `launcher`, `shaderapidx9` | `CShaderDeviceMgrDx8::SetAdapter` -> `GetDeviceCaps` -> `ReadDXSupportKeyValues` | `SIGABRT` (`IKeyValuesSystem` `+0x4` vtable drift vs 2021 `libvstdlib.so`) |
| 5-binary core+graphics (`72eba37`) | + `libtier0`, `libvstdlib` | `LauncherMain` -> `dlopen("bin/filesystem_stdio.so")` | Retail `filesystem_stdio.so`: `undefined symbol: CreateDisposableKeyValuesSystem` |
| **9-binary stack (`USE_2013_STEAM_API=1`)** | + `filesystem_stdio`, `materialsystem`, `stdshader_dx9`, `engine` (+ temp 2013 `libsteam_api.so`) | `LauncherMain` -> `filesystem_stdio.so` -> SDL2/X11 + 32 GL probes -> `engine.so` -> `materialsystem.so` -> `AppFramework` loading `inputsystem.so` | **Clean exit (`0`, no crash):** retail `inputsystem.so` fails `dlopen` (`undefined symbol: SteamInternal_ContextInit` vs 2013 `libsteam_api.so`) |
| **9-binary stack (`USE_2013_STEAM_API=0`)** | Same 9 + retail 2021 `libsteam_api.so` | Passes `inputsystem.so` -> `AppFramework` loading `studiorender.so` | **Clean exit (`0`, no crash):** retail `studiorender.so` fails `dlopen` (`undefined symbol: CreateDisposableKeyValuesSystem` vs 2013 `libvstdlib.so`) |

### Next Blocker Classification & Remaining Retail-ABI Audit

**Classification:** Mixed 2013-source vs 2021-retail ABI boundary on the remaining AppFramework support modules (zero crashes, zero core/ToGL/engine/graphics bugs).

Auditing every remaining retail `.so` in `depot_554/bin/` and `left4dead2/bin/` via `ldd -r` against our 2013 `libtier0.so` + `libvstdlib.so` shows the exact set of modules that fail on 2021 `CreateDisposableKeyValuesSystem` (and therefore must be built from 2013 source):

- **Next support/UI engine-boot modules (all source-present in `left-4-dead-2`):**
  1. `inputsystem.so` (`inputsystem/`, needed for 2013 `libsteam_api.so` coherence)
  2. `studiorender.so` (`studiorender/`, immediate next `AppFramework` failure)
  3. `vgui2.so` (`vgui2/src/`)
  4. `vguimatsurface.so` (`vgui2/vguimatsurface/`)
  5. `soundemittersystem.so` (`soundemittersystem/`)
  6. `gameui.so` (`gameui/`, plus optional `serverbrowser.so`, `valve_avi.so`, `bsppack.so`)
- **Game modules (deferred):** `left4dead2/bin/client.so`, `server.so`, `matchmaking.so`.
- **Already link cleanly (`0` unresolved) against 2013 core:** `datacache.so`, `vphysics.so`, `vscript.so`, `scenefilecache.so`, `shaderapiempty.so`, `vaudio_speex.so`.

---

## 15. Six Engine-Boot Support Modules & 15-Binary Source-Built Stack Boot (`build_support6_linux.py`, `test_stack15_linux.sh`)

Built all six remaining engine-boot support modules (`inputsystem.so`, `studiorender.so`, `vgui2.so`, `vguimatsurface.so`, `soundemittersystem.so`, `gameui.so`) plus source-built static library `vgui_surfacelib` (`6` TUs) from the 2013 L4D2 source tree, coherent with our 9 prior source-built binaries.

### Build Command & Prerequisites

```bash
# Additional WSL2 Ubuntu 24.04 i386 FOSS -dev packages for vgui2/vguimatsurface:
apt-get install -y libfreetype-dev:i386 libfontconfig-dev:i386

JOBS=8 python3 /mnt/c/Users/Administrator/repos/l4d2-reconstruction/replacements/linux/build_support6_linux.py
```

### Artifacts & `ldd -r` Verification (All 0 Unresolved Symbols)

| Artifact (not committed) | Source TUs | Size | SHA-256 | `ldd -r` Unresolved |
|---|---|---|---|---|
| `/var/tmp/l4d2-linux-support6/inputsystem.so` | 3 | 563,160 B | `fd917c40224260e6c9981ab4df73dceb62f80e98e9b691d70f3447b6a62e7c73` | **0** |
| `/var/tmp/l4d2-linux-support6/studiorender.so` | 12 | 1,881,072 B | `07666666363ab213c37c8470b0a036551f0e9d35f60a61b6f1dfb052d763e172` | **0** |
| `/var/tmp/l4d2-linux-support6/vgui2.so` | 20 (+6 `vgui_surfacelib`) | 1,379,400 B | `403324d53f7b2a88594d7a3b6bc744eee1bf759f0925f65b1c03e754f2fcca65` | **0** |
| `/var/tmp/l4d2-linux-support6/vguimatsurface.so` | 8 | 4,908,572 B | `c404a92d9a62b4bb1e6c497e900b21e27ef5303c433f2990d024f5ac4e2c8d12` | **0** |
| `/var/tmp/l4d2-linux-support6/soundemittersystem.so` | 3 | 1,174,884 B | `66b709e9b58df1fcbcb8a1df479645ea9264014cf1fbdf3501e8e439a5fe1ab8` | **0** |
| `/var/tmp/l4d2-linux-support6/gameui.so` | 107 | 7,355,492 B | `a223ce57f3bd6435fe9b50fec4c59d546e627f3d263998582ae3e9d865af8208` | **0** |

### Focused Source Fixes Applied

- **`overlay/vgui2/vgui_surfacelib/linuxfont.cpp`:** Cast FreeType 2.13 `unsigned int` `bitmap.width`/`bitmap.rows` to `(int)` in `Min(...)`.
- **`overlay/vguimatsurface/cursor.cpp`:** Added `#include "materialsystem/imaterialsystem.h"` for `CMatRenderContextPtr`.
- **`replacements/linux/build_support6_linux.py`:** Added `-Igameui/l4d360ui` and `-DBINK_VIDEO=1` (nullable `g_pBIK`, no Bink linked) for `gameui/l4d360ui/l4dbasepanel.cpp`; omitted `ENABLE_CHROMEHTMLWINDOW` in `vguimatsurface.so` (no CEF).
- **Two graphics/ToGL bring-up fixes isolated during 15-binary boot:**
  1. **`replacements/togl/linuxwin/dxabstract.cpp`:** Allowed `D3DFMT_D24X8` and `D3DFMT_D16` in `IDirect3D9::CreateDevice` (matching `shaderapidx9`'s `FindNearestSupportedDepthFormat` under Mesa `llvmpipe`; rebuilt `libtogl.so` `sha256: 2c3931671a2af6085d8eebaab8bfef35710e44d29ee43e27eacc7f4ffadd1639`).
  2. **`overlay/bitmap/imageformat.cpp` + `replacements/togl/build_consumers_linux.sh`:** Enabled `ImageFormatToD3DFormat`/`D3DFormatToImageFormat` on Linux when `DX_TO_GL_ABSTRACTION` is defined and compiled `bitmap/imageformat.cpp` from source into `shaderapidx9.so` (`sha256: 78a6f6d4852c23020cc8e64f2a235a8faab4a4786bedc5eb17db2a86a5087fbe`), fixing the `D3DFMT` enum mismatch (`3` from temporary 2013 `bitmap.a` vs `21` = `D3DFMT_A8R8G8B8` in `replacements/togl/public/`).

### Temporary Local `.a` Archives Used (Not Committed)

- Already built from source: `vgui_surfacelib`, `vgui_controls`, `matsys_controls`, `videocfg`.
- Temporary source-present `.a` archives (replacement pending): `tier1.a`, `tier2.a`, `tier3.a`, `bitmap.a`, `dmxloader.a`, `mathlib.a`, `vpklib.a`, `vtf.a`.
- Dynamic FOSS system libs linked: `libSDL2-2.0.so.0`, `libfreetype.so.6`, `libfontconfig.so.1`, `libjpeg.so.8`.
- Validation-only `libsteam_api.so`: local reference 2013 copy used temporarily during `test_stack15_linux.sh`.

### 15-Binary Boot Result (`replacements/linux/test_stack15_linux.sh` under WSL2/Xvfb/Mesa `llvmpipe`)

- **All 15 binaries passed `ldd -r` with 0 unresolved symbols.**
- **Farthest stage reached (zero crashes, matches and reaches retail graphics/texture-load stage):**
  - `LauncherMain` -> `filesystem_stdio.so` -> SDL2/X11 + 32 GL extension probes -> `engine.so` -> `materialsystem.so` -> `stdshader_dx9.so` -> `inputsystem.so` (`Did not detect any valid joysticks.`) -> `studiorender.so` -> `vgui2.so` -> `vguimatsurface.so` -> `soundemittersystem.so` -> `gameui.so` -> **`IDirect3DDevice9::Create: BackBufWidth: 640, BackBufHeight: 480, D3DFMT: 21`** -> **`GL sampler object usage: DISABLED`** -> **`CTexture::LoadTextureBitsFromFile`** -> **`CVideoMode_Common::DrawStartupGraphic` -> `SetupStartupGraphic`**.
- **Exact next blocker isolated (filesystem/content lookup, NOT crash/ABI/ToGL):**
  - `CVideoMode_Common::SetupStartupGraphic()` calls `Error("Can't find background image 'materials/console/background01.vtf'")`, which blocks in `CLauncherLoggingListener::Log` -> `SDL_ShowSimpleMessageBox` (`waitpid`) under headless Xvfb.
  - Likely cause: `filesystem_stdio.so` VPK/search-path mounting of symlinked `depot_551/left4dead2/pak01_dir.vpk` (confirmed VPK v1 `0x55aa1234`) or L4D2 startup-graphic path resolution. Next milestone should diagnose why `filesystem_stdio.so` did not resolve `materials/console/background01.vtf` (and `materials/dev/identitylightwarp.vtf`) from `pak01_dir.vpk`.

---

## 16. `filesystem_stdio.so` VPK Mount Fix (`-D_FILE_OFFSET_BITS=64`) & 15-Binary Boot to `matchmaking.so`

### Root Cause Evidence (`strace` + `stat`)

- `strace -f -e trace=%file` on the 15-binary stack showed `CPackedStore::CPackedStore` calling `RelativePathToFullPath(".../pak01_dir.vpk")` -> `CFileSystem_Stdio::FS_stat()` -> `statx(".../pak01_dir.vpk")` (kernel returned `0` twice), then immediately falling back to `statx(".../pak01") = -1 ENOENT` and leaving every `CPackedStore` empty.
- Checking `stat -L -c "%i"` on the symlinked `depot_551` VPKs showed 49-bit NTFS/9P inode numbers (`left4dead2/pak01_dir.vpk`: `ino=281474977129863 > UINT32_MAX`).
- Because `filesystem_stdio.so` was compiled as 32-bit i386 without `-D_FILE_OFFSET_BITS=64`, glibc 2.39's 32-bit `stat()` rejected every 64-bit inode with `EOVERFLOW` (`-1`), breaking `FS_stat()` on any modern 64-bit-inode filesystem (WSL2 9P/NTFS, XFS, Btrfs, ZFS, large ext4/overlayfs).
- `FS_stat(const char *, struct _stat *)` is internal to `filesystem/basefilesystem.h` (not exposed on `public/filesystem.h`), so enabling `-D_FILE_OFFSET_BITS=64` on `filesystem_stdio.so` is ABI-safe.

### Fix & Rebuilt Artifact

- Added `-D_FILE_OFFSET_BITS=64` to `build_filesystem_stdio()` in `replacements/linux/build_modules_linux.sh`.
- Rebuilt `/var/tmp/l4d2-linux-modules/filesystem_stdio.so`:
  - **Size:** `1,839,732 B`
  - **SHA-256:** `63830eb1aade621f045d4e4335406a53f24c7b71404dc7f71c48165496902218`
  - **`ldd -r` unresolved symbols:** **0**

### Before / After 15-Binary Boot Comparison (WSL2/Xvfb/Mesa `llvmpipe`)

| Run | `filesystem_stdio.so` | Farthest Stage Reached | Exact Blocker |
|---|---|---|---|
| Before (`5808911`) | 32-bit `stat` (`d63671ef...`) | `IDirect3DDevice9::Create` (`MultisampleType: 0`) -> `CTexture::LoadTextureBitsFromFile` (missing `identitylightwarp.vtf`) -> `SetupStartupGraphic()` | `Error("Can't find background image 'materials/console/background01.vtf'")` (all `pak01_dir.vpk` mounts failed with `EOVERFLOW`) |
| **After (`-D_FILE_OFFSET_BITS=64`)** | 64-bit `stat` (`63830eb1...`) | `pak01_dir.vpk` mounted cleanly -> `IDirect3DDevice9::Create` (`MultisampleType: 2`) -> **passed `SetupStartupGraphic()` & `DrawStartupGraphic()`** -> **game-module loading (`left4dead2/bin/matchmaking.so`)** | Retail `left4dead2/bin/matchmaking.so`: `undefined symbol: CreateDisposableKeyValuesSystem` (2021 retail ABI boundary on game modules `matchmaking.so`, `client.so`, `server.so`) |

*(Non-fatal observation for later rendering work: `Couldn't load vertex shader vertexlit_and_unlit_generic_vs20` / `vertexlit_and_unlit_generic_ps20b` was logged before `matchmaking.so` load; did not halt boot.)*

---

## 17. Linux Game Modules (`matchmaking.so`, `client.so`, `server.so`) & 18-Binary Stack Boot to Steam Gate

### Build Script & Artifacts (`replacements/linux/build_game3_linux.py`)

Compiled and linked all three 32-bit Linux game modules (`JOBS=8`) from the 2013 L4D2 source tree against our source-built `libtier0.so` / `libvstdlib.so` and temporary validation-only 2013 `libsteam_api.so`:

| Artifact (`left4dead2/bin/`) | Source TUs (+ source-built static libs) | Size (bytes) | SHA-256 | `ldd -r` Unresolved |
|---|---|---|---|---|
| `matchmaking.so` | 6 `matchmaking` + 32 `matchmakingbase` | `7,136,456` | `a75db0b359aff332df9af0d19f129058ac12efebc1f65a83bfe3a886d999c260` | **0** |
| `client.so` | 687 `client` + 3 `raytrace` + 1 `videocfg` (+ engine `vgui_controls`, `matsys_controls`) | `27,094,340` | `6e4bb91c3d284987dd58ee2800066a2289031cb73cd40a5597cc920c11f8bcb4` | **0** |
| `server.so` | 815 `server` + 5 `responselib` (+ engine `vgui_controls`) | `26,045,508` | `73d9c03b7ef6b6c28c57a896e22ece965bdfa004c995e694e2c1769c69b9e00c` | **0** |

### Minimal Focused Overlays & Generated Dependencies

- `overlay/game/client/clientmode_shared.cpp`: 1-line GCC 13 pointer-vs-zero fix (`GetLocalTeam() > 0` -> `GetLocalTeam() != NULL`).
- `overlay/public/crtmemdebug.cpp`: 3-line no-op `void InitCRTMemDebug(void) {}` for the Win32-only CRT debug heap helper omitted from the leak tree.
- `overlay/game/server/ai_stubs.cpp`: 1-line addition (`CAI_ClassScheduleIdSpace CAI_BaseNPC::gm_ClassScheduleIdSpace( true );`) matching Valve's existing GCC stub file for unused HL2 AI references.
- Generated VScript headers (`spawn_helper_nut.h`, `vscript_server_nut.h`, `director_tuning_base_script_nut.h`): already present in the leak tree under `game/server/Release_left4dead2/` (matching `$(IntDir)` in `server_base.vpc`).
- Temporary local 2013 `.a` archives linked (not committed, all source-present in `left-4-dead-2`, replacement pending): `gcsdk.a`, `bitmap.a`, `bonesetup.a`, `choreoobjects.a`, `dmxloader.a`, `mathlib.a`, `particles.a`, `particles_server.a`, `tier1.a`, `tier2.a`, `tier3.a`, `vtf.a`.

### 18-Binary Source-Built Stack Boot (`replacements/linux/test_stack18_linux.sh`, WSL2/Xvfb/Mesa `llvmpipe`)

- **All 18 source-built binaries** (`bin/`: `libtier0`, `libvstdlib`, `libtogl`, `launcher`, `shaderapidx9`, `filesystem_stdio`, `materialsystem`, `stdshader_dx9`, `engine`, `inputsystem`, `studiorender`, `vgui2`, `vguimatsurface`, `soundemittersystem`, `gameui`; `left4dead2/bin/`: `matchmaking`, `client`, `server`) passed `ldd -r` with **0 unresolved symbols**.
- **Farthest stage reached (zero crashes, matches retail Steam validation ceiling):**
  - `LauncherMain` -> `filesystem_stdio.so` (VPKs mounted) -> SDL2/X11 + 32 GL probes -> `engine.so` -> `materialsystem.so` -> `stdshader_dx9.so` -> all 6 support modules -> `IDirect3DDevice9::Create` (`640x480`, `D3DFMT: 21`, `MultisampleType: 2`) -> `SetupStartupGraphic()` & `DrawStartupGraphic()` -> **`matchmaking.so` loaded** -> **`client.so` loaded** -> **`server.so` loaded (`Game.so loaded for "Left 4 Dead 2"`)** -> `Host_Init()` -> `SV_InitGameDLL()`.
- **Exact next blocker (Steam gate only — no remaining ABI/graphics/filesystem/game-module blockers):**
  - `SV_InitGameDLL()` calls `Error("Steam is not running. You must start Steam in order to play this game.\n")` -> `Sys_MessageBox` (confirmed via GDB on frame `#9` / `#14`), because the temporary validation-only 2013 `libsteam_api.so` cannot connect to a running Steam client in this headless environment.
  - Next milestone: build the Linux 32-bit offline `libsteam_api.so` replacement (mirroring the Windows `steam_api_stub` reconstruction) to pass `SteamAPI_Init()` / `SV_InitGameDLL()` and boot into `c1m1_hotel`.

---

## 18. Linux Offline `libsteam_api.so` Replacement & 19-Binary Boot Past Steam Gate

### Design & Portal 2 Comparison

- Our existing `replacements/steam/steam_api_l4d2.cpp` + `steam_networking_l4d2.h` (already validated on Windows) compiles directly against L4D2's exact 2013 `public/steam/isteam*.h` headers, avoiding any interface-version drift from Portal 2's Steam replacement (`coldsofthardware/portal2-reconstruction` `bdd015e`) and guaranteeing matching GCC i386 `CSteamID` return-by-value ABI (`sret`) with all 18 source-built L4D2 Linux modules.
- Added a clean POSIX/pthread compatibility header `replacements/steam/steam_platform_compat.h` (`CRITICAL_SECTION` -> recursive `pthread_mutex_t`, `GetTickCount` -> `clock_gettime(CLOCK_MONOTONIC)`, `Interlocked*` -> `__sync_*`, POSIX UDP sockets + `pthread_create`, `__attribute__((destructor))` trace flush) while keeping Windows builds unchanged.
- All 23 Steam symbols imported by our 18 Linux binaries (`SteamAPI_InitSafe`, `SteamAPI_Shutdown`, `SteamAPI_RunCallbacks`, `SteamAPI_IsSteamRunning`, `SteamAPI_RegisterCallback`, `SteamAPI_RegisterCallResult`, `SteamAPI_UseBreakpadCrashHandler`, `SteamClient`, `SteamGameServer_InitSafe`, `g_pSteamClientGameServer`, etc.) are exported.

### Artifact (`replacements/steam/build_linux.sh`)

- **Path:** `/var/tmp/l4d2-linux-steam/libsteam_api.so`
- **Size:** `263,836 B`
- **SHA-256:** `dbff2f64abbfa5b0aaec911e8261bdcf21b7aa99a71b632ae0f3cd6e31d8fcd2`
- **Exported Steam symbols:** `583` (`nm -D --defined-only`)
- **`ldd -r` unresolved symbols:** **0** (and **0** unresolved across all 19 binaries in `test_stack18_linux.sh` with `USE_REPLACEMENT_STEAM_API=1`)

### 19-Binary Boot Evidence (`USE_REPLACEMENT_STEAM_API=1`, WSL2/Xvfb/Mesa `llvmpipe`)

- **Steam gate PASSED:** Zero `[S_API FAIL]` messages and zero `"Steam is not running"` dialog. `SV_InitGameDLL()` succeeded cleanly.
- **Runtime Steam trace (`L4D2_STEAM_TRACE=/var/tmp/stack19_steam_trace.log`, 57 unique entries):** Resolved all 15 requested 2013 interfaces:
  - `SteamUser016`, `SteamFriends013`, `SteamUtils005`, `SteamMatchMaking009`, `SteamMatchMakingServers002`, `STEAMUSERSTATS_INTERFACE_VERSION011`, `STEAMAPPS_INTERFACE_VERSION005`, `SteamNetworking005`, `STEAMREMOTESTORAGE_INTERFACE_VERSION010`, `STEAMSCREENSHOTS_INTERFACE_VERSION002`, `STEAMHTTP_INTERFACE_VERSION002`, `STEAMUNIFIEDMESSAGES_INTERFACE_VERSION001`, `SteamGameCoordinator001`, `SteamGameServer011`, `SteamGameServerStats001`.
- **Remaining fail-closed surfaces:** Remote Storage cloud/workshop enumeration, HTTP requests, Unified Messages, Game Coordinator, UserStats/Achievements cloud sync, and Steam Matchmaking lobbies remain typed fail-closed offline surfaces (no external Steam backend).
- **Exact next blocker isolated (leak-tree bug in `engine.so`, past `SV_InitGameDLL()`):**
  - Boot advanced into `Host_Init()` -> `CEngineVGui::Init()` -> `CEnginePerfTools::InstallPerformanceToolsUI()` -> `CPropFadeUIPanel::CPropFadeUIPanel()` -> `vgui::ComboBox::AddItem()` -> `KeyValues::SetString("text", value=0x1)` (`SIGSEGV`).
  - Root cause in `engine/perfuipanel.cpp:140`: loop runs `for ( i = 0; i < PERF_TOOL_COUNT; i++ )` over `s_pFadeVisualizeLabel[VISUALIZE_TYPE_COUNT]`, reading out-of-bounds past the static label array (`0x1`) into `ComboBox::AddItem`.

---

## 19. `engine/perfuipanel.cpp` Fix & 19-Binary Boot Through `CEngineVGui::Init()` to `ClientDLL_Init()`

### Fix & Rebuilt `engine.so`

- Confirmed in `engine/perfuipanel.cpp:107-143`: `CPropFadeUIPanel::s_pFadeVisualizeLabel` has size `VISUALIZE_TYPE_COUNT` (`3`: `"No visualization"`, `"Show Fade Distance"`, `"Show Fade Screen Width"`), matching `new ComboBox(this, "VisualizeMode", VISUALIZE_TYPE_COUNT, false)`. Line 140 had a copy-paste typo iterating `i < PERF_TOOL_COUNT` instead of `VISUALIZE_TYPE_COUNT`.
- Added minimal 1-line overlay `overlay/engine/perfuipanel.cpp` (`PERF_TOOL_COUNT` -> `VISUALIZE_TYPE_COUNT`).
- Rebuilt `/var/tmp/l4d2-linux-engine/engine.so`:
  - **Size:** `16,269,012 B`
  - **SHA-256:** `b1bc7d91f4181bdf6a527d2703b8214ffd40aa083e92c1dee2057fb09eebd10e`
  - **`ldd -r` unresolved symbols:** **0**

### 19-Binary Boot Evidence (WSL2/Xvfb/Mesa `llvmpipe`, Replacement `libsteam_api.so`)

- **Menu/idle boot (`-game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -console`) and `+map c1m1_hotel`:**
  - Zero crashes (`SIGSEGV` eliminated).
  - Cleanly traversed: `LauncherMain` -> `filesystem_stdio.so` (VPKs mounted) -> SDL2/X11 + 32 GL probes -> `IDirect3DDevice9::Create` (`640x480`, `D3DFMT: 21`, `MultisampleType: 2`) -> `SetupStartupGraphic()` -> `matchmaking.so` -> `client.so` -> `server.so` (`Game.so loaded for "Left 4 Dead 2"`) -> `SV_InitGameDLL()` (Steam gate passed) -> **`CEngineVGui::Init()` passed** (pixel shaders `shadow_ps20b` created via ToGL) -> `Host_Init()` -> `ClientDLL_Init()`.
- **Exact next blocker isolated (client initialization, NOT crash/Steam/ToGL/ABI):**
  - `ClientDLL_Init()` calls `Sys_Error("Client.dll Init() in library client failed.")` -> `Sys_MessageBox` (confirmed via GDB frame `#9`/`#12`), blocking headlessly on the X11 dialog.
  - Cause: `CHLClient::Init(...)` in source-built `client.so` returned `false` (next step: trace which sub-system check inside `CHLClient::Init()` returns `false`).

---

## 20. `CHLClient::Init()` Fix (`valve_avi.so` + `launcher.so` `-DBINK_VIDEO=1`) & Full 20-Binary Boot Into `c1m1_hotel`

### Root Cause (GDB Trace of `CHLClient::Init`)

- Breaking on `CHLClient::Init` and logging every `appSystemFactory(name)` call showed the first 20 interfaces succeeded (`VEngineClient013` through `InputSystemVersion001`), then `factory("VBik001")` returned `NULL`, immediately triggering `Sys_Error("Client.dll Init() in library client failed.")`.
- Two causes combined:
  1. Retail 2021 `bin/valve_avi.so` failed `dlopen` with `undefined symbol: CreateDisposableKeyValuesSystem` against our 2013 `libvstdlib.so`.
  2. `launcher/launcher.cpp:712` guards `{ "valve_avi" DLL_EXT_STRING, BIK_INTERFACE_VERSION }` under `#if defined( BINK_VIDEO )` (enabled on `$LINUXALL` by `vpc_scripts/source_video_base.vpc`), which was missing from `LAUNCHER_FLAGS` in `replacements/togl/build_consumers_linux.sh`.

### Minimal Fix & Rebuilt Artifacts

- Built `valve_avi.so` from our existing 71-line no-op `VAvi001`/`VBik001` stub `overlay/avi/bink.cpp` (zero Bink SDK, zero codecs; added `build_valve_avi()` to `replacements/linux/build_modules_linux.sh` and wired into `replacements/linux/test_stack18_linux.sh`):
  - `/var/tmp/l4d2-linux-modules/valve_avi.so`: `138,512 B`, `sha256: 4d7ba5d27b3e38773a787eff1920a00a99a42c72d1539f060ae4ab06f92ae4bf`, exports `CreateInterface` (`VAvi001`/`VBik001`), **`0` unresolved symbols** (links temporary `tier1.a`).
- Added `-DBINK_VIDEO=1` to `LAUNCHER_FLAGS` in `replacements/togl/build_consumers_linux.sh` and rebuilt:
  - `/var/tmp/l4d2-linux-consumers/launcher.so`: `976,388 B`, `sha256: ca0fd2caa409e71289fb01fc582a7df890f40397fbaaa5bce34602a0b0c0db30`, **`0` unresolved symbols**.

### 20-Binary Boot Evidence (WSL2/Xvfb/Mesa `llvmpipe`, Replacement `libsteam_api.so`)

- **Menu/idle boot (before `en_US.UTF-8` locale):** Passed `CHLClient::Init()`, `serverGameDLL->PostInit()`, `g_ClientDLL->PostInit()`, `EngineVGui()->PostInit()`, wrote `cfg/config.cfg` and `console.log`, then paused at `Host_PostInit()` (`engine/host.cpp:4143`) on the Linux `setlocale("en_US.UTF-8")` warning dialog because WSL2 Ubuntu lacked `en_US.UTF-8`.
- **`+map c1m1_hotel` with `LC_ALL=en_US.UTF-8` (90s run, zero crashes, zero message boxes):**
  - `Opened Steam Socket NS_SERVER ( virtual port 27015 )` & `NS_CLIENT ( virtual port 27005 )` via our offline `libsteam_api.so`.
  - `---- Host_NewGame ----` -> **`Host_NewGame on map c1m1_hotel`** -> `Executing listen server config file`.
  - `VSCRIPT: Running mapspawn.nut` -> `CSpeechScriptBridge initializing... HSCRIPT loaded successfully` -> **`Initializing Director's script`**.
  - World entities spawned (`fire13_template`, `fire_ballroom_*`, `inferno02-template`).
  - Live frame presentation verified via GDB at `t=85s`: `hl2_linux` alive and actively presenting frames through MIT `libtogl.so` (`GLMContext::Present(CGLMTex*)` -> `GLMContext::Blit2(...)` -> Mesa `llvmpipe`).
- **Non-fatal observations for later milestones:**
  - `mapspawn.nuc` logged `the index 'GetMapName' does not exist` (2021 retail VScript vs 2013 `server.so` VScript bindings — non-fatal; Director + world spawn continued).
  - Missing `resource/linux_fonts/*.ttf` / `marlett.ttf` warnings and `DebugLuxels`/`FillRate` debug-shader warnings (non-fatal).
  - Linux host requires `en_US.UTF-8` locale generated (`locale-gen en_US.UTF-8`) to avoid the `Host_PostInit()` warning dialog.

---

## 21. Rendered-Frame Verification (`+map c1m1_hotel`, Xvfb/Mesa `llvmpipe`)

### Capture Method

- Script: `replacements/linux/capture_frames_linux.py` (launches `Xvfb :97 -screen 0 640x480x24 -fbdir /var/tmp/l4d2-linux-fb`, boots the 20-binary source-built stack with offline `libsteam_api.so` and `+map c1m1_hotel`, reads XWD v7 framebuffer snapshots via `struct` + Pillow, saves PNGs locally outside Git under `/var/tmp/l4d2-linux-frames*`, and logs per-frame pixel statistics + `console.log` line counts).

### Per-Timestamp Pixel Statistics & Visual Verdict

| Timestamp | `console.log` stage | Non-black % | Unique RGB | Mean RGB | Visual Verdict (direct inspection) |
|---|---|---:|---:|---|---|
| `t=15s` | Startup / `UpdateSystemLevel` | `81.81%` | `39,382` | `(83.4, 67.0, 31.8)` | Crisp L4D2 startup splash (`background01.vtf`) + VGUI `"Loading..."` text |
| `t=40s`–`t=85s` | Listen server -> `String Table` -> `Initiating Reserved Wanderers` | `99.74%` | `92,685`–`92,782` | `(93.9, 78.2, 66.6)` | Crisp Dead Center campaign loading poster (`"Joining a Campaign game. Starring: Coach, Ellis, Nick, Rochelle"`) + advancing VGUI progress bar + cursor |
| `t=105s` | `Survivor unpaused the game` | `0.00%`–`0.33%` | `1`–`3` | `(0.0, 0.0, 0.0)` | Dead Center intro black `env_fade` just beginning to fade in (slow under software `llvmpipe`) |
| `t=135s` | In-game (`c1m1_hotel` intro) | `100.00%` | `23,547` | `(195.4, 190.1, 173.4)` | **Actual 3D world geometry:** Dead Center rooftop helicopter intro cutscene (skybox, fog/HDR bloom, cell tower, rooftop structures, power lines, helicopter overhead) |
| `t=165s` | In-game (`c1m1_hotel` spawn) | `100.00%` | `7,537` | `(49.6, 54.5, 49.9)` | **Actual 3D world geometry:** Hotel rooftop spawn area (bump-mapped stucco wall, lightmapped stairwell doorway with conduit pipes, floodlight, folding table with red first-aid kits and weapons) |

### Summary Verdict

- **PASS — full 3D world rendering verified on Linux:** The 20-binary source-built stack with MIT `libtogl.so` and offline `libsteam_api.so` renders startup UI, Dead Center loading UI, and full 3D `c1m1_hotel` world geometry (skybox, lightmaps, bump-mapped brushwork, dynamic props, fog/bloom) cleanly with **zero crashes, zero missing-texture checkerboards, and zero framebuffer corruption**.
- **Non-fatal items observed (for later milestones):**
  - `mapspawn.nuc` VScript `GetMapName` warning (2021 retail script vs 2013 `server.so`).
  - Missing `resource/linux_fonts/*.ttf` / `marlett.ttf` warnings (VGUI text still rendered via fallback fonts).
  - Non-fatal `dev/bloomadd` / `dev/fade_blur` `$basetexture` warnings and `shadow_ps20b` centroid-mask warnings.
  - Note: No screenshots or game-content captures are committed to Git; local verification frames live under `/var/tmp/l4d2-linux-frames/` and `/var/tmp/l4d2-linux-frames2/`.

---

## 22. Post-Boot Linux Runtime Warning Triage (`c1m1_hotel`, `linux-togl-replacement`)

Audited all recurring warnings/errors from `left4dead2/console.log` and unbuffered stdout/stderr across the validated 20-binary `c1m1_hotel` boot plus targeted probes (audio without `-nosound`, `SDL_AUDIODRIVER=dummy`, VScript/Director symbols, font lookup, shader warnings, and SDL2 input).

### Warning & Subsystem Triage Table

| Warning / Subsystem | Exact Text / Probe Result | Source Module / File | Freq | Impact | Classification & Concrete Remediation Plan |
|---|---|---|---:|---|---|
| **VScript `mapspawn.nuc` (`GetMapName`)** | `AN ERROR HAS OCCURED [the index 'GetMapName' does not exist]` in `left4dead2/scripts/vscripts/mapspawn.nuc` line 33 | `server.so` (`game/server/terror/director.cpp:571` `BEGIN_SCRIPTDESC_ROOT(CDirector)`) vs 2021 retail `mapspawn.nuc` | 1/map | **Gameplay logic** (aborts remainder of `mapspawn.nuc`; Director still initializes) | **Real 2013-vs-2021 VScript drift.** Retail 2021 `server.so` exposes 4 post-2013 `CDirector` script methods (`GetGameModeBase`, `GetMapName`, `GetSurvivorSet`, `IsL4D1Campaign`) missing from 2013 `director.cpp`. **Plan:** Add those `CDirector` script bindings in `overlay/game/server/terror/director.cpp` and verify `mapspawn.nuc` completes with zero errors. |
| **Missing `resource/linux_fonts/*.ttf` & `marlett.ttf`** | `Couldn't find custom font file 'resource/linux_fonts/DejaVuSans*.ttf'` / `Liberation*.ttf` (7x) & `resource/marlett.ttf` (1x); `m_face->glyph->bitmap.width is 0 for ch:32 Trade Gothic Bold` (2x) | `vguimatsurface.so` reading `platform/resource/sourcescheme.res:988-994`; `marlett.ttf` lives at `platform/vgui/fonts/marlett.ttf` | 10/boot | **Cosmetic / log noise** (VGUI text renders crisply via fallback fonts in `frame_t015s.png`/`frame_t085s.png`) | **Non-blocker.** `depot_551` does not ship `resource/linux_fonts/`; `ch:32` is ASCII space (empty glyph bitmap is expected). **Plan:** Optional low-priority fontconfig/search-path wiring if non-Latin/console glyph parity is later needed. |
| **Post-process `$basetexture` warnings** | `Requesting texture value from var "$basetexture" which is not a texture value (material: dev/bloomadd, dev/no_pixel_write, dev/lumcompare, dev/halo_add_to_screen, dev/blurgaussian_3x3, dev/fade_blur)` | `materialsystem.so` (`materialsystem/cmaterialvar.cpp:1196`) | 6/map | **Log noise** (HDR/bloom visibly rendered in `frame_t135s.png`) | **Non-blocker.** Standard Source engine warning when post-process materials bind procedural render targets (`_rt_FullFrameFB`) dynamically. No fix needed. |
| **ToGL `shadow_ps20b` centroid mask** | `IDirect3DDevice9::CreatePixelShader: shaderapi's centroid mask (0x0000000E) differs from mask derived from shader name (0x0000001F) for shader ps-file shadow_ps20b` | `libtogl.so` (`replacements/togl/linuxwin/dxabstract.cpp:3854`) | 2/boot | **Log noise** (informational ToGL diagnostic; intentionally uses shader-name mask to keep VS/PS aligned) | **Non-blocker.** Confirmed intentional in ToGL source comments. No fix needed. |
| **Debug shaders (`DebugLuxels`, `FillRate`, `DebugNormalMap`, `DebugDrawEnvmapMask`, `DebugDepth`)** | `Error: Material "..." uses unknown shader "..."` | `materialsystem.so` (debug-only shaders from `stdshader_dbg`, not part of release `stdshader_dx9.so`) | 6/boot | **Cosmetic / dev-only** | **Non-blocker.** Only affects debug visualization convars (`mat_luxels`, `mat_fillrate`, etc.). `vertexlit_and_unlit_generic_*` did **not** appear during `c1m1_hotel` rendering. |
| **`engine/preloadtexture` refcount** | `Material engine/preloadtexture has bad reference count 0 when being bound` | `materialsystem.so` | 102/boot | **Log noise** (startup preload only; zero visual defect) | **Non-blocker.** Standard Source startup noise. |
| **Audio (`SDLAUDIO` / OpenAL)** | Without `-nosound`: `SDLAUDIO: SDL_OpenAudioDevice() failed: ALSA: Couldn't open audio device: No such file or directory`. With `SDL_AUDIODRIVER=dummy` (without `-nosound`): **0 audio errors**, boots cleanly into `c1m1_hotel` (`Host_NewGame`). | `engine.so` (`engine/audio/private/snd_dev_sdl.cpp:237`; OpenAL is only used for mic capture in `voice_record_openal.cpp`) | 1/boot (headless) | **Environment-only** (no ALSA card 0 inside headless WSL2; clean fallback, zero crash) | **Working on Linux.** Real Linux desktops use PulseAudio/PipeWire/ALSA via SDL2; headless/CI tests can use `SDL_AUDIODRIVER=dummy` or `-nosound`. No audio replacement needed. |
| **Input (`inputsystem.so` / SDL2)** | `Did not detect any valid joysticks.` (expected under Xvfb); SDL2 X11 window + mouse cursor rendered cleanly (`frame_t085s.png`), `Survivor unpaused the game` processed cleanly | `inputsystem.so` + `launcher.so` (`appframework/sdlmgr.cpp`) | 1/boot | **None in headless probe** | **No init blocker.** Interactive mouse-look/keyboard gameplay input should be verified in a real X11/Wayland desktop session during gameplay validation. |
| **Misc map/cvar log noise** | `Parent cvar in server.dll not allowed (spit_scaling_min_scale)`, `UpdateSystemLevel: ConVar mat_queue_mode...`, `Can't use cheat cvar fog_*`, `String Table dictionary... should be rebuilt`, `Invalid counterterrorist spawnpoint`, `point_template` missing entities | `server.so` / `engine.so` / retail `c1m1_hotel.bsp` | varies | **Log noise** (standard retail L4D2 console output) | **Non-blocker.** Present in stock retail L4D2 as well. |

### Triage Verdict

- **Only 1 real post-boot functional issue identified:** 2013 `server.so` lacks the 4 post-2013 `CDirector` VScript methods (`GetMapName`, `GetGameModeBase`, `GetSurvivorSet`, `IsL4D1Campaign`) expected by retail 2021 `mapspawn.nuc`.
- **All other prioritized warnings** (`linux_fonts`, `dev/bloomadd`, `shadow_ps20b`, debug shaders, `preloadtexture`, headless ALSA fallback, joystick count) are **cosmetic/log noise or headless-WSL2 environment artifacts**, not rendering/audio/input blockers.

---

## 23. `CDirector` VScript Compatibility (`GetGameModeBase`, `GetMapName`, `GetSurvivorSet`, `IsL4D1Campaign`)

### Proven Signatures & Source Implementation

- Confirmed in retail 2021 `server.so` that all four methods live on `CDirector` (`BEGIN_SCRIPTDESC_ROOT( CDirector, "The director" )`) immediately between `GetGameMode` and `IsSinglePlayerGame`, and all four map directly to existing 2013 server helpers:
  - `const char *CDirector::GetGameModeBase()` — already existed at `game/server/terror/director.h:348` / `director.cpp:933`; exposed via `DEFINE_SCRIPTFUNC`.
  - `const char *CDirector::GetMapName()` — returns `STRING( gpGlobals->mapname )`.
  - `int CDirector::GetSurvivorSet()` — delegates to `CTerrorGameRules::GetSurvivorSet()` (`1` = L4D1, `2` = L4D2).
  - `bool CDirector::IsL4D1Campaign()` — delegates to `CTerrorGameRules::IsL4D1Campaign()`.
- Added narrow overlays `overlay/game/server/terror/director.h` and `overlay/game/server/terror/director.cpp` (non-virtual methods; zero layout/vtable change) and added `-I{OVERLAY_ROOT}/game/server/terror` ahead of `{SRC_ROOT}/game/server/terror` in `replacements/linux/build_game3_linux.py`.
- Rebuilt `/var/tmp/l4d2-linux-game3/server.so`:
  - **Size:** `26,045,908 B`
  - **SHA-256:** `286e13136c60443e9aa4ed9b3b1285a29de8b3ea0f899ca22bcfc6ab298c3e7f`
  - **`ldd -r` unresolved symbols:** **0**

### `+map c1m1_hotel` Verification Evidence

- **`mapspawn.nuc` line-33 `GetMapName` abort eliminated:**
  ```text
  VSCRIPT: Running mapspawn.nut
  CSpeechScriptBridge initializing...
  	HSCRIPT loaded successfully
  Initializing Director's script
  ```
- **Next VScript incompatibility exposed (stopped here per scope):** Once `mapspawn.nuc` completed and registered `anv_mapfixes.nuc`'s `OnGameEvent_player_connect_full` handler, player connect hit:
  ```text
  AN ERROR HAS OCCURED [the index 'HasPlayerControlledZombies' does not exist]
  *FUNCTION [unknown()] .../left4dead2/scripts/vscripts/anv_mapfixes.nuc line [95]
  *FUNCTION [OnGameEvent_player_connect_full()] .../left4dead2/scripts/vscripts/anv_mapfixes.nuc line [44]
  ```
  (`HasPlayerControlledZombies` is the next post-2013 `CDirector` VScript method expected by 2020 Last Stand `anv_mapfixes.nuc`.)

---

## 24. Full `CDirector` VScript Parity Inventory & `anv_mapfixes.nuc` Verification

### Retail 2021 vs 2013 Source `CDirector` Diff (54 Retail Bindings: 23 Present in 2013, 31 Added)

Extracting the complete `BEGIN_SCRIPTDESC_ROOT( CDirector, "The director" )` string block from retail 2021 `server.so` (`0xccd1f1`) identified **31** post-2013 `CDirector` bindings absent from 2013 `game/server/terror/director.cpp`, plus **1** global VScript function (`HasPlayerControlledZombies`, `0xd3dba2` in retail `server.so`, NOT a `CDirector` method) required by `anv_mapfixes.nuc:95`. Every one of the 32 maps directly to existing 2013 server C++ helpers:

| # | Script Name (Retail 2021) | Scope / Neighbors | Signature / Return Type | 2013 Source Backing & Status |
|---|---|---|---|---|
| 1 | `GetGameModeBase` | `CDirector` (after `GetGameMode`) | `const char *()` | Existing `CDirector::GetGameModeBase()` (`director.cpp:933`) — **implemented** |
| 2 | `GetMapName` | `CDirector` (after `GetGameModeBase`) | `const char *()` | `STRING( gpGlobals->mapname )` — **implemented** |
| 3 | `GetSurvivorSet` | `CDirector` (after `GetMapName`) | `int()` | `CTerrorGameRules::GetSurvivorSet()` — **implemented** |
| 4 | `IsL4D1Campaign` | `CDirector` (after `GetSurvivorSet`) | `bool()` | `CTerrorGameRules::IsL4D1Campaign()` — **implemented** |
| 5 | `WarpAllSurvivorsToCheckpoint` | `CDirector` (after `ClearCachedBotQueries`) | `void()` | `WarpToCheckpoint()` (`playerrespawn.cpp:132`) — **implemented** |
| 6 | `WarpAllSurvivorsToBattlefield` | `CDirector` (after #5) | `void()` | `WarpToBattlefield()` (`playerrespawn.cpp:110`) — **implemented** |
| 7 | `WarpAllSurvivorsToFinale` | `CDirector` (after #6) | `void()` | `WarpToFinale()` (`playerrespawn.cpp:92`) — **implemented** |
| 8 | `AreAllSurvivorsInFinaleArea` | `CDirector` (after #7) | `bool()` | Existing `CDirector::AreAllSurvivorsInFinaleArea()` — **implemented** |
| 9 | `GetMapNumber` | `CDirector` (after #8) | `int()` | Existing `CDirector::GetMapNumber()` — **implemented** |
| 10 | `IsAnySurvivorBypassingTank` | `CDirector` (after #9) | `bool()` | Existing `CDirector::IsAnySurvivorBypassingTank()` — **implemented** |
| 11 | `IsAnySurvivorInExitCheckpoint` | `CDirector` (after #10) | `bool()` | Existing `CDirector::IsAnySurvivorInExitCheckpoint()` — **implemented** |
| 12 | `IsAnySurvivorInStartArea` | `CDirector` (after #11) | `bool()` | Existing `CDirector::IsAnySurvivorInStartArea()` — **implemented** |
| 13 | `IsFinale` | `CDirector` (after #12) | `bool()` | Existing `CDirector::IsFinale()` — **implemented** |
| 14 | `IsFinaleEscapeInProgress` | `CDirector` (after #13) | `bool()` | Existing `CDirector::IsFinaleEscapeInProgress()` — **implemented** |
| 15 | `IsFinaleVehicleReady` | `CDirector` (after #14) | `bool()` | Existing `CDirector::IsFinaleVehicleReady()` — **implemented** |
| 16 | `IsFirstMapInScenario` | `CDirector` (after #15) | `bool()` | Existing `CDirector::IsFirstMapInScenario()` — **implemented** |
| 17 | `IsPlayingIntro` | `CDirector` (after #16) | `bool()` | Existing `CDirector::IsPlayingIntro()` — **implemented** |
| 18 | `IsSessionStartMap` | `CDirector` (after #17) | `bool()` | Existing `CDirector::IsSessionStartMap()` — **implemented** |
| 19 | `GetTotalElapsedMissionTime` | `CDirector` (after #18) | `int()` | Existing `CDirector::GetTotalElapsedMissionTime()` — **implemented** |
| 20 | `IsFinaleWon` | `CDirector` (after #19) | `bool()` | Existing `CDirector::IsFinaleWon()` — **implemented** |
| 21 | `GetMissionWipes` | `CDirector` (after #20) | `int()` | Existing `CDirector::GetMissionWipes()` — **implemented** |
| 22 | `AreAllSurvivorsInBattlefield` | `CDirector` (after #21) | `bool()` | `GetScriptedEventManager()->AreAllSurvivorsInBattlefield()` — **implemented** |
| 23 | `GetClosestCharacterWhoIsIT` | `CDirector` (after #22) | `HSCRIPT( HSCRIPT )` | `GetTacticalServices()->GetClosestCharacterWhoIsIT( pChar )` — **implemented** |
| 24 | `GetClosestSurvivor` | `CDirector` (after #23) | `HSCRIPT( const Vector & )` | `GetTacticalServices()->GetClosestSurvivor( origin )` — **implemented** |
| 25 | `GetHighestFlowSurvivor` | `CDirector` (after #24) | `HSCRIPT()` | `GetTacticalServices()->GetHighestFlowSurvivor()` — **implemented** |
| 26 | `GetLowestFlowSurvivor` | `CDirector` (after #25) | `HSCRIPT()` | `GetTacticalServices()->GetLowestFlowSurvivor()` — **implemented** |
| 27 | `GetRandomSurvivor` | `CDirector` (after #26) | `HSCRIPT()` | `GetTacticalServices()->GetRandomSurvivor()` — **implemented** |
| 28 | `IsLocationFoggedToSurvivors` | `CDirector` (after #27) | `bool( const Vector & )` | Existing `CDirector::IsLocationFoggedToSurvivors()` — **implemented** |
| 29 | `RegisterForbiddenTarget` | `CDirector` (after #28) | `void( HSCRIPT )` | `CDirector::RegisterForbiddenTarget( ToEnt( h ) )` — **implemented** |
| 30 | `UnregisterForbiddenTarget` | `CDirector` (after #29) | `void( HSCRIPT )` | `CDirector::UnregisterForbiddenTarget( ToEnt( h ) )` — **implemented** |
| 31 | `GetClosestActivePipeBomb` | `CDirector` (after #30) | `HSCRIPT( const Vector & )` | `ToHScript( GetClosestActivePipeBomb( origin ) )` — **implemented** |
| +1 | `HasPlayerControlledZombies` | Global (`vscript_server.cpp`, next to `Script_IsSoundPrecached`) | `bool()` | `CTerrorGameRules::HasPlayerControlledZombies()` — **implemented** |

### Rebuilt Artifact & `+map c1m1_hotel` Validation

- **Source overlays:** `overlay/game/server/terror/director.h`, `overlay/game/server/terror/director.cpp`, and `overlay/game/server/vscript_server.cpp`.
- **Rebuilt `/var/tmp/l4d2-linux-game3/server.so`:**
  - **Size:** `26,055,492 B`
  - **SHA-256:** `3bb9cfe590e248f9259395d93d54a816abb1c96f2abfc2d218623270d01f4861`
  - **`ldd -r` unresolved symbols:** **0**
- **`+map c1m1_hotel` (100s run under 20-binary stack, `LC_ALL=en_US.UTF-8`):**
  - **ZERO `AN ERROR HAS OCCURED` VScript errors across the entire boot.**
  - `mapspawn.nut` completed (`HSCRIPT loaded successfully` -> `Initializing Director's script`).
  - `anv_mapfixes.nuc` (`OnGameEvent_player_connect_full`) completed past line 95 and printed:
    ```text
    Anniversary Map Fixes: Restart with Launch Option -dev to reveal verbose entity debug dumps.
    Anniversary Demo Mode: Run "script_execute z_developer_showupdate" >> "script ShowUpdate()".
    NextBot tickrate changed from 0 (0.000ms) to 3 (0.100ms)
    Initiating Reserved Wanderers
    Survivor unpaused the game
    ```
- **Remaining non-Director VScript gap (not yet needed on `c1m1_hotel`):** Retail 2021 `vscript_server.cpp` also added ~25 other post-2013 global/entity/NetProps script helpers (`Script_ClientPrint`, `ScriptEmitAmbientSoundOn`, `Script_ScreenShake`, `Script_ScreenFade`, `Script_PrecacheModel`, `Script_IsDedicatedServer`, `NetProps`, etc.) that were not triggered by `c1m1_hotel` boot but may be needed by other maps, mutations, or Workshop scripts.

---

## 25. Global & `NetProps` VScript Parity Inventory & Dual-Map Validation

### Retail 2021 vs 2013 Source Global & `NetProps` Diff (30 Post-2013 Globals + `CNetPropManager` 23 Methods)

Extracting the retail 2021 `server.so` global registration block after `Script_GetFrameCount` (`0xd3da01` / `0xd40168`) and `CNetPropManager` (`0xd3d046`) identified **30** post-2013 global VScript functions plus the **`NetProps` (`CNetPropManager`)** singleton (23 methods). **28/30** globals and all **23** `NetProps` methods are implemented in `overlay/game/server/netpropmanager_l4d2.h`, `overlay/game/server/vscript_global_parity_l4d2.h`, and `overlay/game/server/vscript_server.cpp`; **2** globals (`QueueSpeak`, `RushVictim`) are explicitly deferred because their 2013 response-criteria / mob-rush internal helpers differ from 2020 Last Stand overloads.

| # | Script Name (Retail 2021) | Retail Symbol / Evidence | Signature / Semantics | Status & 2013 Backing |
|---|---|---|---|---|
| 1 | `ClientPrint` | `Script_ClientPrint` (`0xd3da2d`) | `void( HSCRIPT hPlayer, int iDest, const char *msg )` | **Implemented** (`UTIL_ClientPrintAll` / `ClientPrint`) |
| 2 | `EmitAmbientSoundOn` | `ScriptEmitAmbientSoundOn` (`0xd3da40`) | `void( const char *snd, float vol, int lvl, int pitch, HSCRIPT hEnt )` | **Implemented** (`enginesound->EmitAmbientSound`) |
| 3 | `StopAmbientSoundOn` | `ScriptStopAmbientSoundOn` (`0xd3da59`) | `void( const char *snd, HSCRIPT hEnt )` | **Implemented** (`pEnt->StopSound`) |
| 4 | `SetFakeClientConVarValue` | `Script_SetFakeClientConVarValue` (`0xd3da72`) | `void( HSCRIPT hPlayer, const char *cvar, const char *val )` | **Implemented** (`engine->SetFakeClientConVarValue`) |
| 5 | `ScreenShake` | `Script_ScreenShake` (`0xd3da8b`) | `void( Vector, float, float, float, float, int, bool )` | **Implemented** (`UTIL_ScreenShake`) |
| 6 | `ScreenFade` | `Script_ScreenFade` (`0xd3da9e`) | `void( HSCRIPT, int r, int g, int b, int a, float, float, int )` | **Implemented** (`UTIL_ScreenFadeAll` / `UTIL_ScreenFade`) |
| 7 | `PrecacheModel` | `Script_PrecacheModel` (`0xd3dac2`) | `int( const char *model )` | **Implemented** (`CBaseEntity::PrecacheModel`) |
| 8 | `PrecacheSound` | `Script_PrecacheSound` (`0xd3dae9`) | `bool( const char *sound )` | **Implemented** (`CBaseEntity::PrecacheScriptSound`) |
| 9 | `IsModelPrecached` | `Script_IsModelPrecached` (`0xd3dafe`) | `bool( const char *model )` | **Implemented** (`engine->IsModelPrecached`) |
| 10 | `GetModelIndex` | `Script_GetModelIndex` (`0xd3db16`) | `int( const char *model )` | **Implemented** (`modelinfo->GetModelIndex`) |
| 11 | `IsDedicatedServer` | `Script_IsDedicatedServer` (`0xd3db2b`) | `bool()` | **Implemented** (`engine->IsDedicatedServer`) |
| 12 | `GetListenServerHost` | `Script_GetListenServerHost` (`0xd3db44`) | `HSCRIPT()` | **Implemented** (`ToHScript( UTIL_GetListenServerHost() )`) |
| 13 | `GetSoundDuration` | `Script_GetSoundDuration` (`0xd3db5f`) | `float( const char *snd, const char *actor )` | **Implemented** (`CBaseEntity::GetSoundDuration`) |
| 14 | `IsSoundPrecached` | `Script_IsSoundPrecached` (`0xd3db8a`) | `bool( const char *snd )` | **Implemented** (`enginesound->IsSoundPrecached`) |
| 15 | `HasPlayerControlledZombies` | `Script_HasPlayerControlledZombies` (`0xd3dba2`) | `bool()` | **Implemented** (`CTerrorGameRules::HasPlayerControlledZombies`) |
| 16 | `LocalTime` | `Script_GetLocalTime` (`0xd3dbbd`) | `void( HSCRIPT hTable )` (9 `tm` fields) | **Implemented** (`time` + `localtime_r` -> `g_pScriptVM->SetValue`) |
| 17 | `ForceVersusStart` | `Script_ForceVersusStart` (`0xd3dbd1`) | `void()` | **Implemented** (`TheDirector->GetVersusMode()->ForceVersusStart`) |
| 18 | `ForceSurvivalStart` | `Script_ForceSurvivalStart` (`0xd3dbe9`) | `void()` | **Implemented** (`CDirectorSurvivalMode::OnSurvivalRoundStarted`) |
| 19 | `ForceScavengeStart` | `Script_ForceScavengeStart` (`0xd3dc03`) | `void()` | **Implemented** (`CDirectorScavengeMode::OnEndRoundSetupTime`) |
| 20 | `QueueSpeak` | `Script_QueueSpeak` (`0xd3dc1d`) | `(hEntity, szConcept, flDelay, szCriteria)` | **Deferred** (2013 `QueueSpeak` criteria parser/signature not yet verified for raw string `szCriteria`) |
| 21 | `RushVictim` | `Script_RushVictim` (`0xd3dc2f`) | `(hVictim, flRange)` | **Deferred** (2013 `Infected` mob-rush helper signature differs; not guessed silently) |
| 22 | `IsMissionFinalMap` | `Script_IsMissionFinalMap` (`0xd3dc41`) | `bool()` | **Implemented** (`CTerrorGameRules::IsMissionFinalMap`) |
| 23 | `FindRescueAreaTrigger` | `Script_FindRescueAreaTrigger` (`0xd3dc5a`) | `HSCRIPT()` | **Implemented** (`CDirectorChallengeMode::FindRescueAreaTrigger`) |
| 24 | `GetDifficulty` | `Script_GetDifficulty` (`0xd3dc77`) | `int()` | **Implemented** (`GetDifficulty()`) |
| 25 | `GetDifficultyString` | `Script_GetDifficultyString` (`0xd3dc8c`) | `const char *()` | **Implemented** (`GetDifficultyString( GetDifficulty() )`) |
| 26 | `GetScavengeItemsGoal` | `Script_GetScavengeItemsGoal` (`0xd3dca7`) | `int()` | **Implemented** (`TerrorGameRules()->GetScavengeItemsGoal`) |
| 27 | `GetScavengeItemsRemaining` | `Script_GetScavengeItemsRemaining` (`0xd3dcc3`) | `int()` | **Implemented** (`TerrorGameRules()->GetScavengeItemsRemaining`) |
| 28 | `SetScavengeItemsGoal` | `Script_SetScavengeItemsGoal` (`0xd3dcdd`) | `void( int )` | **Implemented** (`TerrorGameRules()->SetScavengeItemsGoal`) |
| 29 | `SetScavengeItemsRemaining` | `Script_SetScavengeItemsRemaining` (`0xd3dcf9`) | `void( int )` | **Implemented** (`TerrorGameRules()->SetScavengeItemsRemaining`) |
| 30 | `HasConfigurableDifficultySetting` | `Script_HasConfigurableDifficultySetting` (`0xd404fb`) | `bool()` | **Implemented** (`CTerrorGameRules::HasConfigurableDifficultySetting`) |
| +23 | `NetProps` (`CNetPropManager`) | `0xd3d046` (`Get/SetProp{Int,Float,Vector,Entity,String}[Array]`, `GetPropArraySize`, `HasProp`, `GetPropType`) | `SendTable` + `datamap_t` entity prop reader/writer | **Implemented** (`overlay/game/server/netpropmanager_l4d2.h`) |

### Rebuilt Artifact & Dual-Map Regression Validation

- **Rebuilt `/var/tmp/l4d2-linux-game3/server.so`:**
  - **Size:** `26,135,596 B`
  - **SHA-256:** `839db86109ff3a0e80acc4d57bfb54ffb3cfc5e56105f7b56a06b2378d6f2c2b`
  - **`ldd -r` unresolved symbols:** **0**
- **Dual-map boot regression (20-binary Linux stack, `LC_ALL=en_US.UTF-8`, 95s each):**
  - **`+map c1m1_hotel`:** `VSCRIPT: Running mapspawn.nut` -> `Initializing Director's script` -> `VSCRIPT: Running anv_mapfixes.nut` -> `Anniversary Map Fixes` -> `Survivor unpaused the game` — **0 VScript errors**.
  - **`+map c2m1_highway`:** `VSCRIPT: Running mapspawn.nut` -> `Initializing Director's script` -> `VSCRIPT: Running anv_mapfixes.nut` -> `Map: c2m1_highway` -> `Anniversary Map Fixes` — **0 VScript errors**.
- **Remaining VScript gaps:** `QueueSpeak` and `RushVictim` (deferred until their exact 2013 criteria/mob-alert call paths are verified), plus any post-2013 `CBaseEntity`/`CTerrorPlayer` method additions if triggered by later maps or Workshop mutations.

---

## 26. Interactive Gameplay, X11 Input, Simulation & Dummy-Audio Validation (`c1m1_hotel`)

### Harness & Environment

- **Script:** `replacements/linux/validate_gameplay_linux.py` (uses `Xvfb :96 -screen 0 640x480x24 -fbdir`, Mesa `llvmpipe`, `SDL_AUDIODRIVER=dummy` without `-nosound`, `LC_ALL=en_US.UTF-8`, and `xdotool` XTest event injection).
- **Stack:** 20-binary source-built Linux stack at `c39850b` (`server.so` SHA-256 `839db86109ff3a0e80acc4d57bfb54ffb3cfc5e56105f7b56a06b2378d6f2c2b`, `0` unresolved symbols).
- **Map:** `+map c1m1_hotel` (waited until `Survivor unpaused the game` at `t=97.1s`, then `+65s` for the Dead Center rooftop intro cutscene to complete before injecting input).

### Direct Before/After Input & Visual Evidence

| Step | Injected X11 Input (`xdotool`) | Exact Engine `getpos` State | Visual / HUD Proof (`640x480`) |
|---|---|---|---|
| **1. Baseline** (`t=163.7s`) | `key F9` (`getpos`), `key F10` (`soundinfo`) | `setpos 518.00 5631.93 2911.72; setang -0.00 154.99 -0.00` | Full HUD (Ellis/Coach/Rochelle/Nick `+100`), pistol viewmodel, ammo **`14`**, flashlight, blue fireaxe glow, doorway on left |
| **2. Mouse-look** (`t=168.6s`) | `mousemove_relative -- 25 0` × 12 | `setpos 518.00 5631.93 2911.72; setang -0.00 135.19 -0.00` (**yaw `-19.80°` right**) | `80.88%` pixel delta; doorway shifted to far left, rooftop chain-link fence & sunset skybox entered on right |
| **3. Keyboard move** (`t=177.7s`) | `keydown w` (8s) -> `keyup w` | `setpos 416.03 5690.22 2910.03; setang -0.00 135.19 -0.00` (**`117.45` Hammer units forward**, `Δx=-101.97, Δy=+58.29, Δz=-1.69`) | `88.73%` pixel delta; camera moved right up to bump-mapped stucco wall, flashlight spot tightened, instructor arrows shifted |
| **4. Primary fire** (`t=190.7s`) | `mousedown 1` / `mouseup 1` × 3 | `setpos 416.03 5690.22 2910.03; setang -0.00 135.19 -0.00` | `93.36%` pixel delta; HUD ammo dropped **`14` -> `11`** (`-3` rounds), fresh bullet-hole decal on stucco wall under crosshair, concrete/plaster impact + ricochet sound events emitted |

### Simulation, AI & Audio Pipeline Evidence

- **Simulation & AI active:** Zero VScript errors (`mapspawn.nut` + `anv_mapfixes.nut` clean); `NextBot tickrate changed from 0 (0.000ms) to 3 (0.100ms)`; survivor bots moved and spoke (`Mechanic`, `Coach`, `Producer`); infected alerted, raged, took gunfire, and died.
- **Audio pipeline (`SDL_AUDIODRIVER=dummy`, no `-nosound`):**
  - `soundinfo` confirmed SDL audio device initialized cleanly: `Sound Device: SDL`, `Channels: 2`, `Samples: 32768`, `Bits/Sample: 16`, `Rate: 44100`, `total_channels: 65` (zero ALSA/SDL open errors).
  - `S_StartSound` reached the mixer for ambient fire, music, footsteps, voice lines, infected alerts, pistol fire, and bullet impacts, but logged `Failed to load sound '...wav'` because our local scratch runtime mounts `depot_551` (common) + `depot_554` (Linux binaries) without Steam's separate English audio depot (`pistol_fire.wav` / `sound/weapons` are not in `depot_551/left4dead2/pak01_dir.vpk`).
  - **Limitation:** Headless WSL2 with `SDL_AUDIODRIVER=dummy` cannot prove audible speaker output; real hardware audio playback and audio-depot mounting remain for desktop/audio validation.

---

## 27. Missing-Audio-Asset Validation (`depot_552/left4dead2/sound`)

### Depot Inventory & Root Cause

- Confirmed that Steam App `550` splits base English/shared `.wav` audio and `sound.cache` into **`depot_552`** (`depot_552/left4dead2/sound/`), whereas `depot_551/left4dead2/pak01_dir.vpk` does not contain `sound/weapons/pistol/gunfire/pistol_fire.wav`, `sound/physics/concrete/concrete_impact_bullet1.wav`, `sound/weapons/fx/rics/ric2.wav`, or `sound/ambient/fire/exterior_fire01_stereo.wav`.
- Verified all missing paths exist in legal local `depot_552/left4dead2/sound/` (`pistol_fire.wav` `179,314 B`, `concrete_impact_bullet1.wav` `149,434 B`, `ric2.wav` `179,610 B`, `exterior_fire01_stereo.wav` `555,266 B`, `sound.cache` `2,860,327 B`).
- Updated `replacements/linux/test_stack18_linux.sh` to symlink `$DEPOT_AUDIO/left4dead2/sound` (default `depot_552`) into the scratch runtime only when present locally (zero audio assets committed to Git).

### Re-Validation Outcome (`+map c1m1_hotel`, `SDL_AUDIODRIVER=dummy`, no `-nosound`)

- **Classification:** Pure **missing scratch-mount asset** (`depot_552`), NOT a decoder/load defect and NOT a mixer/device failure. No engine source fix required.
- **Before vs after mounting `depot_552/left4dead2/sound`:**
  - `S_StartSound: Failed to load sound`: **>100 warnings -> `0`** (including pistol fire, concrete/plaster impacts, ricochets, ambient fire, footsteps, voice lines, music, and infected).
  - `Invalid sample rate`: **`0`**.
  - `SDL_OpenAudioDevice` / ALSA errors: **`0`**.
  - `soundinfo`: `Sound Device: SDL`, `Channels: 2`, `Samples: 32768`, `Bits/Sample: 16`, `Rate: 44100`, **`total_channels: 81`** (up from `65` when `.wav`s were missing), with live decoded mixer channel `64: timeleft(1.000000) looped(1) (ambient/fire/exterior_fire01_stereo.wav sc:22050`.
  - Interactive X11 controls regression-verified in the same run (`yaw 154.99° -> 136.84°`, `pos (518.00, 5631.93) -> (416.03, 5690.22)`, primary fire + `94.13%` delta, `0` VScript errors).
- **Explicit limitation:** Headless WSL2 with `SDL_AUDIODRIVER=dummy` proves asset lookup, WAV decoding, and SDL mixer channel submission, but cannot prove audible speaker output (requires a Linux host with physical/PulseAudio/PipeWire audio).

---

## 28. Temporary Linux Static Archive Inventory & Replacement Matrix

### Pre-Replacement Inventory (All 20 Temporary `.a` Archives)

Before this milestone, the Linux build scripts linked against **15 Valve-owned** prebuilt 2013 static archives (`lib/public/linux32/*.a`) and **5 upstream FOSS** prebuilt 2013 static archives (`lib/public/linux32/libbz2.a` + `lib/linux32/{libcurlssl,libssl,libcrypto,release/libz}.a`):

| Archive | Prebuilt Size | Objects | Prebuilt SHA-256 (first 16) | Origin | Consumers | Replacement Strategy & Risk |
|---|---:|---:|---|---|---|---|
| `tier1.a` | `3,317,888 B` | 38 | `902af2717283a437` | Valve (`tier1/tier1.vpc`) | All 18 source `.so` modules | Source-build via `build_static_libs_linux.py` (Low) |
| `tier2.a` | `2,074,300 B` | 21 | `57708fc7e201c05c` | Valve (`tier2/tier2.vpc`) | launcher, shaderapidx9, filesystem, materialsystem, engine, support6, game3 | Source-build via `build_static_libs_linux.py` (Low) |
| `tier3.a` | `936,302 B` | 6 | `b3d6035bb7a51ec6` | Valve (`tier3/tier3.vpc`) | launcher, engine, support6, game3 | Source-build via `build_static_libs_linux.py` (Low) |
| `mathlib.a` | `1,929,170 B` | 28 | `58653578baf3c28b` | Valve (`mathlib/mathlib.vpc`) | shaderapidx9, materialsystem, stdshader_dx9, engine, support6, game3 | Source-build via `build_static_libs_linux.py` (Low; also eliminates `__*_finite` legacy math refs) |
| `appframework.a` | `1,127,720 B` | 5 | `7310ea7ca46fdf22` | Valve (`appframework/appframework.vpc`) | engine | Source-build via `build_static_libs_linux.py` (Low) |
| `bitmap.a` | `1,586,818 B` | 14 | `642010605d66e3ae` | Valve (`bitmap/bitmap.vpc`) | shaderapidx9, materialsystem, engine, support6, client, server | Source-build via `build_static_libs_linux.py` with `overlay/bitmap/imageformat.cpp` (Low) |
| `dmxloader.a` | `1,769,340 B` | 6 | `aca2e56ac0a1621f` | Valve (`dmxloader/dmxloader.vpc`) | engine, client, server | Source-build via `build_static_libs_linux.py` (Low) |
| `vtf.a` | `482,532 B` | 3 | `a94797a3ea3e28b5` | Valve (`vtf/vtf.vpc`) | materialsystem, engine, vguimatsurface, client | Source-build via `build_static_libs_linux.py` (Low) |
| `vpklib.a` | `457,674 B` | 2 | `ab832941ee2637f9` | Valve (`vpklib/vpklib.vpc`) | filesystem_stdio | Source-build with `-D_FILE_OFFSET_BITS=64` (Low) |
| `shaderlib.a` | `297,290 B` | 4 | `243ad8e11a7a4687` | Valve (`materialsystem/shaderlib/shaderlib.vpc`) | materialsystem, stdshader_dx9 | Source-build via `build_static_libs_linux.py` (Low) |
| `bonesetup.a` | `2,156,882 B` | 5 | `0a8bbeaa5b5ec704` | Valve (`bonesetup/bonesetup.vpc`) | client, server | Source-build via `build_static_libs_linux.py` (Low) |
| `choreoobjects.a` | `2,212,538 B` | 6 | `d3df723a8c1008c7` | Valve (`choreoobjects/choreoobjects.vpc`) | client, server | Source-build via `build_static_libs_linux.py` (Low) |
| `particles.a` | `9,347,806 B` | 10 | `35e221eef6db6731` | Valve (`particles/particles.vpc`) | client | Source-build via `build_static_libs_linux.py` (Low-Med) |
| `particles_server.a` | `9,347,968 B` | 10 | `d8edd765b239b1f9` | Valve (`particles/particles.vpc`, `-DPARTICLES_SERVER`) | server | Source-build via `build_static_libs_linux.py` (Low-Med) |
| `gcsdk.a` | `16,208,088 B` | 32 | `dd16a89b47946be8` | Valve (`gcsdk/gcsdk.vpc`) | matchmaking | Source-build if feasible; isolate if protobuf/MySQL deps block (Med) |
| `libbz2.a` | `64,350 B` | 7 | `f6279906cc601e3a` | Upstream FOSS (bzip2) | shaderapidx9, engine | Dynamic Ubuntu `libbz2-dev:i386` (`-lbz2`) |
| `libz.a` | `110,018 B` | — | `310d42f6cbff27e8` | Upstream FOSS (zlib) | engine | Dynamic Ubuntu `zlib1g-dev:i386` (`-lz`) |
| `libcurlssl.a` | `474,906 B` | — | `587d12d2b067c47b` | Upstream FOSS (libcurl) | engine | Dynamic Ubuntu `libcurl4t64:i386` (`-l:libcurl.so.4`) |
| `libssl.a` | `487,180 B` | — | `7f64ac07ed2892dd` | Upstream FOSS (OpenSSL) | engine | Dynamic Ubuntu `libssl-dev:i386` (`-lssl`) |
| `libcrypto.a` | `2,788,376 B` | — | `d0f8991eb46afdfd` | Upstream FOSS (OpenSSL) | engine | Dynamic Ubuntu `libssl-dev:i386` (`-lcrypto`) |

### Replacement Outcome — **20/20 Replaced (`0` Temporary Prebuilt `.a` Archives Remaining)**

- **15/15 Valve static archives source-built** via `replacements/linux/build_static_libs_linux.py` into `/var/tmp/l4d2-linux-libs/` (with 4-line `iconv_t` fix in `overlay/tier1/strtools.cpp`):
  - Key Linux compiler requirements discovered during validation:
    1. `-fvisibility=hidden -D_DLL_EXT=.so -D_GLIBCXX_USE_CXX11_ABI=0` (prevents ELF symbol interposition of `tier1` globals/`InterfaceReg::s_pInterfaceRegs` across the 20 `.so` modules).
    2. `-fno-delete-null-pointer-checks` (GCC 13 `-O2` otherwise deletes Valve's `if ( !this )` guard in `tier1/keyvalues.cpp:904`, which caused `KeyValues::FindKey` SIGSEGV in `matchmaking.so`).
  - Source-built archive hashes (`0` failures): `tier1.a` (`655,632 B`, `710e5b4b5568f99e`), `tier2.a` (`306,906 B`, `880171c04f3fed3e`), `tier3.a` (`70,684 B`, `06ae5eafc184278e`), `mathlib.a` (`340,498 B`, `54a7b7b8d22684b9`), `appframework.a` (`162,360 B`, `8adc120e207eb7c0`), `bitmap.a` (`255,088 B`, `9659f1b93503ed69`), `dmxloader.a` (`223,176 B`, `d402af6fba9d04fe`), `vtf.a` (`94,880 B`, `de15ed676944498b`), `vpklib.a` (`78,776 B`, `7652bf017733710e`), `shaderlib.a` (`65,104 B`, `3b55f2b7cde9334d`), `bonesetup.a` (`188,038 B`, `6da7134151875817`), `choreoobjects.a` (`398,706 B`, `5a6278d48e9411cc`), `particles.a` (`1,727,648 B`, `3dea259f1dd868e8`), `particles_server.a` (`1,727,648 B`, `3dea259f1dd868e8`), `gcsdk.a` (`862,716 B`, `cf422fe16afac0d6`).
- **5/5 upstream FOSS static archives replaced** with Ubuntu 24.04 i386 dynamic libraries (`-lbz2 -lz -l:libcurl.so.4 -lssl -lcrypto`), and all `-lsteam_api` links pointed to source-built `/var/tmp/l4d2-linux-steam/libsteam_api.so`.
- **All 17 affected `.so` modules rebuilt (`0` unresolved symbols via `ldd -r` across all 20 binaries):**
  - `libvstdlib.so` (`291,956 B`, `74c91bb014b4aee5`), `launcher.so` (`351,100 B`, `d818cacdcdef67ef`), `shaderapidx9.so` (`1,101,100 B`, `6f3f9606b6ecca63`), `filesystem_stdio.so` (`762,308 B`, `fb0e90151cdba63f`), `materialsystem.so` (`1,826,760 B`, `e4323846da2e23c1`), `stdshader_dx9.so` (`1,152,204 B`, `46bdb412b2577177`), `valve_avi.so` (`58,132 B`, `a44bca9f432612b5`), `engine.so` (`9,350,344 B`, `3957bbd84a3e21dc`), `inputsystem.so` (`161,252 B`, `42a11e4803334cb2`), `studiorender.so` (`1,019,152 B`, `9a9bf018eb5067cb`), `vgui2.so` (`517,492 B`, `2ec80109795381df`), `vguimatsurface.so` (`2,266,948 B`, `02d6cca4a60f9e95`), `soundemittersystem.so` (`346,484 B`, `2646f5972bec8be8`), `gameui.so` (`4,434,028 B`, `854d126c9ff725d8`), `matchmaking.so` (`1,253,424 B`, `1bdf67adf91c25cb`), `client.so` (`17,604,708 B`, `e3fd39730e27f159`), `server.so` (`21,118,336 B`, `cf96e4aeb3aa566e`).
- **Full interactive regression PASS (`validate_gameplay_linux.py` on `+map c1m1_hotel`, `depot_552/left4dead2/sound`, `SDL_AUDIODRIVER=dummy`):**
  - `Survivor unpaused the game` reached at `t=94.1s`; **0 VScript errors**; **0 `Failed to load sound` warnings** (`Sound Device: SDL`, `total_channels: 81`).
  - X11 controls verified: mouse-look `yaw 154.99° -> 135.19°` (`80.39%` delta), WASD movement `pos (518.00, 5631.93) -> (416.03, 5690.22)` (`117.45` Hammer units, `85.74%` delta), primary fire (`94.46%` delta).

---

## 29. Source-Built `hl2_linux` Launcher Executable (`launcher_main/main.cpp`)

### Retail vs Source-Built Inventory

- **Retail `depot_554/hl2_linux`:** `ELF 32-bit LSB executable, Intel 80386`, `7,070 B`, `sha256: 767b8b072724fafe1f08755152d85af595eb8c1dbe0d7302cd9ce7acc070c7b7`, `DT_NEEDED: libdl.so.2, libpthread.so.0, libc.so.6`. Imports only `dlopen`, `dlsym`, `dlerror`, `fprintf`, `fwrite`, `__libc_start_main`.
- **2013 source (`launcher_main/main.cpp:133-151`):** Exact 19-line POSIX `main()` calling `dlopen("bin/launcher" DLL_EXT_STRING, RTLD_NOW)` -> `dlsym(launcher, "LauncherMain")` -> `main(argc, argv)`.
- **Source-built `/var/tmp/l4d2-linux-consumers/hl2_linux`:** Built via `TARGET=hl2_linux bash replacements/togl/build_consumers_linux.sh` (`g++ -m32 -O2 -mstackrealign -DLINUX=1 -DPOSIX=1 -D_DLL_EXT=.so -Wl,-z,origin -Wl,-rpath,'$ORIGIN/bin'`).
  - `ELF 32-bit LSB pie executable, Intel 80386`, **`15,084 B`**, `sha256: 173aad683b263ed1ffd3e5c5568770e54ef41dd3fd55da3496de3f95e8037325`, `DT_NEEDED: libc.so.6` (glibc 2.34+ integrates `libdl`/`libpthread`), `RUNPATH: $ORIGIN/bin`, **`0` unresolved symbols** via `ldd -r`.
  - Wired into `replacements/linux/test_stack18_linux.sh` (`$CONS_DIR/hl2_linux` preferred over retail `depot_554/hl2_linux`).

### Regression Outcome (`+map c1m1_hotel`, 21 source-built binaries, `depot_552/left4dead2/sound`)

- **Boot & VScript:** `Survivor unpaused the game` reached at `t=87.1s`, **`0` VScript errors** (`mapspawn.nut` + `anv_mapfixes.nut` clean).
- **Audio:** **`0` `Failed to load sound` warnings** (`Sound Device: SDL`, `total_channels: 81`).
- **X11 gameplay controls:** Mouse-look `yaw 154.99° -> 135.19°` (`79.68%` delta), WASD movement `pos (518.00, 5631.93) -> (416.03, 5690.22)` (`117.45` Hammer units, `84.48%` delta), primary fire (`94.62%` delta).

### Remaining Runtime Modules Still From Retail `depot_554`

- Active client-runtime `.so` modules still loaded from `depot_554`: **`datacache.so`**, **`vphysics.so`**, **`vscript.so`**, **`scenefilecache.so`** (all 4 have source in the 2013 tree for future source-build milestones).
- Unused/optional retail modules still symlinked in scratch: `serverbrowser.so`, `bugreporter_public.so`, `vaudio_speex.so`, `vaudio_miles.so`, `libmiles.so`, `chromehtml.so`/`libcef.so`, `shaderapivk.so`/`libdxvk_d3d9.so`, and dedicated-server `*_srv.so` binaries.

---

## 30. Source-Built Replacement of the 4 Remaining Active Runtime Modules (`datacache.so`, `scenefilecache.so`, `vscript.so`, `vphysics.so`)

### Retail Inventory vs Source-Built Replacements (`replacements/linux/build_runtime4_linux.py`)

All four modules were built from the 2013 source tree with `-m32 -mstackrealign -fPIC -O2 -std=gnu++98 -fvisibility=hidden -fno-delete-null-pointer-checks -D_DLL_EXT=.so -D_GLIBCXX_USE_CXX11_ABI=0`, linking exclusively against our source-built static archives (`/var/tmp/l4d2-linux-libs/*.a`) and source-built `libtier0.so` / `libvstdlib.so`.

| Module | Retail Size / SHA-256 (`depot_554/bin/`) | Exported Interfaces & Consumers | 2013 Source VPC(s) & TUs | Source-Built Size / SHA-256 (`/var/tmp/l4d2-linux-runtime4/`) | `ldd -r` Unresolved |
|---|---|---|---|---|---|
| `datacache.so` | `601,559 B` / `958f3676a6ee43b4...` | `IDataCache`, `IMDLCache`, `IStudioDataCache`, `IPrecacheSystem`, `IResourceAccessControl` (loaded by `launcher.so`/`engine.so`) | `datacache/datacache.vpc` (8 TUs) | `671,052 B` / `a44009ef504ce064760133199e35b9496415f339861cf60c9cedb739daeff4ff` | **`0`** |
| `scenefilecache.so` | `115,654 B` / `355697b7042c1311...` | `ISceneFileCache` (loaded by `engine.so`) | `scenefilecache/scenefilecache.vpc` (1 TU) | `131,916 B` / `d33a31bb1501d1f56e0a3f8d2614c1ec5497475477144c7b608f8c240c5c9f3d` | **`0`** |
| `vscript.so` | `650,329 B` / `8545df663044241d...` | `IScriptManager` + Squirrel 3 VM (loaded by `engine.so`/`server.so`/`client.so`) | `vscript/vscript.vpc` + `languages/squirrel3/` (28 TUs) | `790,092 B` / `4d69ce077badd8d0f220ecaa503467b2886bda842c075bf8a21bed5822d0a03d` | **`0`** |
| `vphysics.so` | `2,603,573 B` / `adae6f0667cc0dd3...` | `IPhysics`, `IPhysicsCollision`, `IPhysicsSurfaceProps` (loaded by `engine.so`/`server.so`/`client.so`) | `vphysics/vphysics.vpc` (22) + `ivp_physics.vpc` (87) + `ivp_compactbuilder.vpc` (43) + `havana_constraints.vpc` (15) + `hk_math.vpc` (18) + `hk_base.vpc` (9) = **194 TUs** | `2,379,896 B` / `3614531658d4cb8de2af136de3bd498af16e850af5f1cfc8f47686f74e3a6186` | **`0`** |

### Narrow Source Fixes Required for `vphysics.so` (IVP/Havana)

1. **`-DNDEBUG`** added to IVP compile flags (`ivu_types.hxx:49` requires exactly `DEBUG` or `NDEBUG`).
2. **`overlay/ivp/ivp_intern/ivp_object.cxx:165,167`:** Replaced C++11 enum scoping `IVP_Movement_Type::IVP_MT_GET_MINDIST` with C++98/C++11-compatible `IVP_MT_GET_MINDIST`.
3. **`overlay/ivp/ivp_controller/ivp_controller_airboat.cpp`:** Added `#pragma implementation "ivp_controller_airboat.h"` under `#ifdef __GNUC__` to match `#pragma interface` in `ivp_controller_airboat.h:13`, emitting `_ZTV30IVP_Controller_Raycast_Airboat` cleanly.

### Combined 25-Binary Stack Validation (`+map c1m1_hotel`, `depot_552/left4dead2/sound`, `SDL_AUDIODRIVER=dummy`)

All 4 modules were substituted simultaneously (no bisection required) via `replacements/linux/test_stack18_linux.sh` and validated with `replacements/linux/validate_gameplay_linux.py`:

- **Boot & VScript:** `Survivor unpaused the game` reached at **`t=79.0s`**; **`0` VScript errors** (`mapspawn.nut` + `anv_mapfixes.nut` running on source-built `vscript.so` + Squirrel 3).
- **Audio:** **`0` `Failed to load sound` warnings** (`Sound Device: SDL`, `total_channels: 82`).
- **X11 gameplay controls & IVP physics:** Mouse-look `yaw 154.99° -> 135.19°` (`79.40%` delta), WASD movement `pos (518.00, 5631.93, 2911.72) -> (416.03, 5690.22, 2910.03)` (`117.45` Hammer units, `83.82%` delta), primary fire (`94.74%` delta).
- **Live `/proc/13831/maps` audit:** All **25** core engine/game/launcher/support/runtime binaries resolved to `/var/tmp/l4d2-linux-stack18/...` (source-built). The only retail `depot_554/bin/` libraries mapped at runtime were the 3 optional audio/voice codec plugins (`vaudio_miles.so`, `libmiles.so`, `vaudio_speex.so`).

---

## 31. Elimination of Final Retail Audio/Voice Plugins (`vaudio_miles.so`, `libmiles.so`, `vaudio_speex.so`) — Zero Retail Binaries Mapped

### Runtime Role & Retail Inventory

| Retail Module (`depot_554/bin/`) | Size / SHA-256 | Loader & Interface | Runtime Calls Observed (`VAUDIO_TRACE=1`, `+map c1m1_hotel`) | Replacement Strategy |
|---|---|---|---|---|
| `vaudio_miles.so` | `120,333 B` / `ddf40e63113b5e80...` | `engine/audio/private/snd_dma.cpp:718` (`VAudio002` / `IVAudio`) | `CreateInterface(VAudio002)` called once on `S_Init`; **`0`** calls to `CreateMP3StreamDecoder()` or `CreateMilesAudioEngine()` during `c1m1_hotel` | Clean FOSS `IVAudio` implementation (`replacements/linux/vaudio_miles_mpg123.cpp`) using system `libmpg123` (`libmpg123-dev:i386` 1.32.5) for MP3 stream decoding; `CreateMilesAudioEngine()` returns `NULL` (only used by Bink) |
| `libmiles.so` | `452,704 B` / `8955e943acc8441a...` | Pulled in solely by retail `vaudio_miles.so` `DT_NEEDED` (never loaded directly by `engine.so`) | None (SDL2 handles all Linux PCM mixing via `snd_dev_sdl.cpp`) | **Eliminated** (`rm -f "$SCRATCH/bin/libmiles.so"` in `test_stack18_linux.sh`) |
| `vaudio_speex.so` | `127,718 B` / `b675812f17cc66d2...` | `engine/voice.cpp` via `sv_voicecodec="vaudio_speex"` (`IVoiceCodec`) | Loaded on engine init; live voice chat inactive in single-player/headless WSL2 | Built 100% from 2013 Valve wrapper (`voiceencoder_speex.cpp` + `voice_codec_frame.cpp`) + 32 bundled BSD `libspeex` C sources (zero prebuilt `libspeex.a`) |

### Source-Built Artifacts & Interface Verification (`replacements/linux/build_vaudio_linux.py`)

- **`vaudio_speex.so`:** `155,776 B`, `sha256: 867f7a59543a6e7dd9929be61982bddb4ef21aa2306512020e10e0ec8ef0f51a`, **`0` unresolved symbols** (`DT_NEEDED: libtier0.so, libstdc++.so.6, libm.so.6, libgcc_s.so.1, libc.so.6`).
  - Interface roundtrip selftest (`IVoiceCodec::Init(5)` -> `Compress` 320-sample 440Hz sine -> `Decompress`): **`compressed=76 B, decompressed=320 samples, energy=19336866614`**.
- **`vaudio_miles.so`:** `57,732 B`, `sha256: 2475e14fb4c13cb61aac1c6d5af43d4ad0a9fc267b4c85a5806940195673126e`, **`0` unresolved symbols** (`DT_NEEDED: libtier0.so, libmpg123.so.0, libstdc++.so.6, libgcc_s.so.1, libc.so.6` — zero `libmiles.so`).
  - Interface selftest (`VAudio002` -> `CreateMilesAudioEngine() == NULL`).

### 27-Binary Runtime Validation (`+map c1m1_hotel`, `depot_552/left4dead2/sound`, `SDL_AUDIODRIVER=dummy`)

- **Live `/proc/14475/maps` audit:** **27/27** mapped game/engine/launcher/audio/voice binaries resolved to `/var/tmp/l4d2-linux-stack18/...` (source-built); **`0` retail `depot_554` executable binaries mapped in memory**.
- **Boot, VScript & Audio:** `Survivor unpaused the game` at **`t=78.0s`**; **`0` VScript errors**; **`0` `Failed to load sound` warnings** (`Sound Device: SDL`, `total_channels: 81`).
- **X11 gameplay controls:** Mouse-look `yaw 154.99° -> 135.19°` (`77.66%` delta), WASD movement `pos (518.00, 5631.93) -> (416.03, 5690.22)` (`117.45` Hammer units, `87.57%` delta), primary fire (`94.01%` delta).
- **Explicit validation limits:** Live multiplayer microphone voice chat (`vaudio_speex.so` over network), `.mp3` music stream playback through `libmpg123` (not triggered by `c1m1_hotel`), and physical speaker audio output (headless WSL2 `SDL_AUDIODRIVER=dummy`) remain unproven in this headless single-player environment.

---

## 32. Two-Instance Linux LAN / Listen-Server Multiplayer Validation (27-Binary Stack)

### Linux `libsteam_api.so` Networking & Identity Inventory

- Our Linux `libsteam_api.so` (`replacements/steam/steam_api_l4d2.cpp` + `steam_networking_l4d2.h` + `steam_platform_compat.h`) already compiles the full POSIX port of the Windows replacement surface:
  - Per-process offline SteamID assignment via `L4D2_STEAM_ID` (`ISteamUser::GetSteamID()`).
  - Offline auth tickets via `IssueOfflineAuthTicket` / `HandleBeginAuthSession` (`ISteamUser` + `ISteamGameServer`).
  - `ISteamNetworking005` UDP transport (`L4D2Net::Transport`, binding UDP `43800+` for P2P + channel-7 legacy listen sockets).
- **Zero engine or Steam replacement source fixes were required.** Two Linux multi-instance harness requirements were identified empirically:
  1. Distinct `TMPDIR` per process (avoids `launcher/launcher.cpp:1075` single-instance lock collision on `$TMPDIR/source_engine_<crc>.lock`).
  2. Connecting to the host's non-loopback local interface IP (`172.29.192.82:27015`) rather than `127.0.0.1:27015` (avoids `engine/net_ws.cpp:2302` `to.IsLocalhost()` internal loopback-queue shortcut when `net_usesocketsforloopback` is `0`).

### Two-Instance Validation Evidence (`replacements/linux/validate_lan_mp_linux.py`, `+map c1m1_hotel`)

- **Setup:** Two independent `hl2_linux` processes on separate Xvfb displays (`:96` Host, `:97` Client), separate `TMPDIR`, `SDL_AUDIODRIVER=dummy`, `depot_552/left4dead2/sound`, running the 27-binary 100%-source-built stack (`0` retail `depot_554` binaries).
  - Host: `L4D2_STEAM_ID=76561198000000001`, UDP `0.0.0.0:27015` (SV) / `27005` (CL) / `43800` (Steam P2P), `+sv_lan 1 +sv_allow_lobby_connect_only 0 +map c1m1_hotel`.
  - Client: `L4D2_STEAM_ID=76561198000000002`, `-clientport 27006 +connect 172.29.192.82:27015`.
- **Connection & Auth:**
  - Client logged `Connecting to public(172.29.192.82:27015)` -> `Connected to 172.29.192.82:27015` -> `Map: c1m1_hotel`, `Players: 2 (0 bots) / 4 humans`, `Redownloading all lightmaps`.
  - Host logged `Client "(1)Survivor" connected (172.29.192.82:27006)` with zero kicks, zero disconnects, and `0` packet loss.
- **Replicated Player State & Input Evidence:**
  - Both Host and Client `status` listed both human players with distinct offline SteamIDs:
    - `# 2 1 "Survivor" STEAM_1:1:19867136 active loopback`
    - `# 6 5 "(1)Survivor" STEAM_1:0:19867137 active 172.29.192.82:27006`
  - After injecting X11 click + `W` movement + primary fire on Client (`:97`), Client took over the Rochelle survivor bot: `# 3 "Rochelle" BOT` disappeared from **both** Host and Client `status`, Host logged `(1)Survivor unpaused the game`, and Client transitioned from observer `(556.14, 5504.90, 2862.00)` to active survivor `(461.95, 5692.89, 2910.03)`.
- **Regression & Limits:** `0` VScript errors and `0` `Failed to load sound` warnings on both Host and Client. Live networked microphone voice transport (`vaudio_speex.so` over voice packets) and cross-host WAN/lobby matchmaking remain unproven in this single-host headless test.

---

## 33. Two-Instance Linux LAN Voice-Transport Validation (`vaudio_speex.so` over UDP)

### Linux Voice Pipeline Inventory (`engine/audio/private/voice.cpp` + Netcode)

- **Capture & codec init (`Voice_Init`):** Loads `sv_voicecodec` (`vaudio_speex.so`, `IVoiceCodec`) and creates `g_pVoiceRecord`. In headless WSL2 (`SDL_AUDIODRIVER=dummy`, no physical capture hardware), `g_pVoiceRecord->RecordStart()` returns `false`.
- **File-input activation (`voice_inputfromfile 1` / `voice_recordtofile 1` / `voice_loopback 1`):** `Voice_RecordStart()` in `engine/audio/private/voice.cpp` loads `voice_input.wav` via `ReadWaveFile()` into `g_pMicInputFileData`, and `Voice_GetCompressedData()` streams elapsed samples from `g_pMicInputFileData` into `IVoiceCodec::Compress()`.
- **Packet transport & playback:**
  - Client: `Voice_GetCompressedData()` -> `CLC_VoiceData` (`engine/host.cpp:2264`) -> real Linux UDP packet.
  - Host server: `CGameClient::ProcessVoiceData()` (`engine/sv_client.cpp:282`) -> `SV_BroadcastVoiceData()` (`engine/sv_main.cpp:2172`) -> `SVC_VoiceData`.
  - Peer / loopback client: `CClientState::ProcessVoiceData()` (`engine/servermsghandler.cpp:427`) -> `Voice_AddIncomingData()` -> `vaudio_speex.so` `IVoiceCodec::Decompress()` -> `CVoiceChannel::m_Buffer` -> `VoiceSE_GetSoundDataCallback()` -> SDL2 mixer.
- **Narrow proven fix (`overlay/engine/audio/private/voice.cpp`):**
  - Previously, `Voice_RecordStart()` left `g_bVoiceRecording = false` whenever `g_pVoiceRecord->RecordStart()` failed (or `g_pVoiceRecord == NULL`), and `Voice_GetCompressedData()` gated on `if ( g_pVoiceRecord && pCodec )`, preventing `voice_inputfromfile 1` from running on systems without a physical capture device.
  - Fixed both guards so `g_pMicInputFileData` activates `g_bVoiceRecording = true` and streams through `pCodec->Compress()` when hardware capture is unavailable, plus opt-in `VOICE_TRACE=1` stderr diagnostics (`Voice_RecordStart`, `Voice_GetCompressedData`, `Voice_AddIncomingData`).
  - Rebuilt `engine.so`: `9,350,400 B`, `sha256: 65629103f18745aa25ad8224230add90a12a943954bafd9f174bc1037d94e42d`, `0` undefined symbols (`ldd -r`).

### Live Two-Instance UDP Voice Evidence (`replacements/linux/validate_voice_lan_linux.py`)

- **Setup:** Same 27-binary 100%-source-built stack on `+map c1m1_hotel` (Host `:96` at `172.29.192.82:27015`, Client `:97` at `27006`, `SDL_AUDIODRIVER=dummy`, `depot_552/left4dead2/sound`, `VOICE_TRACE=1`). Client fed a synthetic 5-second 11025 Hz 16-bit mono 440 Hz sine wave (`voice_input.wav`, `110,250 B` PCM, theoretical RMS `9899.5`) via `voice_inputfromfile 1`, `voice_loopback 1`, `voice_recordtofile 1`, holding `+voicerecord` (`keydown F7`) for 5.0 s.
- **End-to-end layers directly proven:**
  1. **Voice activation & codec load (Client):** `Voice_RecordStart: recording=1 micFile=0x7202a0a0 bytes=110250 codec=0x6c081ef0` (`vaudio_speex.so`).
  2. **Speex encode (Client):** `Voice_GetCompressedData` produced **14 packets** (`8,540 B` total, exact 28-byte Speex frame multiples: `1316, 56, 1176, 28, 1288, 28, 1120, 28, 1036, 28, 1232, 28, 1148, 1036` B) and flushed `voice_micdata.wav` (`108,970 B`, `rms=9899.0`).
  3. **UDP transport & server broadcast (Host):** Separate Host process received **all 14 exact compressed Speex packets** byte-for-byte in `Voice_AddIncomingData(chan=0)` (`1316, 56, ..., 1036` B) and broadcast them back to Client (`14` matching `SVC_VoiceData` packets).
  4. **Speex decode & SDL mixer routing (Host + Client):** `Voice_AddIncomingData` decompressed incoming Speex packets via `vaudio_speex.so` into the active SDL voice channel (`Sound Device: SDL`, `total_channels: 82`) and flushed `voice_decompressed.wav` (`50,284 B`, `rms=13847.8`, non-zero decoded audio energy).
- **LAN multiplayer regression (`validate_lan_mp_linux.py` with rebuilt `engine.so`):** Passed cleanly — 2 distinct human players (`STEAM_1:1:19867136` + `STEAM_1:0:19867137`), Client took over Coach (`# 3 "Coach" BOT` removed from both Host and Client `status`, position `(556.14, 5504.90, 2862.00)` -> `(276.46, 5620.73, 2910.15)`), `0` VScript errors, `0` `Failed to load sound` warnings.
- **Explicit validation limits:** Physical microphone capture (`IVoiceRecord` against real ALSA/PulseAudio/OpenAL hardware) and audible speaker output (`SDL_AUDIODRIVER=dummy`) remain unproven in headless WSL2; synthetic `voice_inputfromfile 1` was used at the capture boundary.

---

## 34. `vaudio_miles.so` (`VAudio002` / `libmpg123`) MP3 Stream Decode Validation

### Interface & Semantics Inventory (`replacements/linux/vaudio_miles_mpg123.cpp` + `engine/audio/private/snd_wave_mixer_mp3.cpp`)

- Engine consumer `CAudioMixerWaveMP3` calls `IVAudio::CreateMP3StreamDecoder(IAudioStreamEvent*)`, queries `GetOutputChannels()` / `GetOutputRate()` / `GetOutputBits()` immediately after creation (requiring header probing in the constructor), pulls interleaved 16-bit PCM via `Decode(pBuffer, bufferSize)` until `0` (EOF), tracks byte offset via `GetPosition()` / `SetPosition()`, and releases via `DestroyMP3StreamDecoder()`.
- `CreateMilesAudioEngine()` intentionally returns `NULL` (Bink-only fail-closed contract); `DestroyMilesAudioEngine(NULL)` is a safe no-op.
- Tested artifact: `/var/tmp/l4d2-linux-vaudio/vaudio_miles.so` (`57,732 B`, `sha256: 2475e14fb4c13cb61aac1c6d5af43d4ad0a9fc267b4c85a5806940195673126e`, `libmpg123.so.0` 1.32.5). Zero implementation changes were required.

### Direct Interface Harness Evidence (`replacements/linux/validate_vaudio_mpg123.py`)

- Scratch MP3 fixtures generated locally with FOSS `lame 3.100` under `/var/tmp/l4d2-linux-vaudio-test/` (not committed) and decoded by a 32-bit C++ harness through `dlopen` + `CreateInterface("VAudio002")`:
  - **Factory:** `CreateInterface("VAudio002") = 0x567c4ba0 (rc=0)`; `CreateMilesAudioEngine() = NULL`.
  - **Fixture 1 (`tone_44k_stereo.mp3`, `33,017 B`, LAME 128 kbps, 44100 Hz stereo, 2.000 s, L=440 Hz / R=660 Hz, amp=16000, theoretical RMS `11313.7`):**
    - `rate=44100`, `ch=2`, `bits=16`, `decoded=352,800 B` (**exact `2.000 s`**, `87` chunks), `GetPosition()=352,800`, `postEof=0`, `RMS=10747.8`, measured frequencies `L=439.0 Hz`, `R=660.0 Hz`.
    - **Rewind (`SetPosition(0)`):** re-decoded identical `352,800 B`, `RMS=10747.8`, `freq=(439.0, 660.0) Hz`.
  - **Fixture 2 (`tone_22k_mono_id3.mp3`, `13,014 B`, LAME 64 kbps with ID3v2 tag, 22050 Hz mono, 1.500 s, 880 Hz, amp=14000, theoretical RMS `9899.5`):**
    - `rate=22050`, `ch=1`, `bits=16` (parsed from MPEG stream headers, not hardcoded defaults), `decoded=66,150 B` (**exact `1.500 s`**, `17` chunks), `GetPosition()=66,150`, `postEof=0`, `RMS=9404.4`, measured frequency `880.0 Hz`.
  - **Edge / error cases & teardown:** Empty input (`0 B`), non-MPEG garbage (`4096 B`), and `NULL` `IAudioStreamEvent` all returned `Decode() = 0` with zero crashes and clean `DestroyMP3StreamDecoder()` teardown. (Note: `CreateMP3StreamDecoder()` returns a stream object that yields `0` bytes on decode for empty/corrupt/NULL inputs rather than returning `NULL`.)
- **Remaining limits:** Validates `VAudio002` / `IAudioStream` decoding directly against known scratch MP3s; in-engine `CAudioMixerWaveMP3` playback of a live game `.mp3` asset and physical speaker output (`SDL_AUDIODRIVER=dummy`) remain outside this harness.

---

## 35. Cross-Platform Offline `ISteamMatchmaking009` Lobby Backend (`libsteam_api.so`)

Ported the exact same cross-platform offline lobby backend (`replacements/steam/steam_matchmaking_l4d2.h` + `CCallResult` queue/dispatch and `CSteamMatchmakingOffline` wiring in `replacements/steam/steam_api_l4d2.cpp`) from `windows-unicode-vaudio-replacement` (`3695796`) with **zero platform divergence** (POSIX `opendir`/`readdir`/`rename`/`unlink`/`getpid` paths in `steam_matchmaking_l4d2.h`):

- **Built 32-bit Linux artifact (`/var/tmp/l4d2-linux-steam/libsteam_api.so`, not committed):**
  - Size: **`293,592 B`**, `sha256: 0b5e08d4b7c8b31dcaa36fefe767e41150c525f38ddbbf916fd34ea6ccba5728`, `583` exported Steam symbols, `0` unresolved symbols (`ldd -r`).
- **Two-process 32-bit Linux validation harness (`replacements/steam/validate_matchmaking_linux.py`):**
  - Host (`L4D2_STEAM_ID=76561198000000001`) created lobby `109212293617215921` (`IsLobby=1`), fired `CCallResult<LobbyCreated_t>` -> `LobbyEnter_t` in exact `CSysSessionHost` order, published `Game:mode=coop` / `Game:campaign=L4D2C1` / `System:network=LIVE`.
  - Client (`L4D2_STEAM_ID=76561198000000002`) discovered lobby via filtered `RequestLobbyList()` (`LobbyMatchList_t` count=1), read metadata, joined (`GetNumLobbyMembers=2`, Host received `LobbyChatUpdate_t(Entered)`), exchanged binary chat messages with embedded NUL/`0xFF` bytes in both directions, received `LobbyGameCreated_t(0xAC1DC001:27015)` + `GetLobbyGameServer` match, and left cleanly (Host received `LobbyChatUpdate_t(Left)` and `0` lobby files remained on disk).
  - Verified `ISteamMatchmakingServers::RequestInternetServerList()` fails closed (`NULL`).
- **Remaining fail-closed surfaces & layer boundary:** Matches Windows — WAN/internet server browser queries, Steam favorites/history, `InviteUserToLobby`, `ISteamUserStats` leaderboards/achievements, and cloud/HTTP/workshop remain fail-closed; end-to-end automated VGUI menu driving through L4D2's "Play Online -> Create Campaign Lobby -> Start Game" UI panels remains unautomated.

---

## 36. Game-Driven Linux UI Lobby Creation, Quick Match Discovery/Join, & Listen-Server Session (`validate_lobby_ui_linux.py`)

Ported the two Windows-proven Steam backend fixes (`StrCaseCmp` case-insensitive lobby key/filter matching + missing-key `k_ELobbyComparisonNotEqual` handling, and cross-process `persona_<steamid>.txt` persistence/lookup in `replacements/steam/steam_matchmaking_l4d2.h` and `replacements/steam/steam_api_l4d2.cpp`) with zero platform divergence beyond `_stricmp`/`strcasecmp`, plus one narrow Linux-only VGUI mouse-click bitmask fix discovered via GDB during live X11 automation:

- **Rebuilt 32-bit Linux `libsteam_api.so` (`/var/tmp/l4d2-linux-steam/libsteam_api.so`, not committed):**
  - Size: **`293,756 B`**, `sha256: 2e16551ce228c6e9ea49dd9a2605144ad4670fafd575c7ec0354af08d06df6b7`, `583` exported Steam symbols, `0` unresolved symbols (`ldd -r`).
- **Narrow Linux VGUI mouse-click fix (`overlay/vgui2/vgui_controls/button.cpp`):**
  - Live GDB traces on `hl2_linux` showed `HybridButton::OnMousePressed` -> `Button::OnMousePressed` -> `Button::OnMouseReleased` firing without reaching `Button::DoClick()`.
  - Root cause: `vgui2/vgui_controls/button.cpp` shifted a signed 32-bit `1` by `MOUSE_LEFT + 1` (`107 + 1 = 108`) in `1<<((int)(code+1))`, which is undefined behavior in C++ and was compiled by GCC on Linux into a zero/mismatching click mask (breaking VGUI button clicks under X11/SDL2).
  - Fix: replaced all three `1<<((int)(code+1))` sites with `(int)(1u << (((unsigned)(code + 1)) & 31u))` and rebuilt the static-`vgui_controls.a` consumers (`engine.so`, `gameui.so`, `vgui2.so`, `vguimatsurface.so`, `inputsystem.so`, `studiorender.so`, `soundemittersystem.so`) into the scratch runtime (not committed).
- **Real game-driven Linux UI validation (`replacements/linux/validate_lobby_ui_linux.py`, two live zero-retail `hl2_linux` instances under `Xvfb` `:96`/`:97` + `xdotool`, zero manual `connect`, zero prewritten lobby IDs):**
  1. **Host UI (`LinuxHost`, `L4D2_STEAM_ID=76561198000000001`):** `Play Campaign -> Play With Friends -> Create New Campaign Lobby -> Permissions: Public Game -> Server Type: Local Server -> Create Lobby` created `lobby_018400009edee9b1.ini` (`991 B`, `type=2`, `System:access=public`, `Game:campaign=L4D2C1`, `Options:server=listen`).
  2. **Client UI (`LinuxClient`, `L4D2_STEAM_ID=76561198000000002`):** `Play Campaign -> Quick Match` ran production `CMatchSearcher` discovery and joined Host's lobby (`both_members=True`, `Members:numMachines=2`, `Members:numPlayers=2`, `Members:numSlots=4`, `Game:Mode=coop`), completing **`1,265 B`** of real `matchmaking.so` binary lobby chat handshake.
  3. **Host UI `START THE GAME`:** Host launched the `c1m1_hotel` listen server; Client connected automatically via lobby reservation (`Connecting to public(127.0.1.1:27015)`, `RememberIPAddressForLobby: lobby 18400009edee9b1 from address 127.0.0.1:27015`); both loaded `c1m1_hotel` (`118.1 s`).
  4. **Active multiplayer & replication:** Both Host and Client `status` listed `# 2 1 "LinuxHost" STEAM_1:1:19867136 active` and `# 3 2 "LinuxClient" STEAM_1:0:19867137 active` (`Rochelle` + `Nick` bots); Client `W`-hold moved **`2,432.81` Hammer units** (`(599.00, 5710.00, 2842.00) -> (2782.52, 6782.76, 2800.23)`); Host logged `LinuxClient unpaused the game` (`unpaused=True`) and Client's `say lobby_replication_ok` (`chat_say=True`).
  5. **VScript, sound, & live `/proc/<pid>/maps` audit:** **`0` Host / `0` Client VScript errors**, **`0` Host / `0` Client `Failed to load sound`**, and **`0` retail executable binary mappings** in both instances (`Host: exec_maps=140, game_bins=27, retail=0`; `Client: exec_maps=140, game_bins=27, retail=0`).
- **Linux regressions with rebuilt `libsteam_api.so` + scratch modules:**
  - **Offline matchmaking ABI harness (`replacements/steam/validate_matchmaking_linux.py`):** `ALL TWO-PROCESS LINUX OFFLINE MATCHMAKING LOBBY TESTS PASSED` (`remaining lobby files: 0`).
  - **Two-instance LAN direct-connect (`replacements/linux/validate_lan_mp_linux.py`):** Passed (`host=True, client=True`, both `STEAM_1:1:19867136` and `STEAM_1:0:19867137` active on both sides, `Rochelle` bot takeover replicated, Client moved `275.61` Hammer units).
- **Remaining fail-closed gaps:** WAN/internet matchmaking, `ISteamMatchmakingServers002` internet server browser queries, Steam friend invites (`InviteUserToLobby`), favorites/history, `ISteamUserStats` leaderboards/achievements, cloud/HTTP/workshop, and cross-machine WAN lobby discovery remain fail-closed/out of scope.

---

## 37. Broader Official Campaign-Map Runtime Matrix & Narrow VScript Parity Fixes (`validate_campaign_matrix_linux.py`)

Inventoried all 57 official campaign `.bsp` maps mounted in the zero-retail Linux scratch runtime (`left4dead2/maps/`, `left4dead2_dlc1..3/maps/`, `update/maps/`) and executed an automated 15-map runtime matrix (`replacements/linux/validate_campaign_matrix_linux.py`) covering **all 5 base L4D2 campaigns (start + finale = 10 maps)** plus **The Passing (start + finale)**, **No Mercy (start)**, and **The Last Stand Anniversary update (start + finale)**.

### Concrete VScript Failures Found & Fixed (Shared Windows/Linux Overlay)

Initial matrix sweep booted `15 / 15` maps with `0` crashes (`NextBot` active on all `15 / 15`), exposing **2 concrete VScript errors** across all 15 maps:

1. **`c2m5_concert` (`anv_maptrigs.nuc` line 116):** `AN ERROR HAS OCCURED [the index 'GetModelName' does not exist]` on `CBaseEntity` (`hndBadTrigger`).
   - **Fix (`overlay/game/server/baseentity.h`, `overlay/game/server/baseentity.cpp`):** Added `CBaseEntity::ScriptGetModelName()` returning `STRING( GetModelName() )` and bound `"GetModelName"` in `BEGIN_ENT_SCRIPTDESC_ROOT( CBaseEntity, ... )`.
2. **`c14m1_junkyard` (`anv_mapfixes.nuc` line 4614):** `AN ERROR HAS OCCURED [the index 'EntityOutputs' does not exist]`.
   - **Fix (`overlay/game/server/entityoutputs_l4d2.h`, registered in `overlay/game/server/vscript_global_parity_l4d2.h`):** Implemented the shared L4D2 2020 `CScriptEntityOutputs` (`EntityOutputs`) singleton over `CBaseEntity::GetDataDescMap()`, `CBaseEntityOutput`, and `CEventAction` (`GetNumElements`, `GetOutputTable`, `HasOutput`, `HasAction`, `AddOutput`, `RemoveOutput`).

- **Rebuilt 32-bit Linux `server.so` (`/var/tmp/l4d2-linux-game3/server.so`, installed to scratch only, not committed):**
  - Size: **`21,124,072 B`**, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`, `0` unresolved symbols (`ldd -r`).

### Per-Map Linux Campaign Runtime Matrix (Post-Fix)

| Campaign | Map | Role | Boot | Load (s) | VScript Errors | Missing Sound | NextBot / Scripts |
|---|---|---|---|---:|---:|---:|---|
| Dead Center | `c1m1_hotel` | start | PASS | 107.6 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Dead Center | `c1m4_atrium` | finale | PASS | 109.1 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Dark Carnival | `c2m1_highway` | start | PASS | 79.0 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Dark Carnival | `c2m5_concert` | finale | PASS | 94.2 | 0 (was 1) | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Swamp Fever | `c3m1_plankcountry` | start | PASS | 89.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Swamp Fever | `c3m4_plantation` | finale | PASS | 86.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Hard Rain | `c4m1_milltown_a` | start | PASS | 82.0 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| Hard Rain | `c4m5_milltown_escape` | finale | PASS | 79.0 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Parish | `c5m1_waterfront` | start | PASS | 83.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Parish | `c5m5_bridge` | finale | PASS | 83.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Passing | `c6m1_riverbank` | start | PASS | 83.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Passing | `c6m3_port` | finale | PASS | 86.5 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| No Mercy | `c8m1_apartment` | start | PASS | 79.0 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Last Stand | `c14m1_junkyard` | start | PASS | 110.7 | 0 (was 1) | 1* | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |
| The Last Stand | `c14m2_lighthouse` | finale | PASS | 76.0 | 0 | 0 | Active (`mapspawn.nut`, `anv_mapfixes.nut`) |

- `*` **`c14m1_junkyard` sound warning:** `S_StartSound: Failed to load sound 'physics/metal/vehicle_rollover1.wav', file probably missing from disk/repository`. Verified across all mounted `*_dir.vpk` indices that `vehicle_rollover1` is absent from Valve's shipped L4D2 depot VPKs (stock Last Stand map asset reference, not a sound-pipeline defect).
- **Remaining map-specific gaps:** Boot + mapspawn + Anniversary script initialization + NextBot activation are validated across all 15 maps (`0` crashes, `0` VScript errors); mid-map crescendo/finale trigger progressions (e.g., activating the concert stage, gas-can scavenge completion, bridge gauntlet escape), remaining intermediate maps, and deferred script methods not hit on spawn (`QueueSpeak`, `RushVictim`) remain outside this boot matrix.

---

## 38. Campaign Finale Progression Validation (`c2m5_concert` & `c1m4_atrium`, `validate_finale_progression_linux.py`)

Inventoried the actual BSP entity lumps (`trigger_finale`, `info_director`, `func_button`, `point_prop_use_target`, `game_scavenge_progress_display`) and `CFinaleTrigger` source (`game/shared/terror/finaletrigger.cpp`) for `c2m5_concert` (Dark Carnival Concert Finale, `type=2` `FINALE_CUSTOM_SCRIPTED`) and `c1m4_atrium` (Dead Center Atrium Scavenge Finale, `type=4` `FINALE_SCAVENGE`), then drove both finales on scratch copies of the zero-retail Linux runtime (`replacements/linux/validate_finale_progression_linux.py`, using `server.so` `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`, **zero binary changes needed**):

- **`c2m5_concert` (Dark Carnival Concert Finale):**
  - Entity I/O & progression: `stage_lights_button Press` -> `stage_escape_button Enable` + `ForceFinaleStart` -> `AdvanceFinaleState` -> `FinaleEscapeStarted` + `FinaleEscapeVehicleReadyForSurvivors`.
  - Concrete observed events & state: `4x player_left_checkpoint`, **`finale_start`**, **`player_left_start_area`** (`Director.HasAnySurvivorLeftSafeArea() == true`), **`create_panic_event`** on `AdvanceFinaleState`, **`finale_vehicle_incoming`**, **`finale_vehicle_ready`**.
  - Errors/crashes: **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
- **`c1m4_atrium` (Dead Center Atrium Scavenge Finale):**
  - Entity I/O & progression: `button_elev_3rdfloor Press` -> `trigger_finale Enable` + `ForceFinaleStart` -> `@director runscriptcode "DirectorScript.MapScript.LocalScript.GasCanPoured()"` -> `FinaleEscapeStarted` + `FinaleWon`.
  - Concrete observed events & state: `4x player_left_checkpoint`, **`finale_start`**, **`explain_scavenge_goal`** (`GetScavengeItemsGoal() == 13`, `GetScavengeItemsRemaining() == 13`), **`player_left_start_area`** (`left_safe == true`), `GasCanPoured()` callback executed cleanly, **`finale_vehicle_incoming`**.
  - Errors/crashes: **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
- **Proven progression vs cheat-assisted steps vs remaining blockers:**
  - **Proven production behavior:** Real `CFinaleTrigger` state machine (`ForceFinaleStart`, `AdvanceFinaleState`, `FinaleEscapeStarted`, `FinaleEscapeVehicleReadyForSurvivors`), map entity I/O (`stage_lights_button`, `stage_escape_button`, `button_elev_3rdfloor`, `trigger_finale`, `@director`), Director/Scavenge VScript queries & `GasCanPoured()` callback, and all fired game events executed cleanly with zero VScript/sound/crash failures.
  - **Cheat-assisted trigger dispatch:** Positioning and trigger firing used `sv_cheats 1`, `god 1`, `setpos`, `warp_all_survivors_here`, and `ent_fire` rather than autonomous player/bot navigation through live infected.
  - **Not yet proven (remaining gaps):** Full real-time multi-minute wave-clear combat (Tank 1 / Tank 2 kills, physically pouring all 13 gascans into `pour_target`, and boarding the rescue vehicle to fire `finale_win`) remains unautomated under ~3 FPS software OpenGL; deferred VScript methods (`QueueSpeak`, `RushVictim`) were not hit by either finale.

---

## 39. Physical Scavenge Finale Completion (`c1m4_atrium`, 13/13 Physical Pours -> `finale_vehicle_ready` -> `finale_vehicle_leaving` -> `finale_win`, `validate_scavenge_physical_linux.py`)

Ported `validate_scavenge_physical_windows.py` to Linux (`replacements/linux/validate_scavenge_physical_linux.py`) using `Xvfb` (`-ardelay 60000 -arinterval 60000` to disable X11 auto-repeat during continuous `+use` holds) + `xdotool` (`e` pickup and `keydown e` pour held until `gascan_pour_completed` fires under ~2.5 FPS software OpenGL), with **zero binary rebuilds needed** (`server.so` unchanged from `997de33`: `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`):

- **Exact Linux physical objective evidence (zero direct `GasCanPoured()`, team-score mutation, or `FinaleWon` calls):**
  - **13 / 13 real physical gascan pickups & pours (zero misses):** `xdotool` `e` (`+use`) picked up each live `weapon_gascan` (`active_wep: weapon_pistol -> weapon_gascan`, `free_cans: [13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0]`), and `xdotool keydown e` aimed at `point_prop_use_target` `pour_target` (`-4826, -3555, 70`) completed all 13 physical pours (`active_wep: weapon_gascan -> weapon_pistol`, **`13x Game Event Fired: gascan_pour_completed`**).
  - **Automatic finale progression, rescue boarding & win:** Production Director/map logic ran live common infected (`0 -> 6 -> 18 -> 19 -> 8`) and custom finale stage progression (`Beginning custom finale stage 3 of type 3`), fired **`Game Event Fired: finale_vehicle_ready`** automatically after physical pour #13, then after all 4 survivors entered enabled `trigger_escape` (`-4753, -3494, 72`), fired **`Game Event Fired: finale_vehicle_leaving`** and **`Game Event Fired: finale_win`** automatically via `OnEntireTeamStartTouch` -> `relay_car_escape` -> `relay_endgame` -> `FinaleEscapeFinished`.
  - **Zero errors & live `/proc/<pid>/maps` audit:** **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**, live `/proc/756/maps` during active scavenge: **`140` executable mappings (`27` game binaries, `0` retail)**.
- **Explicit evidence boundary:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1` during pours, `ForceFinaleStart`, and survivor positioning next to each `weapon_gascan` / `pour_target` / inside `trigger_escape`.
  - **Real production gameplay:** All 13 physical pickups (`+use`), carry-slot transitions, all 13 physical pours (`hold +use` on `pour_target`), all 13 `gascan_pour_completed` events and `GasCanPoured()` callbacks, custom finale stage progression, `relay_car_ready` -> `finale_vehicle_ready`, and `trigger_escape` -> `relay_car_escape` -> `finale_vehicle_leaving` -> `relay_endgame` -> **`finale_win`**.
  - **Still outside scope:** Autonomous unaided player/bot pathfinding and live combat without `god 1` / teleportation.

---

## 40. Production Chapter-Transition Validation (`c1m1_hotel -> c1m2_streets` & `c2m1_highway -> c2m2_fairgrounds`, `validate_chapter_transition_linux.py`)

Ported `validate_chapter_transition_windows.py` to Linux (`replacements/linux/validate_chapter_transition_linux.py`) using `Xvfb` (`-ardelay 60000 -arinterval 60000`) + `xdotool` (`e` `+use` checkpoint door closure), with **zero binary rebuilds needed** (`server.so` unchanged from `997de33`: `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`):

- **Exact Linux transition evidence (zero direct `changelevel` calls):**
  - **`c1m1_hotel -> c1m2_streets` (Dead Center):**
    - After chapter-1 intro cutscene release under ~3 FPS software OpenGL, all 4 survivors positioned inside the end saferoom (`human = (1888, 4574, 1188)`, `door_state = 2`).
    - Real X11 `xdotool` **`e`** (`+use`) closed `prop_door_rotating_checkpoint` -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> `round_start_pre_entity` / `round_start_post_nav` -> **`Map: c1m2_streets`** -> `[TAKEOVER]: Restoring LinuxChapTrans(2) after transition.` / `[TAKEOVER]: Found transition data for LinuxChapTrans(2).`
    - Post-transition verification: `VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` ran on both maps; `NextBot tickrate changed from 0 (0.000ms) to 3 (0.100ms)`; `CHAP_TRANS_STATE tag=post_transition map=c1m2_streets survivors=4 hp=100 active_wep=weapon_pistol left_safe=false`; `status`: `map : c1m2_streets at ( 2261, 5212, 510 )`, `# 2 1 "LinuxChapTrans" STEAM_1:0:19867238 02:20 49 0 active 20000 loopback`; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
    - Post-transition live `/proc/<pid>/maps` audit: **`140` executable mappings (`27` game binaries, `0` retail)**.
  - **`c2m1_highway -> c2m2_fairgrounds` (Dark Carnival):**
    - After chapter-1 intro release (`human = (-916, -2480, -1079)`, `door_state = 2`), real X11 `xdotool` **`e`** (`+use`) closed `prop_door_rotating_checkpoint` -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> `round_start_pre_entity` / `round_start_post_nav` -> **`Map: c2m2_fairgrounds`** -> `[TAKEOVER]: Restoring LinuxChapTrans(2) after transition.` / `[TAKEOVER]: Found transition data for LinuxChapTrans(2).`
    - Post-transition verification: `VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` ran on both maps; `NextBot tickrate changed from 0 (0.000ms) to 3 (0.100ms)`; `CHAP_TRANS_STATE tag=post_transition map=c2m2_fairgrounds survivors=4 hp=100 active_wep=weapon_pistol left_safe=false`; `status`: `map : c2m2_fairgrounds at ( 1637, 2975, 66 )`, `# 2 1 "LinuxChapTrans" STEAM_1:0:19867238 02:34 146 0 active 20000 loopback`; **`0` VScript errors**, **`0` missing sound errors**, **`0` crashes**.
    - Post-transition live `/proc/<pid>/maps` audit: **`140` executable mappings (`27` game binaries, `0` retail)**.
- **Explicit evidence boundary:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1`, and teleporting all 4 survivors into the end saferoom after the chapter-1 intro cutscene releases.
  - **Real production behavior:** Physical X11 `+use` (`e`) closing `prop_door_rotating_checkpoint`, `CPropDoorRotatingCheckpoint::OnDoorClosed()` -> `InfoChangelevel::OnCheckpointDoorClosed()` containment/door checks, `map_transition`, `Host_Changelevel`, `[TAKEOVER]` transition data restore, next-map `mapspawn.nut` / `anv_mapfixes.nut` / Nav / NextBot init, survivor/bot continuity (`survivors=4`, `hp=100`, `active_wep=weapon_pistol`, `left_safe=false`), and zero-retail post-transition `/proc/<pid>/maps` state.
  - **Still outside scope:** Non-default mid-chapter loadout/damaged-HP carry verification, autonomous full-chapter traversal, and LAN multiplayer client reconnect across `Host_Changelevel`.

---

## 41. Two-Player Multiplayer Chapter-Transition Continuity (`c1m1_hotel -> c1m2_streets`, `validate_mp_chapter_transition_linux.py`)

Ported `validate_mp_chapter_transition_windows.py` to Linux (`replacements/linux/validate_mp_chapter_transition_linux.py`) using two isolated `Xvfb` displays (`:90` Host, `:91` Client) + `xdotool`, with **zero binary rebuilds needed** (`server.so` unchanged from `997de33`: `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`):

- **Setup path (LAN direct-connect, explicitly distinguished from lobby UI):**
  - Host (`/var/tmp/l4d2-linux-mp-chaptrans/rt_host`, `:90`): `LinuxHost` (`STEAM_1:1:19867186`, UDP `172.29.192.82:27015`), `+sv_lan 1 +sv_allow_lobby_connect_only 0 +map c1m1_hotel`.
  - Client (`/var/tmp/l4d2-linux-mp-chaptrans/rt_client`, `:91`): `LinuxClient` (`STEAM_1:0:19867187`, UDP `172.29.192.82:27006`), `+connect 172.29.192.82:27015` on `c1m1_hotel` only (**zero manual `connect` after transition**).
- **Exact Linux multiplayer transition & post-transition evidence (zero direct `changelevel`, zero manual reconnect):**
  - Pre-transition (`c1m1_hotel`): `LinuxClient` joined and possessed `Mechanic` (`survivors=4 humans=2 host_hp=100 host_wep=weapon_pistol client_hp=100 client_wep=weapon_pistol`); all 4 survivors (`LinuxHost`, `LinuxClient`, 2 bots) positioned inside the end saferoom (`host=(1888,4574,1188)`, `client=(2112,4472,1188)`, `door_state=2`, `moved=1`).
  - Real X11 `xdotool` **`e`** (`+use`) on Host closed `checkpoint_entrance` -> **`Game Event Fired: map_transition`** -> **`---- Host_Changelevel ----`** -> **`Map: c1m2_streets`** loaded automatically on **BOTH** Host and Client (`VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` on both chapters).
  - Production `[TAKEOVER]` restore sequence on `c1m2_streets`:
    - `[TAKEOVER]: Restoring LinuxHost(2) after transition.` / `[TAKEOVER]: Found transition data for LinuxHost(2).`
    - `[TAKEOVER]: Creating placeholder bot Ellis for LinuxClient(6)` -> `[TAKEOVER]: Restoring LinuxClient(6) after transition.` -> `[TAKEOVER]: Found transition data for LinuxClient(6).` -> `[TAKEOVER]: LinuxClient (6) possessed Mechanic`.
  - Session continuity (`status` on both processes, continuous userid `#6` and connection timer `01:54 -> 03:32` on Host / `01:42 -> 03:36` on Client, zero disconnect):
    - Host: `# 2 1 "LinuxHost" STEAM_1:1:19867186 04:03 159 0 active 20000 loopback` + `# 6 5 "LinuxClient" STEAM_1:0:19867187 03:32 229 0 active 20000 172.29.192.82:27006`.
    - Client: `# 2 1 "LinuxHost" STEAM_1:1:19867186 04:07 158 0 active 20000` + `# 6 5 "LinuxClient" STEAM_1:0:19867187 03:36 227 0 active 20000`.
    - Survivor/bot state: `survivors=4 humans=2 host_hp=100 host_wep=weapon_pistol client_hp=100 client_wep=weapon_pistol left_safe=false`.
  - **Post-transition Client -> Host movement replication on `c1m2_streets`:** Real X11 `w` hold (`2.5s`) on Client displaced Client locally **`92.22` Hammer units** (`(2480.00, 5128.00, 510.03)` -> `(2426.93, 5052.58, 509.74)`) and replicated on Host server-side **`107.65` Hammer units** (`(2480, 5128, 448)` -> `(2418, 5040, 448)`).
  - **Zero errors & post-transition dual `/proc/<pid>/maps` zero-retail audits:** Host **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**; Client **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**.
- **Evidence boundary & remaining gaps:**
  - **Cheat-assisted:** `sv_cheats 1`, `god 1`, `sb_stop 1`, and server-side positioning of all 4 survivors into the `c1m1_hotel` end saferoom.
  - **Real production behavior:** UDP listen-server multiplayer signon, real X11 `+use` (`e`) checkpoint door closure, `InfoChangelevel` 4-survivor (2 human + 2 bot) containment check, `map_transition`, `Host_Changelevel`, automatic Client map transition without reconnect, `[TAKEOVER]` placeholder bot + transition data restore, continuous SteamID/userid/bot ownership, and post-transition Client -> Host movement replication.
  - **Still outside scope:** Lobby-UI-originated session transition (vs LAN direct-connect), non-default mid-chapter loadout/damaged-HP carry across multiplayer transitions, and full-chapter unaided traversal.

---

## 42. Validated: Linux Game-UI Lobby-Originated Session Continuity Across `Host_Changelevel` (`c1m1_hotel -> c1m2_streets`, `validate_lobby_chapter_transition_linux.py`)

Ported `replacements/windows/validate_lobby_chapter_transition_windows.py` to Linux as `replacements/linux/validate_lobby_chapter_transition_linux.py` using two isolated `Xvfb` displays (`:92` Host, `:93` Client, `-ardelay 60000 -arinterval 60000`), `xdotool` UI clicks/keystrokes, and dual live `/proc/<pid>/maps` zero-retail audits (`server.so` unchanged from `997de33`: `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`, **zero binary changes needed**):

- **100% real Linux game-UI lobby setup (zero `connect` commands anywhere):**
  - Host (`LinuxHost STEAM_1:1:19867136`, `:92`): `Play Campaign` -> `Play With Friends` -> `Create New Campaign Lobby` -> `Public Game` + `Local Server` -> `CREATE LOBBY` (`lobby_018400009e29f9b1.ini`).
  - Client (`LinuxClient STEAM_1:0:19867137`, `:93`): `Play Campaign` -> `Quick Match` (production `CMatchSearcher` discovery & join).
  - Host clicked `START THE GAME` -> both instances loaded `c1m1_hotel` on the lobby-reserved listen server (**`-> Reservation cookie 18400009e29f9b1: reason netsupport`**).
- **Explicit proof boundary (`sv_cheats 0` production enforcement):**
  - Verified live on the lobby-launched listen server: **`"sv_cheats" = "0"`** (production lobby security blocks `setpos`/`god`/`script_execute`; we did NOT weaken production server rules).
  - Because cheat-assisted saferoom teleportation is unavailable under `sv_cheats 0` and autonomous 5-floor traversal is an automation boundary (while real `+use` checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel` was already proven in Sections 40–41), this harness triggers `Host_Changelevel` via legitimate non-cheat Host `changelevel c1m2_streets` (zero manual `connect` anywhere).
- **Exact Linux lobby-session continuity evidence across `Host_Changelevel` (zero manual reconnect):**
  - Host `changelevel c1m2_streets` -> **`---- Host_Changelevel ----`** -> **`Map: c1m2_streets`** loaded automatically on **BOTH** Host and Client (`VSCRIPT: Running mapspawn.nut` + `VSCRIPT: Running anv_mapfixes.nut` on both chapters).
  - Continuous SteamIDs, userids (`#2`, `#3`), and connection timers across map change (zero disconnect/drop/reservation rejection):
    - Host `status`: `# 2 1 "LinuxHost" STEAM_1:1:19867136 00:53 -> 01:41 -> 01:53 active 20000 127.0.0.1:27005` + `# 3 2 "LinuxClient" STEAM_1:0:19867137 00:52 -> 01:41 -> 01:53 active 20000 127.0.0.1:27006`.
    - Client `status`: `# 2 1 "LinuxHost" STEAM_1:1:19867136 01:44 active 20000` + `# 3 2 "LinuxClient" STEAM_1:0:19867137 01:43 active 20000`.
  - **Post-transition active Client replication on `c1m2_streets`:** Real X11 `w` hold (`3.0s`) displaced Client **`54.50` Hammer units** (`(2441.36, 5080.04, 510.03)` -> `(2439.25, 5025.58, 510.33)`), and active (non-SPEC) Client `say lobby_chap_trans_ok` replicated verbatim to Host (`LinuxClient :  lobby_chap_trans_ok`).
  - **Zero errors & post-transition dual `/proc/<pid>/maps` zero-retail audits:** Host **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**; Client **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**.
- **Remaining gaps:** Autonomous unaided full-chapter traversal under `sv_cheats 0` to reach the end saferoom door in a live lobby session.

---

## 43. Validated: Linux Two-Player Non-Default Campaign Carry-State Preservation (`c1m1_hotel -> c1m2_streets`, `validate_carry_state_linux.py`)

Ported `replacements/windows/validate_carry_state_windows.py` to Linux as `replacements/linux/validate_carry_state_linux.py` using two isolated `Xvfb` displays (`:94` Host, `:95` Client, `-ardelay 60000 -arinterval 60000`), real X11 `+use` (`e`) checkpoint-door closure -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel`, and dual live `/proc/<pid>/maps` zero-retail audits (`server.so` unchanged from `997de33`: `21,124,072 B`, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`, **zero binary changes needed**):

- **Pre/Post Carry-State Evidence (zero direct `changelevel`, zero manual `connect` after transition, zero post-transition mutation):**

| Player / Identity | Field | Pre-Transition (`c1m1_hotel`) | Post-Transition (`c1m2_streets`) | Notes |
|---|---|---|---|---|
| `LinuxHost` (`char=0`, `STEAM_1:1:19867186`, `#2`) | Perm HP / Temp HP | `47` / `25.00` | `47` / `20.24` (`18.73` post-move) | Exact perm HP; temp HP preserved with live `0.27 HP/s` production decay |
| `LinuxHost` | Slot 0 (Primary) | `weapon_rifle_ak47` (`clip=23, res=180`) | `weapon_rifle_ak47` (`clip=23, res=180`) | Exact weapon, clip, reserve ammo |
| `LinuxHost` | Slot 1 (Secondary) | `weapon_pistol_magnum` (`clip=6`) | `weapon_pistol_magnum` (`clip=6`) | Exact weapon & clip |
| `LinuxHost` | Slots 2 / 3 / 4 | `weapon_molotov` / `weapon_first_aid_kit` / `weapon_pain_pills` | `weapon_molotov` / `weapon_first_aid_kit` / `weapon_pain_pills` | All 3 slots exact |
| `LinuxClient` (`char=1`, `STEAM_1:0:19867187`, `#6`) | Perm HP / Temp HP | `63` / `18.00` | `63` / `13.36` (`11.84` post-move) | Exact perm HP; temp HP preserved with live `0.27 HP/s` production decay |
| `LinuxClient` | Slot 0 (Primary) | `weapon_autoshotgun` (`clip=7, res=42`) | `weapon_autoshotgun` (`clip=7, res=42`) | Exact weapon, clip, reserve ammo |
| `LinuxClient` | Slot 1 (Secondary) | `weapon_pistol_magnum` (`clip=5`) | `weapon_pistol_magnum` (`clip=5`) | Exact weapon & clip |
| `LinuxClient` | Slots 2 / 3 / 4 | `weapon_pipe_bomb` / `weapon_defibrillator` / `weapon_adrenaline` | `weapon_pipe_bomb` / `weapon_defibrillator` / `weapon_adrenaline` | All 3 slots exact |

- **Post-transition continuity & dual `/proc/<pid>/maps` zero-retail audits:**
  - `Game Event Fired: map_transition` -> `---- Host_Changelevel ----` -> `Map: c1m2_streets` on BOTH Host and Client (`survivors=4 humans=2 left_safe=false`, continuous userids `#2`/`#6`, timers `02:43 -> 04:37 -> 04:51` and `02:15 -> 04:10 -> 04:23`).
  - Client spawned facing saferoom wall at `(2304,5096,448)` (`0.92` Hammer units local displacement on `w`; unobstructed `c1m2_streets` Client -> Host movement replication already proven at `92.22`/`107.65` Hammer units in Section 41 and `54.50` Hammer units in Section 42).
  - Host: **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**; Client: **`0` VScript / `0` sound / `0` crashes**, **`140` executable mappings (`27` game binaries, `0` retail)**.
- **Remaining gaps:** Dead-survivor 50-HP checkpoint respawn path (`playerchangelevel.cpp:1889`) and weapon upgrade-pack ammo (incendiary/explosive/laser).

## 44. Phase 1 Cross-Machine LAN Lobby Discovery & Host-Authoritative TCP State Sync (Linux, Isolated Network Namespaces + Packet Capture)

- **Scope & Contract:** Implemented Phase 1 from `docs/LAN_DISCOVERY_DESIGN.md` strictly inside the Steam replacement (`libsteam_api.so` only; zero changes to `engine.so`, `server.so`, `client.so`, or `matchmaking.so`). Portable C++98 POSIX/Winsock2 transport in `replacements/steam/steam_lan_matchmaking.h`, wired into `replacements/steam/steam_matchmaking_l4d2.h` and `replacements/steam/steam_api_l4d2.cpp` with `L4D2_LAN_MM_MODE=auto|lan_only|file_only`. Fail-closed internet/WAN/Steam-service stubs (`ISteamMatchmakingServers002`, invites, cloud, workshop, stats) remain untouched.
- **Rebuilt 32-bit Artifact:** `/var/tmp/l4d2-linux-steam/libsteam_api.so` (`360,196 B`, `sha256: dcc2b2e0ca95013c399db7f4ab1eff138bf5f9b52ae21c8167b5681cd837725f`, `583` exported Steam symbols, `0` unresolved symbols via `ldd -r`).
- **1. Isolated-Namespace ABI + Packet-Capture Validation (`replacements/steam/validate_lan_matchmaking_netns_linux.py`):**
  - Two isolated Linux network namespaces (`l4d2_lan_h` = `10.200.1.1/24` <-> `l4d2_lan_c` = `10.200.1.2/24` via `veth_l4h`/`veth_l4c`), `L4D2_LAN_MM_MODE=lan_only`, distinct nonexistent lobby dirs (`host_lobby_files=0`, `client_lobby_files=0`).
  - Verified full `ISteamMatchmaking009` lifecycle across namespaces: `CreateLobby`, `SetLobbyData`, filtered `RequestLobbyList`, pre-join `GetLobbyData`, `JoinLobby`, `LobbyChatUpdate_t(Entered)`, `SetLobbyMemberData`, live `SetLobbyData`, bidirectional binary `SendLobbyChatMsg` with edge bytes (`0x00, 0x0A, 0x0D, 0x7F, 0x80, 0xFE, 0xFF`, exact `14 B` & `13 B` match), `SetLobbyGameServer` -> `LobbyGameCreated_t` (`0AC80101:27015`), and `LeaveLobby` -> `LobbyChatUpdate_t(Left)` (`membersAfterLeave=1`).
  - Raw `AF_PACKET` capture on `veth_l4h`: `39` Ethernet/IPv4 packets including `2` UDP `L4D2_LAN_QUERY` (`10.200.1.2 -> 255.255.255.255:27045` & `10.200.1.255:27045`, `ttl=1`, `16 B`), `2` UDP `L4D2_LAN_OFFER` (`10.200.1.1:27045 -> 10.200.1.2`, `ttl=1`, `133 B`), and `13` TCP `L4TC` frames (`types 1,2,3,4,5,6,8,10,11`).
- **2. Full Real Game-UI Isolated-Namespace Validation (`replacements/linux/validate_lan_lobby_netns_linux.py`):**
  - Two live zero-retail `hl2_linux` instances in `l4d2_lan_h` (`10.200.1.1`, Xvfb `:96`) and `l4d2_lan_c` (`10.200.1.2`, Xvfb `:97`), `L4D2_LAN_MM_MODE=lan_only`, **`lobby_files: host=0 client=0`**, **zero manual `connect`**.
  - Host created Public + Local Server lobby via real UI; Client discovered & joined via real `Play Campaign -> Quick Match`; Host clicked `START THE GAME` -> both loaded `c1m1_hotel` (`host_ready=True client_ready=True` in `112.1s`).
  - Live `status` on Host showed `# 2 1 "NetnsHost" STEAM_1:1:19867186 active 127.0.0.1:27005` + `# 3 2 "NetnsClient" STEAM_1:0:19867187 active 10.200.1.2:27006`; Client `say lan_netns_ok` replicated to Host (`chat_replicated=True`); `0` VScript errors, `0` missing-sound errors; dual `/proc/<pid>/maps` audits: Host `140` mappings (`27` game, `0` retail), Client `140` mappings (`27` game, `0` retail).
  - Raw `AF_PACKET` capture on `veth_l4h`: `2` UDP `L4D2_LAN_QUERY` (`ttl=1`, `16 B`), `2` UDP `L4D2_LAN_OFFER` (`ttl=1`, `837 B`), `60` TCP `L4TC` lobby/KeyValues-RPC frames (`10.200.1.2:37802 <-> 10.200.1.1:42445`), `1` UDP `C2S_CONNECT` (`10.200.1.2 -> 10.200.1.1:27015`), and `421` Client->Host + `694` Host->Client UDP game packets.
  - **Operational Linux `/etc/hosts` finding:** Stock Debian/Ubuntu/WSL `/etc/hosts` maps `$(hostname)` to `127.0.1.1`, causing `engine.so`'s `NET_GetLocalAddress()` to advertise `127.0.1.1:27015` in `Server/adrlocal` unless `/etc/hosts` resolves the host's hostname to its LAN IPv4 (verified via per-namespace `/etc/netns/l4d2_lan_h/hosts` without modifying `engine.so`).
- **3. Post-Rebuild Regressions:**
  - `replacements/steam/validate_matchmaking_linux.py` (legacy file-mode ABI): **PASS** (`0` remaining lobby files, exit `0`).
  - `replacements/linux/validate_lan_mp_linux.py` (two-instance LAN direct-connect): **PASS** (both alive, `2 humans`, exit `0`).
- **Design Reference:** See `docs/LAN_DISCOVERY_DESIGN.md` for the full 2013 source trace, wire protocol, and remaining Windows / cross-OS steps.

---

## 45. Full 57-Map Official Campaign Matrix & Carry-State Edge Cases (Linux Zero-Retail)

Extended `replacements/linux/validate_campaign_matrix_linux.py` (`--remaining` / `--all`) to cover all **42** remaining intermediate and DLC campaign maps (bringing total validated coverage to all **57** official campaign chapters across all 14 campaigns), and added `replacements/linux/validate_carry_edge_cases_linux.py` for production carry-state edge cases across real X11 `+use` checkpoint-door transitions (`c1m1_hotel -> c1m2_streets`).

- **No binary changes required:** Existing zero-retail Linux `server.so` (`21,124,072` bytes, `sha256: 5f22305c9bd6eff06fae6b1b7372d9060fbde3bf1758d08a0f94a588c1d4894f`) and `libsteam_api.so` (`360,196` bytes, `sha256: dcc2b2e0ca95013c399db7f4ab1eff138bf5f9b52ae21c8167b5681cd837725f`) required zero rebuilds — zero new VScript compatibility gaps were exposed across all 42 intermediate and DLC maps.
- **Part 1 — Remaining 42-Map Matrix (`validate_campaign_matrix_linux.py --remaining`):**
  - **Booted:** **`42/42`** (`c1m2_streets`..`c13m4_cutthroatcreek`; combined with the 15 opening/finale chapters in Section 36 = **`57/57`** official campaign chapters).
  - **Zero crashes:** **`42/42`**.
  - **Zero VScript errors:** **`42/42`**.
  - **Active NextBot simulation:** **`42/42`**.
  - **Active `mapspawn.nut` / `anv_mapfixes.nut` scripts:** **`42/42`**.
  - **Zero-retail `/proc/<pid>/maps` audit:** **`42/42`** (`140` executable mappings, `27` game binaries, `0` retail hits on every map).
  - **Zero missing sounds:** **`41/42`** (`56/57` combined).
    - **1 remaining non-fatal sound load warning on `c13m3_memorialbridge`:** `S_StartSound: Failed to load sound 'physics/metal/vehicle_rollover2.wav', file probably missing from disk/repository`. The file exists on disk at `update/sound/physics/metal/vehicle_rollover2.wav` (`160,814` bytes, valid RIFF/WAVE PCM) and is indexed in `update/sound/sound.cache`, and the map boots and runs cleanly with zero crashes and zero VScript errors; on Windows the identical map passes with `0` missing sounds (`42/42`). Cause is an unfixed Linux `sound.cache`/search-path lookup quirk for this `update/`-layered WAV.
- **Part 2 — Carry-State Edge Cases (`validate_carry_edge_cases_linux.py`, `c1m1_hotel -> c1m2_streets`, real X11 `+use` `'e'` checkpoint door):**
  - **PASS** (exit `0`, zero binary/code fixes needed):
    - **Dead survivors -> 50 HP respawn:** Both human `LinuxClient` (`char=1`, `life=1` pre-close) and bot `Ellis` (`char=3`, `life=1` pre-close) respawned ALIVE (`life=512`, `hp=50`, `temp_hp=0.00`) in `c1m2_streets` per `PlayerSaveData` / `CheckpointRespawn` semantics.
    - **Deployed upgrade packs & upgraded ammo carry:** Deployed `upgrade_ammo_incendiary` + `upgrade_ammo_explosive` packs spawned cleanly. `LinuxHost` retained `weapon_rifle_ak47(clip=27,upg=5,uammo=27)` (`UPGRADE_INCENDIARY_AMMO | UPGRADE_LASER_SIGHT`) + carried `slot3=weapon_upgradepack_incendiary`; living bot `Coach` retained `weapon_autoshotgun(clip=7,upg=2,uammo=7)` (`UPGRADE_EXPLOSIVE_AMMO`) + carried `slot3=weapon_upgradepack_explosive`.
    - **Zero-error & dual `/proc/<pid>/maps` audits:** `0` VScript errors, `0` sound errors, `0` crashes on both Host and Client; Host `140` mappings (`27` game, `0` retail) and Client `140` mappings (`27` game, `0` retail).




























