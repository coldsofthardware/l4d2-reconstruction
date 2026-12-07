#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SRC_ROOT="${1:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
TOGL_DIR="${2:-/var/tmp/l4d2-togl-build}"
OUT_DIR="${3:-/var/tmp/l4d2-linux-consumers}"
TOGL_ABI="${TOGL_ABI:-2013}"

mkdir -p "$OUT_DIR/obj/launcher" "$OUT_DIR/obj/shaderapidx9"

EXTRA_DEFS=()
if [ "$TOGL_ABI" = "retail" ]; then
  EXTRA_DEFS+=(-DTOGL_RETAIL_CDECL=1)
fi

COMMON_CXXFLAGS=(
  -m32 -fPIC -O2 -std=gnu++98 -fpermissive -fno-strict-aliasing
  -fvisibility=hidden -msse2 -mfpmath=sse -mstackrealign
  -Wno-invalid-offsetof -Wno-write-strings -Wno-unused-local-typedefs
  -include time.h
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1
  -D_DLL_EXT=.so -DNO_MALLOC_OVERRIDE -D_GLIBCXX_USE_CXX11_ABI=0
  -DDX_TO_GL_ABSTRACTION=1 -DGL_GLEXT_PROTOTYPES=1 -DUSE_SDL=1
  "${EXTRA_DEFS[@]}"
  -I"$SCRIPT_DIR/public"
  -I"$SRC_ROOT/public"
  -I"$SRC_ROOT/public/tier0"
  -I"$SRC_ROOT/public/tier1"
  -I"$SRC_ROOT/public/tier2"
  -I"$SRC_ROOT/public/tier3"
  -I"$SRC_ROOT/public/mathlib"
  -I"$SRC_ROOT/public/appframework"
  -I"$SRC_ROOT/common"
  -I/usr/include/SDL2
  -I/usr/include/x86_64-linux-gnu
)

LIB_DIR="${LIB_DIR:-/var/tmp/l4d2-linux-libs}"
CORE_DIR="${CORE_DIR:-/var/tmp/l4d2-linux-core}"
STEAM_LIB_DIR="${STEAM_LIB_DIR:-/var/tmp/l4d2-linux-steam}"

build_launcher() {
  echo "=== Building launcher.so (TOGL_ABI=$TOGL_ABI) ==="
  local LAUNCHER_FLAGS=(
    "${COMMON_CXXFLAGS[@]}"
    -DLAUNCHERONLY -DBINK_VIDEO=1
    -I"$SRC_ROOT/launcher"
  )
  local SRCS=(
    launcher/launcher.cpp
    launcher/reslistgenerator.cpp
    public/filesystem_init.cpp
    appframework/appsystemgroup.cpp
    appframework/posixapp.cpp
    appframework/sdlmgr.cpp
  )
  local OBJS=()
  for f in "${SRCS[@]}"; do
    local obj="$OUT_DIR/obj/launcher/$(echo "$f" | tr '/.' '__').o"
    if g++ "${LAUNCHER_FLAGS[@]}" -c "$SRC_ROOT/$f" -o "$obj" 2>"$obj.err"; then
      echo "OK   $f"
    else
      echo "FAIL $f"
      cat "$obj.err" | head -n 40
      return 1
    fi
    OBJS+=("$obj")
  done

  echo "Linking $OUT_DIR/launcher.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/launcher.so" \
    "${OBJS[@]}" \
    -Wl,--start-group \
    "$LIB_DIR/tier2.a" "$LIB_DIR/tier3.a" "$LIB_DIR/tier1.a" \
    -Wl,--end-group \
    -L"$TOGL_DIR" -L"$CORE_DIR" -L"$STEAM_LIB_DIR" \
    -ltogl -ltier0 -lvstdlib -lsteam_api -l:libSDL2-2.0.so.0 -ldl -lpthread -lm -lrt
  echo "Built: $OUT_DIR/launcher.so"
  sha256sum "$OUT_DIR/launcher.so"
}

