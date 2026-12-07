#!/usr/bin/env python3
"""Build 32-bit Linux game modules (matchmaking.so, client.so, server.so)
from the 2013 L4D2 source tree against our source-built 15-binary stack.
"""
import concurrent.futures
import hashlib
import os
import re
import subprocess
import sys

SRC_ROOT = os.environ.get("SRC_ROOT", "/mnt/c/Users/Administrator/repos/left-4-dead-2")
OVERLAY_ROOT = os.environ.get("OVERLAY_ROOT", "/mnt/c/Users/Administrator/repos/l4d2-reconstruction/overlay")
REPO_ROOT = os.environ.get("REPO_ROOT", "/mnt/c/Users/Administrator/repos/l4d2-reconstruction")
CORE_DIR = os.environ.get("CORE_DIR", "/var/tmp/l4d2-linux-core")
ENG_DIR = os.environ.get("ENG_DIR", "/var/tmp/l4d2-linux-engine")
OUT_DIR = os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-game3")
JOBS = int(os.environ.get("JOBS", "8"))
TARGETS = os.environ.get("TARGETS", "matchmaking,client,server").split(",")
LIB_DIR = os.environ.get("LIB_DIR", "/var/tmp/l4d2-linux-libs")
STEAM_LIB_DIR = os.environ.get("STEAM_LIB_DIR", "/var/tmp/l4d2-linux-steam")

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(os.path.join(OUT_DIR, "obj"), exist_ok=True)
os.makedirs(os.path.join(OUT_DIR, "libs"), exist_ok=True)

COMMON_FLAGS = [
    "-m32", "-O2", "-fPIC", "-mstackrealign", "-msse", "-msse2",
    "-std=gnu++98", "-fpermissive", "-fno-exceptions", "-fno-strict-aliasing",
    "-Wno-write-strings", "-Wno-deprecated", "-Wno-narrowing",
    "-Wno-invalid-offsetof", "-Wno-unused-result", "-Wno-format-security",
    "-Wno-pointer-arith", "-Wno-multichar", "-Wno-switch",
    "-Wno-sign-compare", "-Wno-parentheses", "-Wno-reorder",
    "-Wno-unused-variable", "-Wno-unused-but-set-variable",
    "-Wno-unknown-pragmas", "-Wno-conversion-null", "-Wno-overflow",
    "-Wno-register", "-Wno-non-virtual-dtor", "-Wno-delete-non-virtual-dtor",
    "-Wno-class-memaccess", "-Wno-address", "-Wno-literal-suffix",
    "-Wno-misleading-indentation", "-Wno-format-overflow",
    "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1", "-DGNUC=1",
    "-DCOMPILER_GCC=1", "-DNO_MALLOC_OVERRIDE=1", "-DNDEBUG=1", "-DRAD_TELEMETRY_DISABLED=1",
    "-D_DLL_EXT=.so", "-DUSE_SDL=1", "-DGL_GLEXT_PROTOTYPES=1",
    "-DDX_TO_GL_ABSTRACTION=1",
    "-DVERSION_SAFE_STEAM_API_INTERFACES=1",
    "-DPROTECTED_THINGS_ENABLE=1",
    "-DVECTOR=1",
    "-DCSTRIKE_DLL=1", "-DTERROR=1", "-DTERRORANIMSTATE=1",
    "-include", "time.h",
    f"-I{SRC_ROOT}/common",
    f"-I{SRC_ROOT}/public",
    f"-I{SRC_ROOT}/public/tier0",
    f"-I{SRC_ROOT}/public/tier1",
    f"-I{SRC_ROOT}/public/tier2",
    f"-I{SRC_ROOT}/public/tier3",
    f"-I{SRC_ROOT}/public/vgui",
    f"-I{SRC_ROOT}/public/vgui_controls",
    f"-I{SRC_ROOT}/public/vstdlib",
    f"-I{SRC_ROOT}/public/mathlib",
    f"-I{SRC_ROOT}/public/materialsystem",
    f"-I{SRC_ROOT}/public/engine",
    f"-I{SRC_ROOT}/public/filesystem",
    f"-I{SRC_ROOT}/public/datacache",
    f"-I{SRC_ROOT}/public/inputsystem",
    f"-I{SRC_ROOT}/public/steam",
    f"-I{SRC_ROOT}/public/matchmaking",
    f"-I{SRC_ROOT}/public/videocfg",
    f"-I{SRC_ROOT}/public/matsys_controls",
    f"-I{SRC_ROOT}/public/responserules",
    f"-I{SRC_ROOT}/public/game/client",
    f"-I{SRC_ROOT}/public/game/server",
    f"-I{SRC_ROOT}/public/game/shared",
    f"-I{SRC_ROOT}/thirdparty/SDL2",
    "-I/usr/include/SDL2",
    "-I/usr/include/i386-linux-gnu",
]

