#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SRC_ROOT="${1:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
OUT_DIR="${2:-/var/tmp/l4d2-linux-core}"
TARGET="${TARGET:-all}" # tier0 | vstdlib | all

mkdir -p "$OUT_DIR/obj/tier0" "$OUT_DIR/obj/vstdlib"

COMMON_CXXFLAGS=(
  -m32 -fPIC -O2 -std=gnu++98 -fpermissive -fno-strict-aliasing
  -fvisibility=hidden -msse2 -mfpmath=sse -mstackrealign
  -Wno-invalid-offsetof -Wno-write-strings -Wno-unused-local-typedefs
  -include time.h
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1
  -D_DLL_EXT=.so -D_GLIBCXX_USE_CXX11_ABI=0
  -I"$SRC_ROOT/public"
  -I"$SRC_ROOT/public/tier0"
  -I"$SRC_ROOT/public/tier1"
  -I"$SRC_ROOT/public/vstdlib"
  -I"$SRC_ROOT/common"
  -I/usr/include/SDL2
  -I/usr/include/x86_64-linux-gnu
)

resolve_src() {
  local rel="$1"
  if [ -f "$REPO_ROOT/overlay/$rel" ]; then
    echo "$REPO_ROOT/overlay/$rel"
  else
    echo "$SRC_ROOT/$rel"
  fi
}

build_tier0() {
  echo "=== Building libtier0.so ==="
  local SRCS=(
    tier0/assert_dialog.cpp
    tier0/commandline.cpp
    tier0/cpu.cpp
    tier0/cputopology.cpp
    tier0/cpu_posix.cpp
    tier0/dbg.cpp
    tier0/etwprof.cpp
    tier0/fasttimer.cpp
    tier0/logging.cpp
    tier0/mem.cpp
    tier0/mem_helpers.cpp
    tier0/memdbg.cpp
    tier0/memstd.cpp
    tier0/memvalidate.cpp
    tier0/dynfunction.cpp
    tier0/minidump.cpp
    tier0/tier0_strtools.cpp
    tier0/miniprofiler.cpp
    tier0/pch_tier0.cpp
    tier0/platform_posix.cpp
    tier0/platform_independent.cpp
    tier0/pme_posix.cpp
    tier0/progressbar.cpp
    tier0/security.cpp
    tier0/stacktools.cpp
    tier0/systeminformation.cpp
    tier0/thread.cpp
    tier0/threadtools.cpp
    tier0/tslist.cpp
    tier0/vcrmode.cpp
    tier0/vprof.cpp
  )

  local OBJS=()
  local FAIL=0
  for f in "${SRCS[@]}"; do
    local src
    src="$(resolve_src "$f")"
    local obj="$OUT_DIR/obj/tier0/${f//\//_}.o"
    if [ ! -f "$obj" ] || [ "$src" -nt "$obj" ]; then
      if g++ "${COMMON_CXXFLAGS[@]}" -DTIER0_DLL_EXPORT=1 -I"$SRC_ROOT/tier0" -c "$src" -o "$obj" 2>"$obj.err"; then
        echo "OK   $f"
      else
        echo "FAIL $f"
        head -n 35 "$obj.err"
        FAIL=$((FAIL+1))
      fi
    else
      echo "SKIP $f (up to date)"
    fi
    OBJS+=("$obj")
  done
  [ "$FAIL" -eq 0 ] || { echo "tier0 compilation failed in $FAIL file(s)."; return 1; }

  echo "Linking $OUT_DIR/libtier0.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,-soname,libtier0.so \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/libtier0.so" \
    "${OBJS[@]}" \
    -ldl -lpthread -lrt -lm
  echo "Built: $OUT_DIR/libtier0.so"
  sha256sum "$OUT_DIR/libtier0.so"
}

build_vstdlib() {
  echo "=== Building libvstdlib.so ==="
  local SRCS=(
    vstdlib/coroutine.cpp
    vstdlib/cvar.cpp
    vstdlib/jobthread.cpp
    vstdlib/keyvaluessystem.cpp
    vstdlib/random.cpp
    vstdlib/vcover.cpp
  )

  local OBJS=()
  local FAIL=0
  for f in "${SRCS[@]}"; do
    local src
    src="$(resolve_src "$f")"
    local obj="$OUT_DIR/obj/vstdlib/${f//\//_}.o"
    if [ ! -f "$obj" ] || [ "$src" -nt "$obj" ]; then
      if g++ "${COMMON_CXXFLAGS[@]}" -DVSTDLIB_DLL_EXPORT=1 -U_FORTIFY_SOURCE -fno-stack-protector -I"$SRC_ROOT/vstdlib" -c "$src" -o "$obj" 2>"$obj.err"; then
        echo "OK   $f"
      else
        echo "FAIL $f"
        head -n 35 "$obj.err"
        FAIL=$((FAIL+1))
      fi
    else
      echo "SKIP $f (up to date)"
    fi
    OBJS+=("$obj")
  done
  [ "$FAIL" -eq 0 ] || { echo "vstdlib compilation failed in $FAIL file(s)."; return 1; }

  local LIB_DIR="${LIB_DIR:-/var/tmp/l4d2-linux-libs}"
  echo "Linking $OUT_DIR/libvstdlib.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,-soname,libvstdlib.so \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/libvstdlib.so" \
    "${OBJS[@]}" \
    "$LIB_DIR/tier1.a" \
    -L"$OUT_DIR" -ltier0 -ldl -lpthread -lrt -lm
  echo "Built: $OUT_DIR/libvstdlib.so"
  sha256sum "$OUT_DIR/libvstdlib.so"
}

case "$TARGET" in
  tier0) build_tier0 ;;
  vstdlib) build_vstdlib ;;
  all) build_tier0; build_vstdlib ;;
  *) echo "Unknown TARGET=$TARGET"; exit 1 ;;
esac