build_shaderapidx9() {
  echo "=== Building shaderapidx9.so (TOGL_ABI=$TOGL_ABI) ==="
  local SHADER_FLAGS=(
    "${COMMON_CXXFLAGS[@]}"
    -DSHADERAPIDX9 -DSHADER_DLL_EXPORT -DPROTECTED_THINGS_ENABLE
    -I"$SRC_ROOT/materialsystem"
    -I"$SRC_ROOT/materialsystem/shaderapidx9"
    -I"$SRC_ROOT/public/videocfg"
  )
  local SRCS=(
    materialsystem/shaderapidx9/colorformatdx8.cpp
    public/filesystem_helpers.cpp
    materialsystem/shaderapidx9/hardwareconfig.cpp
    materialsystem/shaderapidx9/meshbase.cpp
    materialsystem/shaderapidx9/meshdx8.cpp
    materialsystem/shaderapidx9/shaderapidx8.cpp
    materialsystem/shaderapidx9/shaderdevicebase.cpp
    materialsystem/shaderapidx9/shaderapibase.cpp
    materialsystem/shaderapidx9/shaderdevicedx8.cpp
    materialsystem/shaderapidx9/shadershadowdx8.cpp
    materialsystem/shaderapidx9/texturedx8.cpp
    materialsystem/shaderapidx9/transitiontable.cpp
    materialsystem/shaderapidx9/cvballoctracker.cpp
    materialsystem/shaderapidx9/vertexdecl.cpp
    materialsystem/shaderapidx9/vertexshaderdx8.cpp
    materialsystem/shaderapidx9/winutils.cpp
    videocfg/videocfg.cpp
    bitmap/imageformat.cpp
  )
  local OBJS=()
  for f in "${SRCS[@]}"; do
    local src="$SRC_ROOT/$f"
    if [ -f "$REPO_ROOT/overlay/$f" ]; then
      src="$REPO_ROOT/overlay/$f"
    fi
    local obj="$OUT_DIR/obj/shaderapidx9/$(echo "$f" | tr '/.' '__').o"
    if [ -f "$obj" ] && [ "$obj" -nt "$src" ]; then
      echo "SKIP $f (up to date)"
    elif g++ "${SHADER_FLAGS[@]}" -c "$src" -o "$obj" 2>"$obj.err"; then
      echo "OK   $f"
    else
      echo "FAIL $f"
      cat "$obj.err" | head -n 40
      return 1
    fi
    OBJS+=("$obj")
  done

  local COMPAT_OBJ="$OUT_DIR/obj/shaderapidx9/glibc_finite_compat.o"
  gcc -m32 -fPIC -O2 -fno-math-errno -c "$SCRIPT_DIR/glibc_finite_compat.c" -o "$COMPAT_OBJ"

  echo "Linking $OUT_DIR/shaderapidx9.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,--allow-multiple-definition \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/shaderapidx9.so" \
    "${OBJS[@]}" "$COMPAT_OBJ" \
    -Wl,--start-group \
    "$LIB_DIR/bitmap.a" "$LIB_DIR/mathlib.a" "$LIB_DIR/tier2.a" "$LIB_DIR/tier1.a" \
    -Wl,--end-group \
    -L"$TOGL_DIR" -L"$CORE_DIR" \
    -ltogl -ltier0 -lvstdlib -lbz2 -l:libSDL2-2.0.so.0 -ldl -lpthread -lm -lrt
  echo "Built: $OUT_DIR/shaderapidx9.so"
  sha256sum "$OUT_DIR/shaderapidx9.so"
}

build_hl2_linux() {
  echo "=== Building hl2_linux (from launcher_main/main.cpp) ==="
  g++ -m32 -O2 -mstackrealign \
    -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1 \
    -D_DLL_EXT=.so \
    -I"$SRC_ROOT/public" -I"$SRC_ROOT/public/tier0" \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN/bin' \
    "$SRC_ROOT/launcher_main/main.cpp" \
    -o "$OUT_DIR/hl2_linux" \
    -ldl -lpthread
  echo "Built: $OUT_DIR/hl2_linux"
  sha256sum "$OUT_DIR/hl2_linux"
}

TARGET="${TARGET:-all}"
case "$TARGET" in
  launcher) build_launcher ;;
  shaderapidx9) build_shaderapidx9 ;;
  hl2_linux) build_hl2_linux ;;
  all) build_launcher && build_shaderapidx9 && build_hl2_linux ;;
  *) echo "Unknown TARGET=$TARGET"; exit 1 ;;
esac
