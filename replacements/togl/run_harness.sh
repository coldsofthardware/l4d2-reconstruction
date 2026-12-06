#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_ROOT="${1:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
OUT_DIR="${2:-/var/tmp/l4d2-togl-build}"

mkdir -p "$OUT_DIR"

# Compile harness against L4D2's unmodified public/togl/linuxwin/glentrypoints.h & dxabstract.h
# (only supplying D3DFORMAT enum via dxabstract_types.h from replacements/togl)
# to verify true binary ABI compatibility with existing L4D2 binaries.
g++ -m32 -O0 -g -msse2 -mfpmath=sse -ffunction-sections -fdata-sections -Wl,--gc-sections \
  -std=gnu++98 -fpermissive -Wno-invalid-offsetof -Wno-write-strings \
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1 \
  -DNO_MALLOC_OVERRIDE -D_GLIBCXX_USE_CXX11_ABI=0 \
  -I"$SRC_ROOT/public" \
  -I"$SRC_ROOT/public/tier0" \
  -I"$SRC_ROOT/public/tier1" \
  -I"$SRC_ROOT/common" \
  -I/usr/include/SDL2 \
  -I/usr/include/x86_64-linux-gnu \
  "$SCRIPT_DIR/test_togl_harness.cpp" \
  -o "$OUT_DIR/test_togl_harness" \
  -L/usr/lib/i386-linux-gnu -l:libSDL2-2.0.so.0 -ldl

echo "--- RUN 1: REPLACEMENT libtogl.so ---"
LD_LIBRARY_PATH="$SRC_ROOT/lib/public/linux32" LIBGL_ALWAYS_SOFTWARE=1 \
  xvfb-run -a "$OUT_DIR/test_togl_harness" "$OUT_DIR/libtogl.so"

echo ""
echo "--- RUN 2: REFERENCE libtogl.so ---"
LD_LIBRARY_PATH="$SRC_ROOT/lib/public/linux32" LIBGL_ALWAYS_SOFTWARE=1 \
  xvfb-run -a "$OUT_DIR/test_togl_harness" "$SRC_ROOT/lib/public/linux32/libtogl.so"
