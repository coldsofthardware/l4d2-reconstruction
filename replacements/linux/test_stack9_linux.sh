#!/usr/bin/env bash
set -euo pipefail

# Runtime boot test for the coherent 9-binary source-built Linux stack:
#   libtier0.so, libvstdlib.so, libtogl.so, launcher.so, shaderapidx9.so,
#   filesystem_stdio.so, materialsystem.so, stdshader_dx9.so, engine.so
# Uses local reference libsteam_api.so temporarily for validation only (never committed).

REPO="/mnt/c/Users/Administrator/repos/l4d2-reconstruction"
DEPOT_554="${1:-$REPO/steamcmd/steamapps/content/app_550/depot_554}"
DEPOT_551="${2:-$REPO/steamcmd/steamapps/content/app_550/depot_551}"
CORE_DIR="${3:-/var/tmp/l4d2-linux-core}"
TOGL_DIR="${4:-/var/tmp/l4d2-togl-build}"
CONS_DIR="${5:-/var/tmp/l4d2-linux-consumers}"
MOD_DIR="${6:-/var/tmp/l4d2-linux-modules}"
ENG_DIR="${7:-/var/tmp/l4d2-linux-engine}"
REF_LIB="${8:-/mnt/c/Users/Administrator/repos/left-4-dead-2/lib/public/linux32}"
SCRATCH="/var/tmp/l4d2-linux-stack9"

rm -rf "$SCRATCH"
mkdir -p "$SCRATCH"

# Copy retail depot_554 layout and symlink shared depot_551 content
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

# Substitute the 9 coherent source-built binaries
cp -f "$CORE_DIR/libtier0.so"        "$SCRATCH/bin/libtier0.so"
cp -f "$CORE_DIR/libvstdlib.so"      "$SCRATCH/bin/libvstdlib.so"
cp -f "$TOGL_DIR/libtogl.so"         "$SCRATCH/bin/libtogl.so"
cp -f "$CONS_DIR/launcher.so"        "$SCRATCH/bin/launcher.so"
cp -f "$CONS_DIR/shaderapidx9.so"    "$SCRATCH/bin/shaderapidx9.so"
cp -f "$MOD_DIR/filesystem_stdio.so" "$SCRATCH/bin/filesystem_stdio.so"
cp -f "$MOD_DIR/materialsystem.so"   "$SCRATCH/bin/materialsystem.so"
cp -f "$MOD_DIR/stdshader_dx9.so"    "$SCRATCH/bin/stdshader_dx9.so"
cp -f "$ENG_DIR/engine.so"           "$SCRATCH/bin/engine.so"

# Temporary validation-only reference libsteam_api.so (2013 ABI matching source-built engine.so)
if [ "${USE_2013_STEAM_API:-1}" = "1" ] && [ -f "$REF_LIB/libsteam_api.so" ]; then
  cp -f "$REF_LIB/libsteam_api.so" "$SCRATCH/bin/libsteam_api.so"
fi

echo "=== SHA-256 of substituted 9 binaries ==="
for b in libtier0.so libvstdlib.so libtogl.so launcher.so shaderapidx9.so filesystem_stdio.so materialsystem.so stdshader_dx9.so engine.so; do
  sha256sum "$SCRATCH/bin/$b"
done

echo "=== ldd -r across all 9 binaries inside scratch bin/ ==="
UNRES=0
for b in libtier0.so libvstdlib.so libtogl.so launcher.so shaderapidx9.so filesystem_stdio.so materialsystem.so stdshader_dx9.so engine.so; do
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
