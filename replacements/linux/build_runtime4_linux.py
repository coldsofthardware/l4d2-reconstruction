#!/usr/bin/env python3
"""Build the 4 remaining active Linux client-runtime modules from 2013 source:
  datacache.so, scenefilecache.so, vscript.so, vphysics.so (including IVP/Havana).

Links exclusively against source-built static libs (/var/tmp/l4d2-linux-libs)
and source-built libtier0.so / libvstdlib.so (/var/tmp/l4d2-linux-core).
"""
import hashlib
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SRC_ROOT = Path(os.environ.get("SRC_ROOT", "/var/tmp/l4d2-src"))
REPO_ROOT = Path(__file__).resolve().parents[2]
OVERLAY_ROOT = REPO_ROOT / "overlay"
LIB_DIR = Path(os.environ.get("LIB_DIR", "/var/tmp/l4d2-linux-libs"))
CORE_DIR = Path(os.environ.get("CORE_DIR", "/var/tmp/l4d2-linux-core"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-runtime4"))
JOBS = int(os.environ.get("JOBS", "8"))

EXCL_TAGS = [
    "[$WIN32]", "[$WINDOWS]", "[$X360]", "[$OSXALL]", "[$OSX]",
    "[$WIN32||$X360]", "[$WINDOWS||$X360]", "[!$POSIX]", "[!$LINUXALL]",
    "[$DEDICATED]", "[$WIN32||$OSXALL]", "[$PS3]",
]

COMMON_FLAGS = [
    "-m32", "-mstackrealign", "-fPIC", "-O2",
    "-std=gnu++98", "-fpermissive", "-fno-strict-aliasing",
    "-fvisibility=hidden", "-fno-delete-null-pointer-checks",
    "-msse", "-msse2", "-mfpmath=sse", "-w",
    "-include", "time.h",
    "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1",
    "-DGNUC=1", "-DCOMPILER_GCC=1", "-DNO_MALLOC_OVERRIDE=1",
    "-D_DLL_EXT=.so", "-D_GLIBCXX_USE_CXX11_ABI=0", "-DUSE_SDL=1",
    "-D_FILE_OFFSET_BITS=64",
    f"-I{OVERLAY_ROOT}/public",
    f"-I{REPO_ROOT}/replacements/togl/public",
    f"-I{SRC_ROOT}/common",
    f"-I{SRC_ROOT}/public",
    f"-I{SRC_ROOT}/public/tier0",
    f"-I{SRC_ROOT}/public/tier1",
    f"-I{SRC_ROOT}/public/tier2",
    f"-I{SRC_ROOT}/public/tier3",
    f"-I{SRC_ROOT}/public/mathlib",
    f"-I{SRC_ROOT}/public/vstdlib",
    "-I/usr/include/SDL2",
    "-I/usr/include/x86_64-linux-gnu",
]


def resolve_src(rel: str) -> Path | None:
    ov = OVERLAY_ROOT / rel
    if ov.is_file():
        return ov
    p = SRC_ROOT / rel
    if p.is_file():
        return p
    parent = p.parent
    if parent.is_dir():
        low = p.name.lower()
        for child in parent.iterdir():
            if child.name.lower() == low and child.is_file():
                return child
    return None


def parse_vpc(vpc_rel: str, base_dir_rel: str, skip_files=()) -> list[str]:
    txt = (SRC_ROOT / vpc_rel).read_text(errors="replace")
    seen: list[str] = []
    skip_low = {s.lower() for s in skip_files}
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("//") or s.startswith("-$File"):
            continue
        m = re.search(r'"([^"]+\.(?:cpp|c|cc|cxx))"(.*)$', s, re.I)
        if not m:
            continue
        f, rest = m.group(1), m.group(2)
        if any(t in rest for t in EXCL_TAGS):
            continue
        norm = f.replace("\\", "/").replace("$SRCDIR/", "")
        if f.startswith("$SRCDIR"):
            rel = norm
        else:
            rel = os.path.normpath(os.path.join(base_dir_rel, norm)).replace("\\", "/")
        if rel.lower() in skip_low or rel.lower().endswith("crtmemdebug.cpp") or rel.lower().endswith("memoverride.cpp"):
            continue
        if rel not in seen and resolve_src(rel) is not None:
            seen.append(rel)
    return seen


def compile_one(rel: str, obj_dir: Path, extra_flags: list[str]) -> tuple[str, Path, bool, str]:
    src = resolve_src(rel)
    assert src is not None
    obj = obj_dir / (rel.replace("/", "_") + ".o")
    obj.parent.mkdir(parents=True, exist_ok=True)
    if obj.is_file() and obj.stat().st_mtime >= src.stat().st_mtime:
        return rel, obj, True, ""
    is_c = src.suffix.lower() == ".c"
    compiler = "gcc" if is_c else "g++"
    flags = [f for f in COMMON_FLAGS if not (is_c and f in ("-std=gnu++98", "-fpermissive"))]
    cmd = [compiler, *flags, *extra_flags, "-c", str(src), "-o", str(obj)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        err = "\n".join((r.stderr or r.stdout).splitlines()[:25])
        return rel, obj, False, err
    return rel, obj, True, ""


def compile_batch(name: str, srcs: list[str], obj_dir: Path, extra_flags: list[str]) -> list[Path]:
    objs: list[Path] = []
    fails = []
    with ThreadPoolExecutor(max_workers=JOBS) as ex:
        futs = [ex.submit(compile_one, r, obj_dir, extra_flags) for r in srcs]
        for fut in as_completed(futs):
            rel, obj, ok, err = fut.result()
            if ok:
                objs.append(obj)
            else:
                fails.append((rel, err))
                print(f"FAIL [{name}] {rel}\n{err}\n", flush=True)
    if fails:
        raise RuntimeError(f"{name}: {len(fails)}/{len(srcs)} failed")
    print(f"  OK {name}: {len(objs)}/{len(srcs)} compiled", flush=True)
    return sorted(objs)


def link_so(name: str, objs: list[Path], archives: list[Path], dyn_libs: list[str]) -> None:
    out_so = OUT_DIR / f"{name}.so"
    cmd = [
        "g++", "-m32", "-shared", "-fPIC", "-mstackrealign",
        "-Wl,--allow-multiple-definition",
        "-Wl,--enable-new-dtags", "-Wl,-z,origin", "-Wl,-rpath,$ORIGIN",
        "-o", str(out_so),
        *[str(o) for o in objs],
        "-Wl,--start-group",
        *[str(a) for a in archives],
        "-Wl,--end-group",
        f"-L{CORE_DIR}",
        "-ltier0", "-lvstdlib",
        *dyn_libs,
        "-ldl", "-lpthread", "-lm", "-lrt",
    ]
    subprocess.check_call(cmd)
    sz = out_so.stat().st_size
    sha = hashlib.sha256(out_so.read_bytes()).hexdigest()
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = str(CORE_DIR)
    ldd = subprocess.run(["ldd", "-r", str(out_so)], env=env, capture_output=True, text=True)
    bad = [l for l in (ldd.stdout + ldd.stderr).splitlines() if "undefined symbol" in l or "not found" in l]
    print(f"LINKED {name}.so: {sz} B | sha256={sha} | unresolved={len(bad)}", flush=True)
    for l in bad[:15]:
        print("  UNRES:", l, flush=True)
    if bad:
        raise RuntimeError(f"{name}.so has {len(bad)} unresolved symbols")


def build_datacache():
    srcs = parse_vpc("datacache/datacache.vpc", "datacache")
    objs = compile_batch("datacache", srcs, OUT_DIR / "obj/datacache", [
        "-DMDLCACHE_DLL_EXPORT", f"-I{SRC_ROOT}/datacache",
    ])
    link_so("datacache", objs, [LIB_DIR / "tier1.a", LIB_DIR / "tier2.a", LIB_DIR / "tier3.a", LIB_DIR / "mathlib.a", LIB_DIR / "bonesetup.a"], [])


def build_scenefilecache():
    srcs = parse_vpc("scenefilecache/scenefilecache.vpc", "scenefilecache")
    objs = compile_batch("scenefilecache", srcs, OUT_DIR / "obj/scenefilecache", [
        f"-I{SRC_ROOT}/scenefilecache", f"-I{SRC_ROOT}/game/shared",
    ])
    link_so("scenefilecache", objs, [LIB_DIR / "tier1.a", LIB_DIR / "tier2.a"], [])


def build_vscript():
    srcs = parse_vpc("vscript/vscript.vpc", "vscript", skip_files=["vscript/languages/squirrel3/squirrel/sqmem.cpp"])
    # Include sqmem.cpp if present in VPC; keep all squirrel3 sources
    srcs = parse_vpc("vscript/vscript.vpc", "vscript")
    objs = compile_batch("vscript", srcs, OUT_DIR / "obj/vscript", [
        "-DVSCRIPT_DLL_EXPORT",
        f"-I{SRC_ROOT}/vscript",
        f"-I{SRC_ROOT}/vscript/languages/squirrel3/include",
        f"-I{SRC_ROOT}/vscript/languages/squirrel3/sqplus",
        f"-I{SRC_ROOT}/vscript/languages/squirrel3/squirrel",
        f"-I{SRC_ROOT}/vscript/languages/squirrel3/sqstdlib",
    ])
    link_so("vscript", objs, [LIB_DIR / "tier1.a", LIB_DIR / "tier2.a", LIB_DIR / "mathlib.a"], [])


def build_vphysics():
    ivp_inc = [
        f"-I{OVERLAY_ROOT}/ivp/ivp_utility",
        f"-I{SRC_ROOT}/vphysics",
        f"-I{SRC_ROOT}/ivp/ivp_intern",
        f"-I{SRC_ROOT}/ivp/ivp_collision",
        f"-I{SRC_ROOT}/ivp/ivp_physics",
        f"-I{SRC_ROOT}/ivp/ivp_surface_manager",
        f"-I{SRC_ROOT}/ivp/ivp_utility",
        f"-I{SRC_ROOT}/ivp/ivp_controller",
        f"-I{SRC_ROOT}/ivp/ivp_compact_builder",
        f"-I{SRC_ROOT}/ivp/havana",
        f"-I{SRC_ROOT}/ivp/havana/havok",
        "-DVPHYSICS_EXPORTS", "-DHAVANA_CONSTRAINTS", "-DHAVOK_MOPP",
        "-DNDEBUG", "-DIVP_NO_DOUBLE", "-D_IVP_VERSION_20",
    ]
    ivp_vpcs = [
        ("hk_base", "ivp/havana/havok/hk_base/hk_base.vpc", "ivp/havana/havok/hk_base"),
        ("hk_math", "ivp/havana/havok/hk_math/hk_math.vpc", "ivp/havana/havok/hk_math"),
        ("havana_constraints", "ivp/havana/havana_constraints.vpc", "ivp/havana"),
        ("ivp_compactbuilder", "ivp/ivp_compact_builder/ivp_compactbuilder.vpc", "ivp/ivp_compact_builder"),
        ("ivp_physics", "ivp/ivp_physics/ivp_physics.vpc", "ivp/ivp_physics"),
    ]
    all_objs: list[Path] = []
    for sub, vpc, base in ivp_vpcs:
        srcs = parse_vpc(vpc, base)
        if sub == "ivp_physics" and "ivp/ivp_controller/ivp_controller_airboat.cpp" not in srcs:
            srcs.append("ivp/ivp_controller/ivp_controller_airboat.cpp")
        all_objs.extend(compile_batch(sub, srcs, OUT_DIR / f"obj/{sub}", ivp_inc))
    vp_srcs = parse_vpc("vphysics/vphysics.vpc", "vphysics")
    all_objs.extend(compile_batch("vphysics", vp_srcs, OUT_DIR / "obj/vphysics", ivp_inc))
    link_so("vphysics", all_objs, [LIB_DIR / "tier1.a", LIB_DIR / "tier2.a", LIB_DIR / "mathlib.a"], [])


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    builders = [
        ("datacache", build_datacache),
        ("scenefilecache", build_scenefilecache),
        ("vscript", build_vscript),
        ("vphysics", build_vphysics),
    ]
    for name, fn in builders:
        if only and name not in only:
            continue
        print(f"=== Building {name}.so ===", flush=True)
        fn()


if __name__ == "__main__":
    main()
