#!/usr/bin/env bash
set -euo pipefail

# Runtime boot test for the coherent 15-binary source-built Linux stack:
#   Core+Graphics+Engine (9):
#     libtier0.so, libvstdlib.so, libtogl.so, launcher.so, shaderapidx9.so,
#     filesystem_stdio.so, materialsystem.so, stdshader_dx9.so, engine.so
#   Engine-boot support modules (6):
#     inputsystem.so, studiorender.so, vgui2.so, vguimatsurface.so,
#     soundemittersystem.so, gameui.so
# Uses local reference libsteam_api.so temporarily for validation only (never committed).

REPO="/mnt/c/Users/Administrator/repos/l4d2-reconstruction"
DEPOT_554="${1:-$REPO/steamcmd/steamapps/content/app_550/depot_554}"
DEPOT_551="${2:-$REPO/steamcmd/steamapps/content/app_550/depot_551}"
CORE_DIR="${3:-/var/tmp/l4d2-linux-core}"
TOGL_DIR="${4:-/var/tmp/l4d2-togl-build}"
CONS_DIR="${5:-/var/tmp/l4d2-linux-consumers}"
MOD_DIR="${6:-/var/tmp/l4d2-linux-modules}"
ENG_DIR="${7:-/var/tmp/l4d2-linux-engine}"
SUP_DIR="${8:-/var/tmp/l4d2-linux-support6}"
REF_LIB="${9:-/mnt/c/Users/Administrator/repos/left-4-dead-2/lib/public/linux32}"
SCRATCH="/var/tmp/l4d2-linux-stack15"

rm -rf "$SCRATCH"
mkdir -p "$SCRATCH"

cp -a "$DEPOT_554"/. "$SCRATCH"/
for d in left4dead2 left4dead2_dlc1 left4dead2_dlc2 left4dead2_dlc3 update platform; do
  if [ -d "$DEPOT_551/$d" ]; then
    mkdir -p "$SCRATCH/$d"
    for item in "$DEPOT_551/$d"/*; do
      base="$(basename "$item")"
      [ -e "$SCRATCH/$d/$base" ] || ln -s "$item" "$SCRATCH/$d/$base"
    done
  fi
done

cp -f "$CORE_DIR/libtier0.so"           "$SCRATCH/bin/libtier0.so"
cp -f "$CORE_DIR/libvstdlib.so"         "$SCRATCH/bin/libvstdlib.so"
cp -f "$TOGL_DIR/libtogl.so"            "$SCRATCH/bin/libtogl.so"
cp -f "$CONS_DIR/launcher.so"           "$SCRATCH/bin/launcher.so"
cp -f "$CONS_DIR/shaderapidx9.so"       "$SCRATCH/bin/shaderapidx9.so"
cp -f "$MOD_DIR/filesystem_stdio.so"    "$SCRATCH/bin/filesystem_stdio.so"
cp -f "$MOD_DIR/materialsystem.so"      "$SCRATCH/bin/materialsystem.so"
cp -f "$MOD_DIR/stdshader_dx9.so"       "$SCRATCH/bin/stdshader_dx9.so"
cp -f "$ENG_DIR/engine.so"              "$SCRATCH/bin/engine.so"
cp -f "$SUP_DIR/inputsystem.so"         "$SCRATCH/bin/inputsystem.so"
cp -f "$SUP_DIR/studiorender.so"        "$SCRATCH/bin/studiorender.so"
cp -f "$SUP_DIR/vgui2.so"               "$SCRATCH/bin/vgui2.so"
cp -f "$SUP_DIR/vguimatsurface.so"      "$SCRATCH/bin/vguimatsurface.so"
cp -f "$SUP_DIR/soundemittersystem.so"  "$SCRATCH/bin/soundemittersystem.so"
cp -f "$SUP_DIR/gameui.so"              "$SCRATCH/bin/gameui.so"

if [ "${USE_2013_STEAM_API:-1}" = "1" ] && [ -f "$REF_LIB/libsteam_api.so" ]; then
  cp -f "$REF_LIB/libsteam_api.so" "$SCRATCH/bin/libsteam_api.so"
fi

BINS=(
  libtier0.so libvstdlib.so libtogl.so launcher.so shaderapidx9.so
  filesystem_stdio.so materialsystem.so stdshader_dx9.so engine.so
  inputsystem.so studiorender.so vgui2.so vguimatsurface.so
  soundemittersystem.so gameui.so
)

echo "=== ldd -r across all 15 binaries inside scratch bin/ (USE_2013_STEAM_API=${USE_2013_STEAM_API:-1}) ==="
UNRES=0
for b in "${BINS[@]}"; do
  out="$(LD_LIBRARY_PATH="$SCRATCH/bin" ldd -r "$SCRATCH/bin/$b" 2>&1 || true)"
  bad="$(printf '%s\n' "$out" | grep -E "undefined symbol|not found" || true)"
  if [ -n "$bad" ]; then
    echo "FAIL $b:"
    printf '%s\n' "$bad"
    UNRES=1
  else
    echo "OK   $b (0 unresolved)"
  fi
done
[ "$UNRES" -eq 0 ] || exit 1

echo "=== Booting hl2_linux under Xvfb/Mesa llvmpipe (25s timeout) ==="
cd "$SCRATCH"
set +e
LD_LIBRARY_PATH="$SCRATCH/bin" LIBGL_ALWAYS_SOFTWARE=1 \
  timeout 25 xvfb-run -a -s "-screen 0 640x480x24" \
  ./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -console +map c1m1_hotel \
  >"$SCRATCH/boot.log" 2>&1
RC=$?
set -e
echo "Exit code: $RC"
echo "=== boot.log ==="
cat "$SCRATCH/boot.log"
