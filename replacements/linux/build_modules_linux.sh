#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SRC_ROOT="${1:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
CORE_DIR="${2:-/var/tmp/l4d2-linux-core}"
OUT_DIR="${3:-/var/tmp/l4d2-linux-modules}"
TARGET="${TARGET:-all}" # filesystem_stdio | materialsystem | stdshader_dx9 | all

LIB_DIR="${LIB_DIR:-/var/tmp/l4d2-linux-libs}"
TOGL_DIR="$REPO_ROOT/replacements/togl"
COMPAT_C="$TOGL_DIR/glibc_finite_compat.c"

mkdir -p "$OUT_DIR/obj/filesystem_stdio" "$OUT_DIR/obj/materialsystem" "$OUT_DIR/obj/stdshader_dx9"

COMMON_CXXFLAGS=(
  -m32 -fPIC -O2 -std=gnu++98 -fpermissive -fno-strict-aliasing
  -fvisibility=hidden -msse2 -mfpmath=sse -mstackrealign
  -Wno-invalid-offsetof -Wno-write-strings -Wno-unused-local-typedefs
  -include time.h
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DCOMPILER_GCC=1
  -D_DLL_EXT=.so -DNO_MALLOC_OVERRIDE -D_GLIBCXX_USE_CXX11_ABI=0 -DUSE_SDL=1
  -I"$TOGL_DIR/public"
  -I"$SRC_ROOT/public"
  -I"$SRC_ROOT/public/tier0"
  -I"$SRC_ROOT/public/tier1"
  -I"$SRC_ROOT/public/tier2"
  -I"$SRC_ROOT/public/tier3"
  -I"$SRC_ROOT/public/mathlib"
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

build_compat_obj() {
  local out_obj="$1"
  if [ ! -f "$out_obj" ] || [ "$COMPAT_C" -nt "$out_obj" ]; then
    gcc -m32 -fPIC -O2 -fno-math-errno -c "$COMPAT_C" -o "$out_obj"
  fi
}

build_filesystem_stdio() {
  echo "=== Building filesystem_stdio.so ==="
  local SRCS=(
    filesystem/basefilesystem.cpp
    filesystem/filetracker.cpp
    filesystem/filesystem_async.cpp
    filesystem/filesystem_stdio.cpp
    public/kevvaluescompiler.cpp
    public/zip_utils.cpp
    filesystem/queuedloader.cpp
    filesystem/linux_support.cpp
  )

  local EXTRA=(
    -DFILESYSTEM_STDIO_EXPORTS=1
    -DDONT_PROTECT_FILEIO_FUNCTIONS=1
    -DPROTECTED_THINGS_ENABLE=1
    -D_FILE_OFFSET_BITS=64
    -I"$SRC_ROOT/filesystem"
  )

  local OBJS=()
  local FAIL=0
  for f in "${SRCS[@]}"; do
    local src
    src="$(resolve_src "$f")"
    local obj="$OUT_DIR/obj/filesystem_stdio/${f//\//_}.o"
    if [ ! -f "$obj" ] || [ "$src" -nt "$obj" ]; then
      if g++ "${COMMON_CXXFLAGS[@]}" "${EXTRA[@]}" -c "$src" -o "$obj" 2>"$obj.err"; then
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
  [ "$FAIL" -eq 0 ] || { echo "filesystem_stdio compilation failed in $FAIL file(s)."; return 1; }

  echo "Linking $OUT_DIR/filesystem_stdio.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/filesystem_stdio.so" \
    "${OBJS[@]}" \
    -Wl,--start-group \
    "$LIB_DIR/tier2.a" "$LIB_DIR/vpklib.a" "$LIB_DIR/tier1.a" \
    -Wl,--end-group \
    -L"$CORE_DIR" -ltier0 -lvstdlib -ldl -lpthread -lm -lrt
  echo "Built: $OUT_DIR/filesystem_stdio.so"
  sha256sum "$OUT_DIR/filesystem_stdio.so"
}

build_materialsystem() {
  echo "=== Building materialsystem.so ==="
  local SRCS=(
    materialsystem/ccolorcorrection.cpp
    materialsystem/cmaterial.cpp
    materialsystem/cmaterial_queuefriendly.cpp
    materialsystem/cmaterialsubrect.cpp
    materialsystem/cmaterialvar.cpp
    materialsystem/cmatnullrendercontext.cpp
    materialsystem/colorspace.cpp
    materialsystem/ctexture.cpp
    public/filesystem_helpers.cpp
    materialsystem/imagepacker.cpp
    materialsystem/mat_stub.cpp
    materialsystem/materialsystem_global.cpp
    materialsystem/morph.cpp
    materialsystem/subdmgr.cpp
    materialsystem/occlusionquerymgr.cpp
    materialsystem/shadersystem.cpp
    materialsystem/texturemanager.cpp
    materialsystem/pch_materialsystem.cpp
    materialsystem/cmaterialdict.cpp
    materialsystem/cmaterialsystem.cpp
    materialsystem/cmatlightmaps.cpp
    materialsystem/cmatrendercontext.cpp
    materialsystem/cmatqueuedrendercontext.cpp
  )

  local EXTRA=(
    -DDEFINE_MATERIALSYSTEM_INTERFACE=1
    -DMATERIALSYSTEM_EXPORTS=1
    -DPROTECTED_THINGS_ENABLE=1
    -I"$SRC_ROOT/materialsystem"
  )

  local OBJS=()
  local FAIL=0
  for f in "${SRCS[@]}"; do
    local src
    src="$(resolve_src "$f")"
    local obj="$OUT_DIR/obj/materialsystem/${f//\//_}.o"
    if [ ! -f "$obj" ] || [ "$src" -nt "$obj" ]; then
      if g++ "${COMMON_CXXFLAGS[@]}" "${EXTRA[@]}" -c "$src" -o "$obj" 2>"$obj.err"; then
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
  [ "$FAIL" -eq 0 ] || { echo "materialsystem compilation failed in $FAIL file(s)."; return 1; }

  local COMPAT_OBJ="$OUT_DIR/obj/materialsystem/glibc_finite_compat.o"
  build_compat_obj "$COMPAT_OBJ"

  echo "Linking $OUT_DIR/materialsystem.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/materialsystem.so" \
    "${OBJS[@]}" "$COMPAT_OBJ" \
    -Wl,--start-group \
    "$LIB_DIR/bitmap.a" "$LIB_DIR/mathlib.a" "$LIB_DIR/shaderlib.a" "$LIB_DIR/tier2.a" "$LIB_DIR/vtf.a" "$LIB_DIR/tier1.a" \
    -Wl,--end-group \
    -L"$CORE_DIR" -ltier0 -lvstdlib -ldl -lpthread -lm -lrt
  echo "Built: $OUT_DIR/materialsystem.so"
  sha256sum "$OUT_DIR/materialsystem.so"
}

build_stdshader_dx9() {
  echo "=== Building stdshader_dx9.so ==="
  local SRCS=(
    materialsystem/stdshaders/aftershock.cpp
    materialsystem/stdshaders/aftershock_helper.cpp
    materialsystem/stdshaders/accumbuff4sample.cpp
    materialsystem/stdshaders/accumbuff5sample.cpp
    materialsystem/stdshaders/basevsshader.cpp
    materialsystem/stdshaders/bik_dx90.cpp
    materialsystem/stdshaders/black.cpp
    materialsystem/stdshaders/bloom.cpp
    materialsystem/stdshaders/blurfilterx.cpp
    materialsystem/stdshaders/blurfiltery.cpp
    materialsystem/stdshaders/bufferclearobeystencil_dx9.cpp
    materialsystem/stdshaders/cable_dx9.cpp
    materialsystem/stdshaders/cloak.cpp
    materialsystem/stdshaders/cloak_blended_pass_helper.cpp
    materialsystem/stdshaders/cloak_dx9_helper.cpp
    materialsystem/stdshaders/colorcorrection.cpp
    materialsystem/stdshaders/debugmrttexture.cpp
    materialsystem/stdshaders/debugtextureview.cpp
    materialsystem/stdshaders/decalmodulate_dx9.cpp
    materialsystem/stdshaders/depthoffield_dx9.cpp
    materialsystem/stdshaders/depthwrite.cpp
    materialsystem/stdshaders/downsample.cpp
    materialsystem/stdshaders/downsample_nohdr.cpp
    materialsystem/stdshaders/engine_post_dx9.cpp
    materialsystem/stdshaders/emissive_scroll_blended_pass_helper.cpp
    materialsystem/stdshaders/eye_refract.cpp
    materialsystem/stdshaders/eye_refract_helper.cpp
    materialsystem/stdshaders/eyes_dx8_dx9_helper.cpp
    materialsystem/stdshaders/eyes_dx9.cpp
    materialsystem/stdshaders/eyeglint_dx9.cpp
    materialsystem/stdshaders/flesh_interior_blended_pass_helper.cpp
    materialsystem/stdshaders/floatcombine.cpp
    materialsystem/stdshaders/floatcombine_autoexpose.cpp
    materialsystem/stdshaders/floattoscreen.cpp
    materialsystem/stdshaders/floattoscreen_vanilla.cpp
    materialsystem/stdshaders/gamecontrols.cpp
    materialsystem/stdshaders/hdrcombineto16bit.cpp
    materialsystem/stdshaders/hdrselectrange.cpp
    materialsystem/stdshaders/hsl_filmgrain_pass1.cpp
    materialsystem/stdshaders/hsl_filmgrain_pass2.cpp
    materialsystem/stdshaders/filmgrain.cpp
    materialsystem/stdshaders/filmdust.cpp
    materialsystem/stdshaders/hsv.cpp
    materialsystem/stdshaders/infected.cpp
    materialsystem/stdshaders/introscreenspaceeffect.cpp
    materialsystem/stdshaders/lightmappedgeneric_dx9.cpp
    materialsystem/stdshaders/lightmappedgeneric_dx9_helper.cpp
    materialsystem/stdshaders/lightmappedreflective.cpp
    materialsystem/stdshaders/modulate_dx9.cpp
    materialsystem/stdshaders/monitorscreen_dx9.cpp
    materialsystem/stdshaders/motion_blur_dx9.cpp
    materialsystem/stdshaders/occlusion_dx9.cpp
    materialsystem/stdshaders/particlelitgeneric_dx9.cpp
    materialsystem/stdshaders/particlelitgeneric_dx9_helper.cpp
    materialsystem/stdshaders/particlesphere_dx9.cpp
    materialsystem/stdshaders/portal.cpp
    materialsystem/stdshaders/portalstaticoverlay.cpp
    materialsystem/stdshaders/portal_refract.cpp
    materialsystem/stdshaders/portal_refract_helper.cpp
    materialsystem/stdshaders/proto_ice.cpp
    materialsystem/stdshaders/proto_ice_helper.cpp
    materialsystem/stdshaders/prototype.cpp
    materialsystem/stdshaders/prototype_helper.cpp
    materialsystem/stdshaders/refract.cpp
    materialsystem/stdshaders/refract_dx9_helper.cpp
    materialsystem/stdshaders/sample4x4.cpp
    materialsystem/stdshaders/sample4x4_blend.cpp
    materialsystem/stdshaders/screenspace_general.cpp
    materialsystem/stdshaders/shadow.cpp
    materialsystem/stdshaders/shadowbuild_dx9.cpp
    materialsystem/stdshaders/shatteredglass.cpp
    materialsystem/stdshaders/showz.cpp
    materialsystem/stdshaders/phong_dx9_helper.cpp
    materialsystem/stdshaders/sky_hdr_dx9.cpp
    materialsystem/stdshaders/splinerope.cpp
    materialsystem/stdshaders/sprite_dx9.cpp
    materialsystem/stdshaders/spritecard.cpp
    materialsystem/stdshaders/teeth.cpp
    materialsystem/stdshaders/treeleaf.cpp
    materialsystem/stdshaders/unlitgeneric_dx9.cpp
    materialsystem/stdshaders/unlittwotexture_dx9.cpp
    materialsystem/stdshaders/vertexlitgeneric_dx9.cpp
    materialsystem/stdshaders/vertexlitgeneric_dx9_helper.cpp
    materialsystem/stdshaders/volume_clouds.cpp
    materialsystem/stdshaders/volume_clouds_helper.cpp
    materialsystem/stdshaders/vortwarp_dx9.cpp
    materialsystem/stdshaders/water.cpp
    materialsystem/stdshaders/windowimposter_dx90.cpp
    materialsystem/stdshaders/wireframe_dx9.cpp
    materialsystem/stdshaders/worldtwotextureblend.cpp
    materialsystem/stdshaders/worldvertextransition.cpp
    materialsystem/stdshaders/worldvertextransition_dx8_helper.cpp
    materialsystem/stdshaders/writez_dx9.cpp
    materialsystem/stdshaders/writestencil_dx9.cpp
  )

  local EXTRA=(
    -DSTDSHADER_DX9_DLL_EXPORT=1
    -DFAST_MATERIALVAR_ACCESS=1
    -DDX_TO_GL_ABSTRACTION=1
    -I"$SRC_ROOT/materialsystem/stdshaders"
    -I"$SRC_ROOT/materialsystem/stdshaders/fxctmp9"
    -I"$SRC_ROOT/materialsystem/stdshaders/vshtmp9"
    -I"$SRC_ROOT/common/gl"
  )

  local OBJS=()
  local FAIL=0
  local JOBS="${JOBS:-4}"
  local PIDS=()
  for f in "${SRCS[@]}"; do
    local src
    src="$(resolve_src "$f")"
    local obj="$OUT_DIR/obj/stdshader_dx9/${f//\//_}.o"
    OBJS+=("$obj")
    if [ ! -f "$obj" ] || [ "$src" -nt "$obj" ]; then
      (
        if g++ "${COMMON_CXXFLAGS[@]}" "${EXTRA[@]}" -c "$src" -o "$obj" 2>"$obj.err"; then
          echo "OK   $f"
        else
          echo "FAIL $f"
          head -n 20 "$obj.err"
          exit 1
        fi
      ) &
      PIDS+=($!)
      if [ "${#PIDS[@]}" -ge "$JOBS" ]; then
        wait "${PIDS[0]}" || FAIL=$((FAIL+1))
        PIDS=("${PIDS[@]:1}")
      fi
    fi
  done
  for pid in "${PIDS[@]}"; do
    wait "$pid" || FAIL=$((FAIL+1))
  done
  [ "$FAIL" -eq 0 ] || { echo "stdshader_dx9 compilation failed in $FAIL file(s)."; return 1; }

  local COMPAT_OBJ="$OUT_DIR/obj/stdshader_dx9/glibc_finite_compat.o"
  build_compat_obj "$COMPAT_OBJ"

  echo "Linking $OUT_DIR/stdshader_dx9.so ..."
  g++ -m32 -shared -fPIC -mstackrealign \
    -Wl,--allow-multiple-definition \
    -Wl,--enable-new-dtags -Wl,-z,origin -Wl,-rpath,'$ORIGIN' \
    -o "$OUT_DIR/stdshader_dx9.so" \
    "${OBJS[@]}" "$COMPAT_OBJ" \
    -Wl,--start-group \
    "$LIB_DIR/mathlib.a" "$LIB_DIR/shaderlib.a" "$LIB_DIR/tier1.a" \
    -Wl,--end-group \
    -L"$CORE_DIR" -ltier0 -lvstdlib -ldl -lpthread -lm -lrt
  echo "Built: $OUT_DIR/stdshader_dx9.so"
  sha256sum "$OUT_DIR/stdshader_dx9.so"
}

build_valve_avi() {
  echo "=== Building valve_avi.so (no-op VAvi001/VBik001 stub from overlay/avi/bink.cpp) ==="
  g++ -m32 -O2 -fPIC -mstackrealign -shared -std=gnu++98 -fpermissive -fno-exceptions \
    -Wno-write-strings -Wno-deprecated -Wno-unknown-pragmas \
    -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 -DNO_MALLOC_OVERRIDE=1 \
    -I"$SRC_ROOT/common" -I"$SRC_ROOT/public" -I"$SRC_ROOT/public/tier0" -I"$SRC_ROOT/public/tier1" \
    "$REPO_ROOT/overlay/avi/bink.cpp" \
    -Wl,--start-group "$LIB_DIR/tier1.a" -Wl,--end-group \
    -L"$CORE_DIR" -Wl,-rpath,'$ORIGIN' -Wl,-soname,valve_avi.so \
    -ltier0 -lvstdlib -lm -ldl -lpthread \
    -o "$OUT_DIR/valve_avi.so"
  echo "Built: $OUT_DIR/valve_avi.so"
  sha256sum "$OUT_DIR/valve_avi.so"
}

case "$TARGET" in
  filesystem_stdio) build_filesystem_stdio ;;
  materialsystem) build_materialsystem ;;
  stdshader_dx9) build_stdshader_dx9 ;;
  valve_avi) build_valve_avi ;;
  all) build_filesystem_stdio; build_materialsystem; build_stdshader_dx9; build_valve_avi ;;
  *) echo "Unknown TARGET=$TARGET"; exit 1 ;;
esac
