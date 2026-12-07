#!/usr/bin/env python3
"""Build 32-bit Linux engine-boot support modules from the L4D2 2013 source tree:
  - inputsystem.so
  - studiorender.so
  - vgui2.so
  - vguimatsurface.so
  - soundemittersystem.so
  - gameui.so
Plus source-built static library vgui_surfacelib (reusing source-built
libvgui_controls.a, libmatsys_controls.a, and videocfg.o from build_engine_linux.py).
"""

import os
import re
import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
SRC_ROOT = sys.argv[1] if len(sys.argv) > 1 else "/mnt/c/Users/Administrator/repos/left-4-dead-2"
CORE_DIR = sys.argv[2] if len(sys.argv) > 2 else "/var/tmp/l4d2-linux-core"
ENG_DIR = sys.argv[3] if len(sys.argv) > 3 else "/var/tmp/l4d2-linux-engine"
OUT_DIR = sys.argv[4] if len(sys.argv) > 4 else "/var/tmp/l4d2-linux-support6"
JOBS = int(os.environ.get("JOBS", "8"))
TARGETS = os.environ.get("TARGETS", "all").split(",")

LIB_DIR = os.environ.get("LIB_DIR", "/var/tmp/l4d2-linux-libs")
STEAM_LIB_DIR = os.environ.get("STEAM_LIB_DIR", "/var/tmp/l4d2-linux-steam")
TOGL_DIR = os.path.join(REPO_ROOT, "replacements", "togl")
COMPAT_C = os.path.join(TOGL_DIR, "glibc_finite_compat.c")

EXCL_TAGS = [
    "[$WIN32]", "[$WINDOWS]", "[$X360]", "[$OSXALL]", "[$OSX]",
    "[$WIN32||$X360]", "[$WINDOWS||$X360]", "[!$POSIX]", "[!$LINUXALL]",
    "[$DEDICATED]", "[$WIN32||$OSXALL]", "[$PS3]",
]

COMMON_CXXFLAGS = [
    "-m32", "-fPIC", "-O2", "-std=gnu++98", "-fpermissive", "-fno-strict-aliasing",
    "-fvisibility=hidden", "-msse2", "-mfpmath=sse", "-mstackrealign",
    "-Wno-invalid-offsetof", "-Wno-write-strings", "-Wno-unused-local-typedefs",
    "-include", "time.h",
    "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1", "-DGNUC=1", "-DCOMPILER_GCC=1",
    "-D_DLL_EXT=.so", "-DNO_MALLOC_OVERRIDE", "-D_GLIBCXX_USE_CXX11_ABI=0", "-DUSE_SDL=1",
    f"-I{TOGL_DIR}/public",
    f"-I{SRC_ROOT}/public",
    f"-I{SRC_ROOT}/public/tier0",
    f"-I{SRC_ROOT}/public/tier1",
    f"-I{SRC_ROOT}/public/tier2",
    f"-I{SRC_ROOT}/public/tier3",
    f"-I{SRC_ROOT}/public/mathlib",
    f"-I{SRC_ROOT}/public/vstdlib",
    f"-I{SRC_ROOT}/public/appframework",
    f"-I{SRC_ROOT}/common",
    "-I/usr/include/SDL2",
    "-I/usr/include/freetype2",
    "-I/usr/include/x86_64-linux-gnu",
]


def resolve_src(rel: str) -> str:
    ov = os.path.join(REPO_ROOT, "overlay", rel)
    return ov if os.path.isfile(ov) else os.path.join(SRC_ROOT, rel)


def parse_vpc_sources(vpc_rel: str, base_dir_rel: str, skip_files=()):
    txt = open(os.path.join(SRC_ROOT, vpc_rel), errors="replace").read()
    seen = []
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("//") or s.startswith("-$File"):
            continue
        m = re.search(r'"([^"]+\.(?:cpp|c|cc))"(.*)$', s, re.I)
        if not m:
            continue
        f, rest = m.group(1), m.group(2)
        if any(t in rest for t in EXCL_TAGS):
            continue
        norm = f.replace("\\", "/").replace("$SRCDIR/", "").replace("$ESRCDIR/", "")
        rel = norm if f.startswith("$SRCDIR") else os.path.normpath(os.path.join(base_dir_rel, norm)).replace("\\", "/")
        if rel == "public/crtmemdebug.cpp" or rel in skip_files:
            continue
        if rel not in seen and os.path.isfile(resolve_src(rel)):
            seen.append(rel)
    return seen


