#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_ROOT="${1:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
OUT_DIR="${2:-/var/tmp/l4d2-togl-build}"
TOGL_ABI="${TOGL_ABI:-2013}"
TOGL_SRC="$SCRIPT_DIR/linuxwin"

mkdir -p "$OUT_DIR/obj"

EXTRA_DEFS=()
if [ "$TOGL_ABI" = "retail" ]; then
  EXTRA_DEFS+=(-DTOGL_RETAIL_CDECL=1)
fi

CXXFLAGS=(
  -m32 -fPIC -O2 -std=gnu++98 -fpermissive -fno-strict-aliasing
  -fvisibility=hidden -msse2 -mfpmath=sse -mstackrealign
  -Wno-invalid-offsetof -Wno-write-strings -Wno-unused-local-typedefs
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1
  -DNO_MALLOC_OVERRIDE -D_GLIBCXX_USE_CXX11_ABI=0
  -DDX_TO_GL_ABSTRACTION=1 -DGL_GLEXT_PROTOTYPES=1 -DTOGL_DLL_EXPORT=1 -DUSE_SDL=1 -DGL_ENABLE_INDEX_VERIFICATION=0
  "${EXTRA_DEFS[@]}"
  -I"$SCRIPT_DIR/public"
  -I"$TOGL_SRC"
  -I"$SRC_ROOT/public"
  -I"$SRC_ROOT/public/tier0"
  -I"$SRC_ROOT/public/tier1"
  -I"$SRC_ROOT/public/tier2"
  -I"$SRC_ROOT/public/mathlib"
  -I"$SRC_ROOT/common"
  -I/usr/include/SDL2
  -I/usr/include/x86_64-linux-gnu
)

TOGL_FILES=(
  cglmbuffer.cpp
  cglmfbo.cpp
  cglmprogram.cpp
  cglmquery.cpp
  cglmtex.cpp
  glentrypoints.cpp
  glmgrbasics.cpp
  dx9asmtogl2.cpp
  glmgr.cpp
  dxabstract.cpp
)

# Minimal tier1/tier2/mathlib support TUs matching libtogl.so's static deps
SUPPORT_FILES=(
  tier1/characterset.cpp
  tier1/checksum_md5.cpp
  tier1/convar.cpp
  tier1/exprevaluator.cpp
  tier1/generichash.cpp
  tier1/interface.cpp
  tier1/KeyValues.cpp
  tier1/strtools.cpp
  tier1/tier1.cpp
  tier1/utlbuffer.cpp
  tier1/utlstring.cpp
  tier2/resourceprecacher.cpp
  tier2/tier2.cpp
  mathlib/color_conversion.cpp
  mathlib/mathlib_base.cpp
  mathlib/randsse.cpp
  mathlib/sseconst.cpp
  mathlib/vmatrix.cpp
)

FAILS=0
OBJS=()
for f in "${TOGL_FILES[@]}"; do
  obj="$OUT_DIR/obj/${f%.cpp}.o"
  if g++ "${CXXFLAGS[@]}" -c "$TOGL_SRC/$f" -o "$obj" 2>"$OUT_DIR/obj/${f}.err"; then
    echo "OK   togl/$f"
    OBJS+=("$obj")
  else
    echo "FAIL togl/$f:"
    grep -E "error:|fatal error:" "$OUT_DIR/obj/${f}.err" | head -n 12
    FAILS=$((FAILS + 1))
  fi
done

for rel in "${SUPPORT_FILES[@]}"; do
  base="$(basename "$rel" .cpp)"
  obj="$OUT_DIR/obj/sup_${base}.o"
  src_file="$SRC_ROOT/$rel"
  if [ "$rel" = "tier1/strtools.cpp" ]; then
    mkdir -p "$OUT_DIR/gen"
    sed 's/conv_t > 0/conv_t != (iconv_t)-1/g' "$src_file" > "$OUT_DIR/gen/strtools.cpp"
    src_file="$OUT_DIR/gen/strtools.cpp"
  fi
  if g++ "${CXXFLAGS[@]}" -c "$src_file" -o "$obj" 2>"$OUT_DIR/obj/sup_${base}.err"; then
    echo "OK   $rel"
    OBJS+=("$obj")
  else
    echo "FAIL $rel:"
    grep -E "error:|fatal error:" "$OUT_DIR/obj/sup_${base}.err" | head -n 8
    FAILS=$((FAILS + 1))
  fi
done

if [ "$FAILS" -ne 0 ]; then
  echo "Compilation failed in $FAILS file(s)."
  exit 1
fi

echo "Linking $OUT_DIR/libtogl.so from ${#OBJS[@]} objects..."
g++ -m32 -shared -Wl,-rpath,'$ORIGIN' \
  -o "$OUT_DIR/libtogl.so" \
  "${OBJS[@]}" \
  -L"$SRC_ROOT/lib/public/linux32" \
  -ltier0 -lvstdlib -lm -ldl -lpthread

echo "Built: $OUT_DIR/libtogl.so"
ls -lh "$OUT_DIR/libtogl.so"
sha256sum "$OUT_DIR/libtogl.so"
