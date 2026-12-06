#!/usr/bin/env python3
"""Build 32-bit Linux engine.so (plus source-built videocfg/vgui_controls/matsys_controls static libs)
from the L4D2 2013 source tree using engine/engine_inc.vpc."""

import os
import re
import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "..", ".."))
SRC_ROOT = sys.argv[1] if len(sys.argv) > 1 else "/mnt/c/Users/Administrator/repos/left-4-dead-2"
CORE_DIR = sys.argv[2] if len(sys.argv) > 2 else "/var/tmp/l4d2-linux-core"
OUT_DIR = sys.argv[3] if len(sys.argv) > 3 else "/var/tmp/l4d2-linux-engine"
JOBS = int(os.environ.get("JOBS", "8"))

LIB_DIR = os.path.join(SRC_ROOT, "lib", "public", "linux32")
LIB32_DIR = os.path.join(SRC_ROOT, "lib", "linux32")
TOGL_DIR = os.path.join(REPO_ROOT, "replacements", "togl")
COMPAT_C = os.path.join(TOGL_DIR, "glibc_finite_compat.c")

EXCL_TAGS = [
    "[$WIN32]", "[$WINDOWS]", "[$X360]", "[$OSXALL]", "[$OSX]",
    "[$WIN32||$X360]", "[$WINDOWS||$X360]", "[!$POSIX]", "[!$LINUXALL]",
    "[$DEDICATED]", "[$WIN32||$OSXALL]",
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
    "-I/usr/include/x86_64-linux-gnu",
]


def resolve_src(rel: str) -> str:
    ov = os.path.join(REPO_ROOT, "overlay", rel)
    return ov if os.path.isfile(ov) else os.path.join(SRC_ROOT, rel)


def parse_vpc_sources(vpc_rel: str, base_dir_rel: str):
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
        if rel == "public/crtmemdebug.cpp":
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
            if done % 40 == 0 or done == len(srcs):
                print(f"  progress {name}: {done}/{len(srcs)} ({len(fails)} failed)", flush=True)
    if fails:
        print(f"SUMMARY {name}: {len(fails)}/{len(srcs)} failed:", flush=True)
        for rel, _ in fails[:30]:
            print(f"  - {rel}")
        return None
    return sorted(objs)