def compile_one(rel: str, obj_dir: str, extra_flags: list):
    src = resolve_src(rel)
    obj = os.path.join(obj_dir, rel.replace("/", "_") + ".o")
    if os.path.isfile(obj) and os.path.getmtime(obj) >= os.path.getmtime(src):
        return (rel, obj, True, "")
    compiler = "gcc" if src.endswith(".c") else "g++"
    flags = [f for f in COMMON_CXXFLAGS if not (compiler == "gcc" and f in ("-std=gnu++98", "-fpermissive", "-Wno-invalid-offsetof", "-Wno-unused-local-typedefs"))]
    cmd = [compiler] + flags + extra_flags + ["-c", src, "-o", obj]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        err = "\n".join((p.stderr or p.stdout).splitlines()[:25])
        return (rel, obj, False, err)
    return (rel, obj, True, "")


def compile_batch(name: str, srcs: list, obj_dir: str, extra_flags: list):
    os.makedirs(obj_dir, exist_ok=True)
    print(f"=== Compiling {name} ({len(srcs)} TUs, JOBS={JOBS}) ===", flush=True)
    objs = []
    fails = []
    with ThreadPoolExecutor(max_workers=JOBS) as ex:
        futs = {ex.submit(compile_one, r, obj_dir, extra_flags): r for r in srcs}
        done = 0
        for fut in as_completed(futs):
            rel, obj, ok, err = fut.result()
            done += 1
            if ok:
                objs.append(obj)
            else:
                fails.append((rel, err))
                print(f"FAIL [{done}/{len(srcs)}] {rel}\n{err}\n", flush=True)
    if fails:
        print(f"SUMMARY {name}: {len(fails)}/{len(srcs)} failed:", flush=True)
        for rel, _ in fails[:30]:
            print(f"  - {rel}")
        return None
    print(f"  OK {name}: {len(objs)}/{len(srcs)} compiled", flush=True)
    return sorted(objs)