EXCL_TAGS = [
    "[$WIN32]", "[$WINDOWS]", "[$X360]", "[$OSXALL]", "[$OSX]",
    "[$WIN32||$X360]", "[$WINDOWS||$X360]", "[$WIN32||$OSXALL]",
    "[!$POSIX]", "[!$LINUXALL]", "[$DEDICATED]", "[$PS3]", "[$DEMO]",
    "[$WIN32||$WIN64]", "[$WIN64]",
]

def resolve_src(rel):
    ov = os.path.join(OVERLAY_ROOT, rel)
    if os.path.isfile(ov):
        return ov
    return os.path.join(SRC_ROOT, rel)

def parse_vpc_recursive(vpc_rel, base_dir, macros=None):
    macros = dict(macros or {})
    macros.setdefault("GAMENAME", "left4dead2")
    macros.setdefault("GAMESUBDIR", "left4dead2")
    visited = set()
    files = []
    removed = set()

    def expand(s):
        for k, v in macros.items():
            s = s.replace("$" + k, v)
        return s

    def walk(vrel):
        vrel = os.path.normpath(vrel).replace("\\", "/")
        if vrel in visited:
            return
        visited.add(vrel)
        p = os.path.join(SRC_ROOT, vrel)
        if not os.path.isfile(p):
            return
        vdir = os.path.dirname(vrel)
        in_file_cont = False
        file_cont_remove = False
        for line in open(p, errors="replace"):
            s = line.strip()
            if not s or s.startswith("//"):
                in_file_cont = False
                continue
            if any(t in s for t in EXCL_TAGS):
                in_file_cont = s.endswith("\\")
                continue
            m = re.match(r'\$Include\s+"([^"]+)"', s, re.I)
            if m:
                in_file_cont = False
                inc = expand(m.group(1).replace("\\", "/"))
                if inc.startswith("$SRCDIR/"):
                    inc_rel = inc[len("$SRCDIR/"):]
                else:
                    inc_rel = os.path.normpath(os.path.join(vdir, inc)).replace("\\", "/")
                if not inc_rel.startswith("vpc_scripts/"):
                    walk(inc_rel)
                continue
            sl = s.lower()
            is_rem = sl.startswith("-$file") or (in_file_cont and file_cont_remove)
            is_add = ("$file" in sl and not sl.startswith("-$file")) or (in_file_cont and not file_cont_remove)
            if is_rem or is_add:
                mf = re.search(r'"([^"]+\.(?:cpp|c|cc))"', s, re.I)
                if mf:
                    raw = expand(mf.group(1).replace("\\", "/"))
                    if raw.lower().startswith("$srcdir/"):
                        rel = raw[len("$SRCDIR/"):]
                    else:
                        rel = os.path.normpath(os.path.join(base_dir, raw)).replace("\\", "/")
                    if is_rem:
                        removed.add(rel)
                    elif rel not in files:
                        files.append(rel)
                if s.endswith("\\"):
                    in_file_cont = True
                    file_cont_remove = is_rem
                else:
                    in_file_cont = False
            else:
                in_file_cont = False

    walk(vpc_rel)
    out = []
    for f in files:
        if f in removed:
            continue
        if os.path.isfile(resolve_src(f)):
            out.append(f)
    return out

def compile_one(args):
    src_rel, obj_path, flags = args
    src_abs = resolve_src(src_rel)
    if os.path.isfile(obj_path) and os.path.getmtime(obj_path) >= os.path.getmtime(src_abs):
        return (src_rel, True, "SKIP", "")
    is_c = src_abs.endswith(".c")
    compiler = "gcc" if is_c else "g++"
    c_flags = [f for f in flags if not f.startswith("-std=") and f not in (
        "-fpermissive", "-fno-exceptions", "-Wno-invalid-offsetof",
        "-Wno-reorder", "-Wno-non-virtual-dtor", "-Wno-delete-non-virtual-dtor",
        "-Wno-class-memaccess", "-Wno-conversion-null", "-Wno-literal-suffix",
        "-Wno-register", "-Wno-narrowing", "-Wno-deprecated",
    )] if is_c else flags
    cmd = [compiler] + c_flags + ["-c", src_abs, "-o", obj_path]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode == 0:
        return (src_rel, True, "OK", "")
    return (src_rel, False, "FAIL", p.stderr[:1200])

