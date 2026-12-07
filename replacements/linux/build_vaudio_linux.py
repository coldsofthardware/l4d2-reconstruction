#!/usr/bin/env python3
"""Build source/FOSS replacements for vaudio_speex.so and vaudio_miles.so
and run an interface-level verification test on both plugins.

- vaudio_speex.so: built 100% from 2013 Valve wrapper + bundled BSD libspeex C sources
  (zero prebuilt libspeex.a).
- vaudio_miles.so: built from replacements/linux/vaudio_miles_mpg123.cpp using system
  FOSS libmpg123 (zero proprietary libmiles.so).
"""
import hashlib
import os
import subprocess
from pathlib import Path

SRC_ROOT = Path(os.environ.get("SRC_ROOT", "/var/tmp/l4d2-src"))
REPO_ROOT = Path(__file__).resolve().parents[2]
LIB_DIR = Path(os.environ.get("LIB_DIR", "/var/tmp/l4d2-linux-libs"))
CORE_DIR = Path(os.environ.get("CORE_DIR", "/var/tmp/l4d2-linux-core"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-vaudio"))

COMMON_CPP = [
    "-m32", "-mstackrealign", "-fPIC", "-O2",
    "-std=gnu++98", "-fpermissive", "-fno-strict-aliasing",
    "-fvisibility=hidden", "-fno-delete-null-pointer-checks",
    "-msse", "-msse2", "-mfpmath=sse", "-w",
    "-DLINUX=1", "-D_LINUX=1", "-DPOSIX=1", "-D_POSIX=1",
    "-DGNUC=1", "-DCOMPILER_GCC=1", "-DNO_MALLOC_OVERRIDE=1",
    "-D_DLL_EXT=.so", "-D_GLIBCXX_USE_CXX11_ABI=0",
    f"-I{SRC_ROOT}/common",
    f"-I{SRC_ROOT}/public",
    f"-I{SRC_ROOT}/public/tier0",
    f"-I{SRC_ROOT}/public/tier1",
    f"-I{SRC_ROOT}/engine",
    f"-I{SRC_ROOT}/engine/audio/public",
]

COMMON_C = [
    "-m32", "-mstackrealign", "-fPIC", "-O2",
    "-fno-strict-aliasing", "-fvisibility=hidden",
    "-msse", "-msse2", "-mfpmath=sse", "-w",
]


def verify_so(path: Path) -> None:
    sz = path.stat().st_size
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = str(CORE_DIR)
    ldd = subprocess.run(["ldd", "-r", str(path)], env=env, capture_output=True, text=True)
    bad = [l for l in (ldd.stdout + ldd.stderr).splitlines() if "undefined symbol" in l or "not found" in l]
    print(f"LINKED {path.name}: {sz} B | sha256={sha} | unresolved={len(bad)}", flush=True)
    for l in bad[:15]:
        print("  UNRES:", l, flush=True)
    if bad:
        raise RuntimeError(f"{path.name} has {len(bad)} unresolved symbols")


def build_vaudio_speex() -> Path:
    speex_dir = SRC_ROOT / "engine/voice_codecs/speex"
    libspeex_dir = speex_dir / "source/libspeex"
    obj_dir = OUT_DIR / "obj/vaudio_speex"
    obj_dir.mkdir(parents=True, exist_ok=True)

    objs: list[Path] = []
    # Compile all BSD libspeex C sources (skip standalone test harnesses)
    for cfile in sorted(libspeex_dir.glob("*.c")):
        if cfile.name.startswith("test"):
            continue
        obj = obj_dir / (cfile.stem + ".o")
        subprocess.check_call([
            "gcc", *COMMON_C, f"-I{libspeex_dir}", "-c", str(cfile), "-o", str(obj)
        ])
        objs.append(obj)

    cpp_files = [
        SRC_ROOT / "tier1/interface.cpp",
        SRC_ROOT / "engine/voice_codecs/frame_encoder/voice_codec_frame.cpp",
        speex_dir / "voiceencoder_speex.cpp",
    ]
    for cpp in cpp_files:
        obj = obj_dir / (cpp.stem + ".o")
        subprocess.check_call([
            "g++", *COMMON_CPP,
            "-DSPEEX_EXPORTS",
            f"-I{SRC_ROOT}/engine/voice_codecs/frame_encoder",
            f"-I{speex_dir}",
            f"-I{libspeex_dir}",
            "-c", str(cpp), "-o", str(obj),
        ])
        objs.append(obj)

    out_so = OUT_DIR / "vaudio_speex.so"
    subprocess.check_call([
        "g++", "-m32", "-shared", "-fPIC", "-mstackrealign",
        "-Wl,--allow-multiple-definition",
        "-Wl,--enable-new-dtags", "-Wl,-z,origin", "-Wl,-rpath,$ORIGIN",
        "-o", str(out_so),
        *[str(o) for o in objs],
        str(LIB_DIR / "tier1.a"),
        f"-L{CORE_DIR}", "-ltier0", "-lm", "-ldl",
    ])
    verify_so(out_so)
    return out_so


def build_vaudio_miles() -> Path:
    obj_dir = OUT_DIR / "obj/vaudio_miles"
    obj_dir.mkdir(parents=True, exist_ok=True)
    objs: list[Path] = []
    for cpp in [SRC_ROOT / "tier1/interface.cpp", REPO_ROOT / "replacements/linux/vaudio_miles_mpg123.cpp"]:
        obj = obj_dir / (cpp.stem + ".o")
        subprocess.check_call([
            "g++", *COMMON_CPP, "-c", str(cpp), "-o", str(obj)
        ])
        objs.append(obj)

    out_so = OUT_DIR / "vaudio_miles.so"
    subprocess.check_call([
        "g++", "-m32", "-shared", "-fPIC", "-mstackrealign",
        "-Wl,--allow-multiple-definition",
        "-Wl,--enable-new-dtags", "-Wl,-z,origin", "-Wl,-rpath,$ORIGIN",
        "-o", str(out_so),
        *[str(o) for o in objs],
        str(LIB_DIR / "tier1.a"),
        f"-L{CORE_DIR}", "-ltier0", "-lmpg123", "-lm", "-ldl",
    ])
    verify_so(out_so)
    return out_so


def run_interface_selftest() -> None:
    test_cpp = OUT_DIR / "selftest_vaudio.cpp"
    test_bin = OUT_DIR / "selftest_vaudio"
    test_cpp.write_text(r'''
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "tier1/interface.h"
#include "vaudio/ivaudio.h"
#include "ivoicecodec.h"

int main(int argc, char **argv) {
    const char *dir = argv[1];
    char p1[512], p2[512];
    snprintf(p1, sizeof(p1), "%s/vaudio_speex.so", dir);
    snprintf(p2, sizeof(p2), "%s/vaudio_miles.so", dir);

    void *h1 = dlopen(p1, RTLD_NOW);
    if (!h1) { fprintf(stderr, "dlopen speex failed: %s\n", dlerror()); return 1; }
    CreateInterfaceFn f1 = (CreateInterfaceFn)dlsym(h1, "CreateInterface");
    IVoiceCodec *vc = (IVoiceCodec *)f1("vaudio_speex", NULL);
    if (!vc || !vc->Init(5)) { fprintf(stderr, "IVoiceCodec init failed\n"); return 2; }
    int16_t pcm_in[320];
    for (int i = 0; i < 320; ++i) pcm_in[i] = (int16_t)(12000.0 * sin(2.0 * 3.14159265 * 440.0 * i / 11025.0));
    char comp[512];
    int16_t pcm_out[640];
    memset(pcm_out, 0, sizeof(pcm_out));
    int nComp = vc->Compress((const char *)pcm_in, 320, comp, sizeof(comp), false);
    int nDec = vc->Decompress(comp, nComp, (char *)pcm_out, 640);
    int64_t energy = 0;
    for (int i = 0; i < nDec; ++i) energy += (int64_t)pcm_out[i] * pcm_out[i];
    printf("SPEEX_SELFTEST: compressed=%d B, decompressed=%d samples, energy=%lld\n", nComp, nDec, (long long)energy);
    vc->Release();
    if (nComp <= 0 || nDec <= 0 || energy <= 0) return 3;

    void *h2 = dlopen(p2, RTLD_NOW);
    if (!h2) { fprintf(stderr, "dlopen miles failed: %s\n", dlerror()); return 4; }
    CreateInterfaceFn f2 = (CreateInterfaceFn)dlsym(h2, "CreateInterface");
    IVAudio *va = (IVAudio *)f2(VAUDIO_INTERFACE_VERSION, NULL);
    if (!va) { fprintf(stderr, "VAudio002 failed\n"); return 5; }
    void *eng = va->CreateMilesAudioEngine();
    va->DestroyMilesAudioEngine(eng);
    printf("MILES_SELFTEST: VAudio002=%p CreateMilesAudioEngine=%p\n", (void *)va, eng);
    return 0;
}
''')
    subprocess.check_call([
        "g++", "-m32", "-O2", "-mstackrealign",
        "-DLINUX=1", "-DPOSIX=1", "-DGNUC=1",
        f"-I{SRC_ROOT}/public", f"-I{SRC_ROOT}/public/tier0",
        f"-I{SRC_ROOT}/public/tier1", f"-I{SRC_ROOT}/engine/audio/public",
        str(test_cpp), "-o", str(test_bin), "-ldl", "-lm",
    ])
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = f"{CORE_DIR}:{OUT_DIR}"
    env["VAUDIO_TRACE"] = "1"
    subprocess.check_call([str(test_bin), str(OUT_DIR)], env=env)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    build_vaudio_speex()
    build_vaudio_miles()
    run_interface_selftest()


if __name__ == "__main__":
    main()
