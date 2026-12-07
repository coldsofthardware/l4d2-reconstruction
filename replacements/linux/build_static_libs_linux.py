#!/usr/bin/env python3
"""Build all source-present 32-bit Linux Valve static archives (.a) from the 2013 L4D2 tree.

Outputs reproducible static archives into OUT_DIR (default /var/tmp/l4d2-linux-libs):
  tier1.a, tier2.a, tier3.a, mathlib.a, appframework.a, bitmap.a, dmxloader.a,
  vtf.a, vpklib.a, shaderlib.a, bonesetup.a, choreoobjects.a, particles.a,
  particles_server.a, gcsdk.a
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
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-libs"))
JOBS = int(os.environ.get("JOBS", "8"))

BASE_FLAGS = [
    "-m32", "-mstackrealign", "-fPIC", "-O2",
    "-fvisibility=hidden", "-fno-delete-null-pointer-checks",
    "-fno-strict-aliasing", "-msse", "-msse2",
    "-fpermissive", "-w",
    "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1",
    "-DGNUC=1", "-DCOMPILER_GCC=1", "-DNO_MALLOC_OVERRIDE=1",
    "-D_DLL_EXT=.so", "-D_GLIBCXX_USE_CXX11_ABI=0",
    "-DLEFT4DEAD=1", "-DTERROR=1", "-DINFECTED=1",
    "-DUSE_SDL=1", "-DDX_TO_GL_ABSTRACTION=1", "-DGL_GLEXT_PROTOTYPES=1",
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
    f"-I{SRC_ROOT}/public/vgui_controls",
    f"-I{SRC_ROOT}/public/steam",
    "-I/usr/include/i386-linux-gnu",
    "-I/usr/include/x86_64-linux-gnu",
    "-I/usr/include/SDL2",
]


def resolve_src(rel: str) -> Path:
    ov = OVERLAY_ROOT / rel
    if ov.exists():
        return ov
    p = SRC_ROOT / rel
    if p.exists():
        return p
    # Case-insensitive fallback within parent dir
    parent = p.parent
    if parent.exists():
        low = p.name.lower()
        for child in parent.iterdir():
            if child.name.lower() == low:
                return child
    raise FileNotFoundError(f"Source not found: {rel}")


def compile_one(src_path: Path, obj_path: Path, extra_flags: list[str]) -> tuple[bool, str, str]:
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    if obj_path.exists() and obj_path.stat().st_mtime >= src_path.stat().st_mtime:
        return True, "skip", ""
    is_c = src_path.suffix.lower() == ".c"
    compiler = "gcc" if is_c else "g++"
    std_flag = [] if is_c else ["-std=gnu++11"]
    cmd = [compiler, *std_flag, *BASE_FLAGS, *extra_flags, "-c", str(src_path), "-o", str(obj_path)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return False, "fail", f"--- FAIL {src_path} ---\n{(r.stderr or r.stdout)[:1200]}"
    return True, "ok", ""


def build_archive(name: str, rel_srcs: list[str], extra_flags: list[str]) -> tuple[str, bool, str]:
    obj_dir = OUT_DIR / "obj" / name
    objs: list[Path] = []
    tasks = []
    for rel in rel_srcs:
        sp = resolve_src(rel)
        op = obj_dir / (sp.stem + ".o")
        objs.append(op)
        tasks.append((sp, op))

    compiled = skipped = failed = 0
    errors = []
    with ThreadPoolExecutor(max_workers=JOBS) as ex:
        futs = [ex.submit(compile_one, sp, op, extra_flags) for sp, op in tasks]
        for fut in as_completed(futs):
            ok, status, err = fut.result()
            if not ok:
                failed += 1
                errors.append(err)
            elif status == "skip":
                skipped += 1
            else:
                compiled += 1

    if failed:
        return name, False, f"[{name}] compiled={compiled} skipped={skipped} failed={failed}\n" + "\n".join(errors[:3])

    ar_path = OUT_DIR / f"{name}.a"
    ar_path.unlink(missing_ok=True)
    r = subprocess.run(["ar", "rcs", str(ar_path), *[str(o) for o in objs]], capture_output=True, text=True)
    if r.returncode != 0:
        return name, False, f"[{name}] ar failed: {r.stderr}"
    h = hashlib.sha256(ar_path.read_bytes()).hexdigest()
    sz = ar_path.stat().st_size
    return name, True, f"BUILT {name}.a: {sz} B, objs={len(objs)}, sha256={h} (compiled={compiled} skipped={skipped})"


LIBS: list[tuple[str, list[str], list[str]]] = [
    ("tier1", [
        "tier1/bitbuf.cpp", "tier1/byteswap.cpp", "tier1/characterset.cpp",
        "tier1/checksum_crc.cpp", "tier1/checksum_md5.cpp", "tier1/circularbuffer.cpp",
        "tier1/commandbuffer.cpp", "tier1/convar.cpp", "tier1/datamanager.cpp",
        "tier1/diff.cpp", "tier1/exprevaluator.cpp", "tier1/generichash.cpp",
        "tier1/interface.cpp", "tier1/KeyValues.cpp", "tier1/lzmadecoder.cpp",
        "tier1/lzss.cpp", "tier1/mempool.cpp", "tier1/memstack.cpp",
        "tier1/miniprofiler_hash.cpp", "tier1/netadr.cpp", "tier1/newbitbuf.cpp",
        "tier1/pathmatch.cpp", "tier1/processor_detect_linux.cpp",
        "tier1/rangecheckedvar.cpp", "tier1/splitstring.cpp", "tier1/stringpool.cpp",
        "tier1/strtools.cpp", "tier1/tier1.cpp", "tier1/tier1_logging.cpp",
        "tier1/timeutils.cpp", "tier1/uniqueid.cpp", "tier1/utlbuffer.cpp",
        "tier1/utlbufferutil.cpp", "tier1/utlsoacontainer.cpp", "tier1/utlstring.cpp",
        "tier1/utlsymbol.cpp",
    ], [f"-I{SRC_ROOT}/tier1"]),
    ("tier2", [
        "public/map_utils.cpp", "public/materialsystem/MaterialSystemUtil.cpp",
        "tier2/beamsegdraw.cpp", "tier2/camerautils.cpp", "tier2/defaultfilesystem.cpp",
        "tier2/fileutils.cpp", "tier2/keybindings.cpp", "tier2/meshutils.cpp",
        "tier2/p4helpers.cpp", "tier2/renderutils.cpp", "tier2/resourceprecacher.cpp",
        "tier2/riff.cpp", "tier2/socketcreator.cpp", "tier2/soundutils.cpp",
        "tier2/tier2.cpp", "tier2/tier2_logging.cpp", "tier2/tokenreader.cpp",
        "tier2/util_init.cpp", "tier2/utlstreambuffer.cpp", "tier2/vconfig.cpp",
    ], [f"-I{SRC_ROOT}/tier2"]),
    ("tier3", [
        "tier3/choreoutils.cpp", "tier3/mdlutils.cpp", "tier3/scenetokenprocessor.cpp",
        "tier3/studiohdrstub.cpp", "tier3/tier3.cpp",
    ], [f"-I{SRC_ROOT}/tier3"]),
    ("mathlib", [
        "mathlib/almostequal.cpp", "mathlib/anorms.cpp", "mathlib/box_buoyancy.cpp",
        "mathlib/bumpvects.cpp", "mathlib/cholesky.cpp", "mathlib/color_conversion.cpp",
        "mathlib/eigen.cpp", "mathlib/expressioncalculator.cpp", "mathlib/halton.cpp",
        "mathlib/IceKey.cpp", "mathlib/imagequant.cpp", "mathlib/lightdesc.cpp",
        "mathlib/mathlib_base.cpp", "mathlib/planefit.cpp", "mathlib/polygon.cpp",
        "mathlib/polyhedron.cpp", "mathlib/powsse.cpp", "mathlib/quantize.cpp",
        "mathlib/randsse.cpp", "mathlib/simdvectormatrix.cpp", "mathlib/simplex.cpp",
        "mathlib/sparse_convolution_noise.cpp", "mathlib/spherical.cpp",
        "mathlib/sse.cpp", "mathlib/sseconst.cpp", "mathlib/ssenoise.cpp",
        "mathlib/vmatrix.cpp",
    ], [f"-I{SRC_ROOT}/mathlib"]),
    ("appframework", [
        "public/filesystem_init.cpp", "appframework/AppSystemGroup.cpp",
        "appframework/posixapp.cpp", "appframework/sdlmgr.cpp",
    ], [f"-I{SRC_ROOT}/appframework"]),
    ("bitmap", [
        "bitmap/colorconversion.cpp", "bitmap/float_bm.cpp", "bitmap/float_bm2.cpp",
        "bitmap/float_bm3.cpp", "bitmap/float_bm_bilateral_filter.cpp",
        "bitmap/float_cube.cpp", "bitmap/imagebyteswap.cpp", "bitmap/imageformat.cpp",
        "bitmap/psd.cpp", "bitmap/psheet.cpp", "bitmap/resample.cpp",
        "bitmap/tgaloader.cpp", "bitmap/tgawriter.cpp",
    ], [f"-I{SRC_ROOT}/bitmap"]),
    ("dmxloader", [
        "dmxloader/dmxattribute.cpp", "dmxloader/dmxelement.cpp",
        "dmxloader/dmxloader.cpp", "dmxloader/dmxloadertext.cpp",
        "dmxloader/dmxserializationdictionary.cpp",
    ], [f"-I{SRC_ROOT}/dmxloader"]),
    ("vtf", [
        "vtf/convert_x360.cpp", "vtf/vtf.cpp",
    ], [f"-I{SRC_ROOT}/vtf"]),
    ("vpklib", [
        "vpklib/packedstore.cpp",
    ], [f"-I{SRC_ROOT}/vpklib"]),
    ("shaderlib", [
        "materialsystem/shaderlib/BaseShader.cpp",
        "materialsystem/shaderlib/ShaderDLL.cpp",
        "materialsystem/shaderlib/shaderlib_cvar.cpp",
    ], [f"-I{SRC_ROOT}/materialsystem", f"-I{SRC_ROOT}/materialsystem/shaderlib"]),
    ("bonesetup", [
        "bonesetup/bone_decode.cpp", "bonesetup/bone_ik.cpp",
        "bonesetup/bone_setup.cpp", "bonesetup/bone_utils.cpp",
    ], [f"-I{SRC_ROOT}/bonesetup"]),
    ("choreoobjects", [
        "game/shared/choreoactor.cpp", "game/shared/choreochannel.cpp",
        "game/shared/choreoevent.cpp", "game/shared/choreoscene.cpp",
        "game/shared/sceneimage.cpp",
    ], [f"-I{SRC_ROOT}/game/shared", f"-I{SRC_ROOT}/utils/common", f"-I{SRC_ROOT}/choreoobjects"]),
    ("particles", [
        "particles/addbuiltin_ops.cpp", "particles/builtin_constraints.cpp",
        "particles/builtin_initializers.cpp", "particles/builtin_particle_emitters.cpp",
        "particles/builtin_particle_forces.cpp", "particles/builtin_particle_ops.cpp",
        "particles/builtin_particle_render_ops.cpp", "particles/particles.cpp",
        "particles/particle_sort.cpp",
    ], [f"-I{SRC_ROOT}/particles"]),
    ("particles_server", [
        "particles/addbuiltin_ops.cpp", "particles/builtin_constraints.cpp",
        "particles/builtin_initializers.cpp", "particles/builtin_particle_emitters.cpp",
        "particles/builtin_particle_forces.cpp", "particles/builtin_particle_ops.cpp",
        "particles/builtin_particle_render_ops.cpp", "particles/particles.cpp",
        "particles/particle_sort.cpp",
    ], [f"-I{SRC_ROOT}/particles", "-DPARTICLES_SERVER=1"]),
    ("gcsdk", [
        "gcsdk/gcbase.cpp", "gcsdk/gcclient.cpp", "gcsdk/gcconstants.cpp",
        "gcsdk/gchost.cpp", "gcsdk/gclogger.cpp", "gcsdk/gcmsg.cpp",
        "gcsdk/gcsession.cpp", "gcsdk/gcsqlquery.cpp", "gcsdk/job.cpp",
        "gcsdk/jobmgr.cpp", "gcsdk/jobtime.cpp", "gcsdk/messagelist.cpp",
        "gcsdk/netpacket.cpp", "gcsdk/netpacketpool.cpp",
        "gcsdk/schemasharedobject.cpp", "gcsdk/sharedobject.cpp",
        "gcsdk/sharedobjectcache.cpp", "gcsdk/stdafx.cpp",
        "gcsdk/string_misc.cpp",
        "gcsdk/steamextra/tier1/tsmempool.cpp", "gcsdk/steamextra/tier1/tsmultimempool.cpp",
        "gcsdk/steamextra/misc.cpp",
        "gcsdk/sqlaccess/columnset.cpp", "gcsdk/sqlaccess/record.cpp",
        "gcsdk/sqlaccess/recordinfo.cpp", "gcsdk/sqlaccess/schema.cpp",
        "gcsdk/sqlaccess/schemafull.cpp", "gcsdk/sqlaccess/schemaupdate.cpp",
        "gcsdk/sqlaccess/sqlaccess.cpp", "gcsdk/sqlaccess/sqlrecord.cpp",
        "gcsdk/sqlaccess/sqlutil.cpp",
    ], [
        f"-I{SRC_ROOT}/gcsdk", f"-I{SRC_ROOT}/gcsdk/sqlaccess",
        f"-I{SRC_ROOT}/gcsdk/steamextra", f"-I{SRC_ROOT}/public/gcsdk",
    ]),
]


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    failures = 0
    for name, srcs, flags in LIBS:
        if only and name not in only:
            continue
        _, ok, msg = build_archive(name, srcs, flags)
        print(msg, flush=True)
        if not ok:
            failures += 1
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