def compile_batch(label, src_list, obj_subdir, extra_flags):
    odir = os.path.join(OUT_DIR, "obj", obj_subdir)
    os.makedirs(odir, exist_ok=True)
    flags = extra_flags + COMMON_FLAGS
    tasks = []
    objs = []
    for rel in src_list:
        obj = os.path.join(odir, rel.replace("/", "_") + ".o")
        objs.append(obj)
        tasks.append((rel, obj, flags))
    ok = skip = fail = 0
    fails = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=JOBS) as ex:
        for rel, success, status, err in ex.map(compile_one, tasks):
            if success:
                if status == "SKIP":
                    skip += 1
                else:
                    ok += 1
            else:
                fail += 1
                fails.append((rel, err))
    print(f"[{label}] compiled={ok} skipped={skip} failed={fail} total={len(tasks)}", flush=True)
    for rel, err in fails[:15]:
        print(f"--- FAIL {rel} ---\n{err}", flush=True)
    if fail:
        raise RuntimeError(f"{label}: {fail} compilation failures")
    return objs

def build_static_lib(name, src_list, extra_flags):
    objs = compile_batch(name, src_list, f"lib_{name}", extra_flags)
    ar_path = os.path.join(OUT_DIR, "libs", f"{name}.a")
    subprocess.run(["ar", "rcs", ar_path] + objs, check=True)
    return ar_path

def compile_compat():
    compat_src = os.path.join(REPO_ROOT, "replacements/togl/glibc_finite_compat.c")
    compat_obj = os.path.join(OUT_DIR, "obj", "glibc_finite_compat.o")
    if not os.path.isfile(compat_obj) or os.path.getmtime(compat_obj) < os.path.getmtime(compat_src):
        subprocess.run(["gcc", "-m32", "-O2", "-fPIC", "-c", compat_src, "-o", compat_obj], check=True)
    return compat_obj