def build_static_lib(name: str, objs: list, out_a: str):
    if os.path.exists(out_a):
        os.remove(out_a)
    subprocess.check_call(["ar", "rcs", out_a] + objs)
    print(f"Built static lib: {out_a} ({len(objs)} objs)", flush=True)
    return out_a


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # 1. Build missing static libs from source: vgui_controls, matsys_controls, videocfg
    vgui_srcs = parse_vpc_sources("vgui2/vgui_controls/vgui_controls.vpc", "vgui2/vgui_controls")
    vgui_objs = compile_batch("vgui_controls", vgui_srcs, os.path.join(OUT_DIR, "obj/vgui_controls"),
                              [
                                  f"-I{SRC_ROOT}/vgui2/vgui_controls",
                                  f"-I{SRC_ROOT}/vgui2/vgui_controls/generated_proto",
                                  f"-I{SRC_ROOT}/vgui2/include",
                                  f"-I{SRC_ROOT}/thirdparty",
                                  f"-I{SRC_ROOT}/thirdparty/protobuf-2.3.0/src",
                              ])
    if vgui_objs is None:
        sys.exit(1)
    vgui_a = build_static_lib("vgui_controls", vgui_objs, os.path.join(OUT_DIR, "libvgui_controls.a"))

    matsys_srcs = parse_vpc_sources("vgui2/matsys_controls/matsys_controls.vpc", "vgui2/matsys_controls")
    matsys_objs = compile_batch("matsys_controls", matsys_srcs, os.path.join(OUT_DIR, "obj/matsys_controls"),
                                [f"-I{SRC_ROOT}/vgui2/matsys_controls", f"-I{SRC_ROOT}/vgui2/include"])
    if matsys_objs is None:
        sys.exit(1)
    matsys_a = build_static_lib("matsys_controls", matsys_objs, os.path.join(OUT_DIR, "libmatsys_controls.a"))

    videocfg_objs = compile_batch("videocfg", ["videocfg/videocfg.cpp"], os.path.join(OUT_DIR, "obj/videocfg"),
                                  [f"-I{SRC_ROOT}/videocfg", f"-I{SRC_ROOT}/public/videocfg"])
    if videocfg_objs is None:
        sys.exit(1)

    # 2. Build engine.so TUs from engine/engine_inc.vpc
    eng_srcs = parse_vpc_sources("engine/engine_inc.vpc", "engine")
    eng_extra = [
        "-DUSE_CONVARS=1", "-DVOICE_OVER_IP=1", "-DBUMPMAP=1", "-D__USEA3D=1",
        "-D_ADD_EAX_=1", "-DENGINE_DLL=1", "-DVERSION_SAFE_STEAM_API_INTERFACES=1",
        "-DPROTECTED_THINGS_ENABLE=1", "-DDX_TO_GL_ABSTRACTION=1",
        "-DUSE_BREAKPAD_HANDLER=1", "-DBINK_VIDEO=1",
        f"-I{SRC_ROOT}/engine",
        f"-I{SRC_ROOT}/engine/audio",
        f"-I{SRC_ROOT}/engine/audio/private",
        f"-I{SRC_ROOT}/engine/audio/public",
        f"-I{SRC_ROOT}/common/xbox",
        f"-I{SRC_ROOT}/thirdparty/jpeg-8",
    ]
    eng_objs = compile_batch("engine", eng_srcs, os.path.join(OUT_DIR, "obj/engine"), eng_extra)
    if eng_objs is None:
        sys.exit(1)

    # 3. Compile glibc __*_finite compat shim for temporary 2013 static .a libs
    compat_obj = os.path.join(OUT_DIR, "obj/glibc_finite_compat.o")
    subprocess.check_call(["gcc", "-m32", "-fPIC", "-O2", "-fno-math-errno", "-c", COMPAT_C, "-o", compat_obj])

    # 4. Link engine.so
    out_so = os.path.join(OUT_DIR, "engine.so")
    print(f"=== Linking {out_so} ===", flush=True)
    link_cmd = [
        "g++", "-m32", "-shared", "-fPIC", "-mstackrealign",
        "-Wl,--allow-multiple-definition",
        "-Wl,--enable-new-dtags", "-Wl,-z,origin", "-Wl,-rpath,$ORIGIN",
        "-o", out_so,
    ] + eng_objs + videocfg_objs + [compat_obj] + [
        "-Wl,--start-group",
        matsys_a, vgui_a,
        os.path.join(LIB_DIR, "appframework.a"),
        os.path.join(LIB_DIR, "bitmap.a"),
        os.path.join(LIB_DIR, "dmxloader.a"),
        os.path.join(LIB_DIR, "mathlib.a"),
        os.path.join(LIB_DIR, "tier1.a"),
        os.path.join(LIB_DIR, "tier2.a"),
        os.path.join(LIB_DIR, "tier3.a"),
        os.path.join(LIB_DIR, "vtf.a"),
        os.path.join(LIB_DIR, "libbz2.a"),
        os.path.join(LIB32_DIR, "libcurlssl.a"),
        os.path.join(LIB32_DIR, "libssl.a"),
        os.path.join(LIB32_DIR, "libcrypto.a"),
        os.path.join(LIB32_DIR, "release", "libz.a"),
        "-Wl,--end-group",
        f"-L{CORE_DIR}", f"-L{LIB_DIR}",
        "-ltier0", "-lvstdlib", "-lsteam_api",
        "-l:libSDL2-2.0.so.0", "-lopenal", "-ljpeg", "-ldl", "-lpthread", "-lm", "-lrt",
    ]
    subprocess.check_call(link_cmd)
    print("Built:", out_so, flush=True)
    subprocess.check_call(["sha256sum", out_so])


if __name__ == "__main__":
    main()