def link_so(name: str, objs: list, compat_obj: str, archives: list, dyn_libs: list):
    out_so = os.path.join(OUT_DIR, f"{name}.so")
    cmd = [
        "g++", "-m32", "-shared", "-fPIC", "-mstackrealign",
        "-Wl,--allow-multiple-definition",
        "-Wl,--enable-new-dtags", "-Wl,-z,origin", "-Wl,-rpath,$ORIGIN",
        "-o", out_so,
    ] + objs + [compat_obj, "-Wl,--start-group"] + archives + [
        "-Wl,--end-group",
        f"-L{CORE_DIR}", f"-L{STEAM_LIB_DIR}",
        "-ltier0", "-lvstdlib",
    ] + dyn_libs + ["-ldl", "-lpthread", "-lm", "-lrt"]
    subprocess.check_call(cmd)
    sz = os.path.getsize(out_so)
    sha = subprocess.check_output(["sha256sum", out_so], text=True).split()[0]
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{CORE_DIR}:{STEAM_LIB_DIR}"
    ldd_out = subprocess.run(["ldd", "-r", out_so], env=env, capture_output=True, text=True)
    bad = [l for l in (ldd_out.stdout + ldd_out.stderr).splitlines() if "undefined symbol" in l or "not found" in l]
    print(f"LINKED {name}.so: {sz} B | sha256={sha} | unresolved={len(bad)}", flush=True)
    for l in bad[:15]:
        print("  UNRES:", l, flush=True)
    if bad:
        sys.exit(1)
    return out_so


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(os.path.join(OUT_DIR, "obj"), exist_ok=True)
    compat_obj = os.path.join(OUT_DIR, "obj/glibc_finite_compat.o")
    subprocess.check_call(["gcc", "-m32", "-fPIC", "-O2", "-fno-math-errno", "-c", COMPAT_C, "-o", compat_obj])

    # Build source-present static lib vgui_surfacelib
    surf_srcs = parse_vpc_sources("vgui2/vgui_surfacelib/vgui_surfacelib.vpc", "vgui2/vgui_surfacelib")
    surf_objs = compile_batch("vgui_surfacelib", surf_srcs, os.path.join(OUT_DIR, "obj/vgui_surfacelib"),
                              [f"-I{SRC_ROOT}/vgui2/vgui_surfacelib", f"-I{SRC_ROOT}/vgui2/include"])
    if surf_objs is None:
        sys.exit(1)
    surfacelib_a = os.path.join(OUT_DIR, "libvgui_surfacelib.a")
    if os.path.exists(surfacelib_a):
        os.remove(surfacelib_a)
    subprocess.check_call(["ar", "rcs", surfacelib_a] + surf_objs)

    vgui_controls_a = os.path.join(ENG_DIR, "libvgui_controls.a")
    matsys_controls_a = os.path.join(ENG_DIR, "libmatsys_controls.a")
    videocfg_o = os.path.join(ENG_DIR, "obj/videocfg/videocfg_videocfg.cpp.o")

    def lib(n):
        return os.path.join(LIB_DIR, f"{n}.a")

    specs = [
        ("inputsystem", "inputsystem/inputsystem.vpc", "inputsystem", (),
         [f"-I{SRC_ROOT}/inputsystem"],
         [lib("tier2"), lib("tier1")],
         ["-l:libSDL2-2.0.so.0"]),

        ("studiorender", "studiorender/studiorender.vpc", "studiorender", (),
         ["-DSTUDIORENDER_EXPORTS=1", "-DPROTECTED_THINGS_ENABLE=1", f"-I{SRC_ROOT}/studiorender"],
         [lib("bitmap"), lib("mathlib"), lib("tier2"), lib("tier3"), lib("tier1")],
         []),

        ("vgui2", "vgui2/src/vgui_dll.vpc", "vgui2/src", (),
         ["-DDONT_PROTECT_FILEIO_FUNCTIONS=1", f"-I{SRC_ROOT}/vgui2/include", f"-I{SRC_ROOT}/vgui2/src"],
         [surfacelib_a, lib("tier2"), lib("tier3"), lib("dmxloader"), lib("tier1")],
         ["-l:libSDL2-2.0.so.0", "-lfreetype", "-lfontconfig"]),

        ("vguimatsurface", "vguimatsurface/vguimatsurface.vpc", "vguimatsurface", (),
         [
             "-DBENCHMARK=1", "-DVGUIMATSURFACE_DLL_EXPORT=1", "-DGAMEUI_EXPORTS=1",
             "-DDONT_PROTECT_FILEIO_FUNCTIONS=1", "-DPROTECTED_THINGS_ENABLE=1",
             f"-I{SRC_ROOT}/vguimatsurface", f"-I{SRC_ROOT}/vgui2/include",
         ],
         [lib("bitmap"), lib("mathlib"), lib("tier2"), lib("tier3"), vgui_controls_a, surfacelib_a, lib("dmxloader"), lib("tier1")],
         ["-l:libSDL2-2.0.so.0", "-lfreetype", "-lfontconfig"]),

        ("soundemittersystem", "soundemittersystem/soundemittersystem.vpc", "soundemittersystem", (),
         ["-DSOUNDEMITTERSYSTEM_EXPORTS=1", "-DPROTECTED_THINGS_ENABLE=1", "-DTERROR=1",
          f"-I{SRC_ROOT}/soundemittersystem", f"-I{SRC_ROOT}/game/shared"],
         [lib("tier2"), lib("tier1")],
         []),

        ("gameui", "gameui/gameui.vpc", "gameui", (),
         [
             "-DGAMEUI_EXPORTS=1", "-DVERSION_SAFE_STEAM_API_INTERFACES=1", "-DBINK_VIDEO=1",
             f"-I{SRC_ROOT}/gameui", f"-I{SRC_ROOT}/gameui/l4d360ui", f"-I{SRC_ROOT}/vgui2/include",
             f"-I{SRC_ROOT}/thirdparty/jpeg-8",
         ],
         [
             lib("bitmap"), lib("dmxloader"), lib("mathlib"), matsys_controls_a,
             lib("tier2"), lib("tier3"), vgui_controls_a, lib("vpklib"), lib("vtf"), lib("tier1"),
         ],
         ["-lsteam_api", "-ljpeg", "-l:libSDL2-2.0.so.0"]),
    ]

    for name, vpc, base_dir, skip, extra, archives, dyn in specs:
        if "all" not in TARGETS and name not in TARGETS:
            continue
        srcs = parse_vpc_sources(vpc, base_dir, skip)
        objs = compile_batch(name, srcs, os.path.join(OUT_DIR, "obj", name), extra)
        if objs is None:
            sys.exit(1)
        if name == "gameui":
            objs = objs + [videocfg_o]
        link_so(name, objs, compat_obj, archives, dyn)


if __name__ == "__main__":
    main()