def link_so(name, objs, libs, sys_libs, extra_ld=None):
    out_so = os.path.join(OUT_DIR, f"{name}.so")
    compat_obj = compile_compat()
    cmd = [
        "g++", "-m32", "-shared", "-mstackrealign",
        "-Wl,-soname," + name + ".so",
        "-Wl,--allow-multiple-definition",
        "-Wl,--start-group",
    ] + objs + [compat_obj] + libs + [
        "-Wl,--end-group",
        f"-L{CORE_DIR}", f"-L{STEAM_LIB_DIR}",
        "-Wl,-rpath,$ORIGIN",
        "-ltier0", "-lvstdlib",
    ] + sys_libs + (extra_ld or []) + ["-lpthread", "-ldl", "-lm", "-o", out_so]
    print(f"Linking {out_so} ...", flush=True)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        print(p.stderr[:3000], flush=True)
        raise RuntimeError(f"link failed for {name}.so")
    sz = os.path.getsize(out_so)
    h = hashlib.sha256(open(out_so, "rb").read()).hexdigest()
    ldd_env = dict(os.environ)
    ldd_env["LD_LIBRARY_PATH"] = f"{CORE_DIR}:{STEAM_LIB_DIR}"
    ldd = subprocess.run(["ldd", "-r", out_so], env=ldd_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    undef = [l for l in (ldd.stdout + "\n" + ldd.stderr).splitlines() if "undefined" in l or "not found" in l]
    print(f"BUILT {name}.so: {sz} B, sha256={h}, unresolved={len(undef)}", flush=True)
    for u in undef[:20]:
        print("  UNDEF:", u, flush=True)
    return out_so

def build_matchmaking():
    mm_base_srcs = parse_vpc_recursive("matchmaking/matchmaking_base.vpc", "matchmaking")
    mm_l4d2_srcs = parse_vpc_recursive("matchmaking/matchmaking_left4dead2.vpc", "matchmaking")
    mm_flags = [
        "-DMATCHMAKING_DLL=1",
        "-DNO_STRING_T=1",
        f"-I{SRC_ROOT}/matchmaking",
        f"-I{SRC_ROOT}/matchmaking/left4dead2",
        f"-I{SRC_ROOT}/game/shared",
        f"-I{SRC_ROOT}/gcsdk/steamextra",
        f"-I{SRC_ROOT}/common/xlast_left4dead2",
    ]
    mm_base_a = build_static_lib("matchmakingbase", mm_base_srcs, mm_flags)
    objs = compile_batch("matchmaking", mm_l4d2_srcs, "matchmaking", mm_flags)
    libs = [
        mm_base_a,
        f"{LIB_DIR}/gcsdk.a",
        f"{LIB_DIR}/tier1.a",
        f"{LIB_DIR}/tier2.a",
        f"{LIB_DIR}/tier3.a",
        f"{LIB_DIR}/mathlib.a",
    ]
    link_so("matchmaking", objs, libs, ["-lsteam_api"])

def build_client():
    raytrace_srcs = parse_vpc_recursive("raytrace/raytrace.vpc", "raytrace")
    raytrace_a = build_static_lib("raytrace", raytrace_srcs, [f"-I{SRC_ROOT}/raytrace", f"-I{SRC_ROOT}/utils/common"])
    videocfg_a = build_static_lib("videocfg", ["videocfg/videocfg.cpp"], [f"-I{SRC_ROOT}/videocfg"])
    client_srcs = parse_vpc_recursive("game/client/client_left4dead2.vpc", "game/client")
    # Exclude CEF/chrome HTML window files if any pull missing CEF headers
    client_flags = [
        "-DCLIENT_DLL=1",
        "-DNO_STRING_T=1",
        "-DBINK_VIDEO=1",
        f"-I{SRC_ROOT}/game/client",
        f"-I{SRC_ROOT}/game/shared",
        f"-I{SRC_ROOT}/game/client/game_controls",
        f"-I{SRC_ROOT}/game/client/terror",
        f"-I{SRC_ROOT}/game/client/terror/vgui",
        f"-I{SRC_ROOT}/game/shared/terror",
        f"-I{SRC_ROOT}/game/client/cstrike",
        f"-I{SRC_ROOT}/game/client/cstrike/vgui",
        f"-I{SRC_ROOT}/game/shared/cstrike",
        f"-I{SRC_ROOT}/game/shared/cstrike/control",
        f"-I{SRC_ROOT}/common/xlast_left4dead2",
        f"-I{SRC_ROOT}/thirdparty",
    ]
    objs = compile_batch("client", client_srcs, "client", client_flags)
    libs = [
        raytrace_a,
        videocfg_a,
        f"{ENG_DIR}/libvgui_controls.a",
        f"{ENG_DIR}/libmatsys_controls.a",
        f"{LIB_DIR}/bitmap.a",
        f"{LIB_DIR}/bonesetup.a",
        f"{LIB_DIR}/choreoobjects.a",
        f"{LIB_DIR}/dmxloader.a",
        f"{LIB_DIR}/mathlib.a",
        f"{LIB_DIR}/particles.a",
        f"{LIB_DIR}/tier1.a",
        f"{LIB_DIR}/tier2.a",
        f"{LIB_DIR}/tier3.a",
        f"{LIB_DIR}/vtf.a",
    ]
    link_so("client", objs, libs, ["-lsteam_api", "-l:libSDL2-2.0.so.0"])

def build_server():
    resp_srcs = parse_vpc_recursive("responselib/responselib.vpc", "responselib")
    resp_a = build_static_lib("responselib", resp_srcs, [f"-I{SRC_ROOT}/responselib"])
    server_srcs = parse_vpc_recursive("game/server/server_left4dead2.vpc", "game/server")
    server_flags = [
        "-DGAME_DLL=1",
        "-DBOTS=1",
        f"-I{OVERLAY_ROOT}/game/server",
        f"-I{SRC_ROOT}/game/server",
        f"-I{SRC_ROOT}/game/shared",
        f"-I{SRC_ROOT}/utils/common",
        f"-I{SRC_ROOT}/game/server/nextbot",
        f"-I{SRC_ROOT}/game/server/nextbot/player",
        f"-I{SRC_ROOT}/game/server/nextbot/path",
        f"-I{OVERLAY_ROOT}/game/server/terror",
        f"-I{SRC_ROOT}/game/server/terror",
        f"-I{SRC_ROOT}/game/shared/terror",
        f"-I{SRC_ROOT}/game/shared/cstrike/control",
        f"-I{SRC_ROOT}/game/shared/cstrike",
        f"-I{SRC_ROOT}/game/server/cstrike",
        f"-I{SRC_ROOT}/game/server/cstrike/bot",
        f"-I{SRC_ROOT}/game/server/cstrike/bot/states",
        f"-I{SRC_ROOT}/game/shared/cstrike/bot",
        f"-I{SRC_ROOT}/game/server/cstrike/hostage",
        f"-I{SRC_ROOT}/game/server/cstrike/control",
        f"-I{SRC_ROOT}/game/server/Release_left4dead2",
        f"-I{SRC_ROOT}/common/xlast_left4dead2",
    ]
    objs = compile_batch("server", server_srcs, "server", server_flags)
    libs = [
        resp_a,
        f"{ENG_DIR}/libvgui_controls.a",
        f"{LIB_DIR}/bitmap.a",
        f"{LIB_DIR}/bonesetup.a",
        f"{LIB_DIR}/choreoobjects.a",
        f"{LIB_DIR}/dmxloader.a",
        f"{LIB_DIR}/mathlib.a",
        f"{LIB_DIR}/particles_server.a",
        f"{LIB_DIR}/tier1.a",
        f"{LIB_DIR}/tier2.a",
        f"{LIB_DIR}/tier3.a",
    ]
    link_so("server", objs, libs, ["-lsteam_api"])

def main():
    for t in TARGETS:
        t = t.strip()
        if t == "matchmaking":
            build_matchmaking()
        elif t == "client":
            build_client()
        elif t == "server":
            build_server()
        else:
            raise ValueError(f"Unknown target: {t}")

if __name__ == "__main__":
    main()
