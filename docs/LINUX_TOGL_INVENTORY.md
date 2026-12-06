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
- **Build artifact (local, not committed):** `/var/tmp/l4d2-togl-build/libtogl.so` (`764 KB`, `ELF 32-bit LSB shared object, Intel 80386`, `sha256: 2eb82597289c9832f110956c4bcdc966fd70d7a48dc215abd8611befb3761e2f`).

### `.dynsym` Comparison vs Reference `lib/public/linux32/libtogl.so`

Verified via `replacements/togl/compare_dynsym.py` and `ldd -r`:

| Metric | Reference `libtogl.so` | Replacement `libtogl.so` | Notes |
|---|---:|---:|---|
| `DT_NEEDED` | `libtier0.so`, `libvstdlib.so`, `libm.so.6`, `libdl.so.2`, `libstdc++.so.6`, `libpthread.so.0`, `ld-linux.so.2`, `libc.so.6` | `libtier0.so`, `libvstdlib.so`, `libstdc++.so.6`, `libm.so.6`, `libgcc_s.so.1`, `libc.so.6` | `ldd -r` against L4D2 `libtier0.so` + `libvstdlib.so` reports **0 unresolved symbols** |
| Exported `.dynsym` | **283** | **274** | **273 common** (100% of all non-inline functional TOGL/D3D9/D3DX exports match) |
| Missing exports | — | **10** | 8 inline base-class dtors/vtables (`IUnknown::~IUnknown` D0/D1/D2, `_ZTV8IUnknown`, `IDirect3DResource9::~IDirect3DResource9` D0/D1/D2, `_ZTV18IDirect3DResource9`) + 2 legacy CRT symbols (`_init`, `_fini`) |
| Extra exports | — | **1** | `D3DXMATRIX::operator!=(D3DXMATRIX const&) const` (`_ZNK10D3DXMATRIXneERKS_`) |
| Undefined imports | **152** | **126** | **91 common**; 35 new are standard glibc/libm/libgcc helpers (`__isoc23_strtol`, `*_chk`, `cosf`/`powf`, `__divdi3`) plus `g_ClockSpeedSecondsMultiplier` (provided by `libtier0.so`) |

### ABI & Versioning Caveats (No Runtime Parity Claimed Yet)

1. **glibc symbol versions:** Building on Ubuntu 24.04 (`glibc 2.39`) introduces versioned imports up to `GLIBC_2.38` (`__isoc23_strtol`/`strtoul`/`wcstol`), `GLIBC_2.34`, `GLIBC_2.33` (`stat`), `GLIBC_2.29`, and `GLIBC_2.27`. For older Steam Linux Runtime (`scout`/`soldier`) targets, build inside the target runtime container instead.
2. **`COpenGLEntryPoints` struct layout:** `ValveSoftware/ToGL`'s `glfuncs.h` appends 6 GL entrypoints relative to L4D2's `public/togl/linuxwin/glfuncs.h`. When building Linux `launcher.so` and `shaderapidx9.so` from source, compile them against `replacements/togl/public/` so both sides share the exact `COpenGLEntryPoints` layout; for drop-in testing against un-rebuilt retail binaries, verify field offsets before runtime testing.
3. **Runtime validation pending:** This milestone verifies 32-bit compilation, linking, `ldd -r` resolution, and `.dynsym` parity only; full Linux client boot/map-load testing has not been run yet.

