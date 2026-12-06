#!/usr/bin/env bash
set -euo pipefail

REPO="/mnt/c/Users/Administrator/repos/l4d2-reconstruction"
D551="$REPO/steamcmd/steamapps/content/app_550/depot_551"
D554="$REPO/steamcmd/steamapps/content/app_550/depot_554"

TIER0_SO="${1:-/var/tmp/l4d2-linux-core/libtier0.so}"
VSTDLIB_SO="${2:-/var/tmp/l4d2-linux-core/libvstdlib.so}"
TOGL_SO="${3:-/var/tmp/l4d2-togl-build/libtogl.so}"
LAUNCHER_SO="${4:-/var/tmp/l4d2-linux-consumers/launcher.so}"
SHADERAPI_SO="${5:-/var/tmp/l4d2-linux-consumers/shaderapidx9.so}"
SCRATCH="${6:-/var/tmp/l4d2-linux-retail-core5}"

rm -rf "$SCRATCH"
mkdir -p "$SCRATCH/bin" "$SCRATCH/left4dead2"
cp -a "$D554/hl2_linux" "$SCRATCH/"
[ -f "$D554/hl2.sh" ] && cp -a "$D554/hl2.sh" "$SCRATCH/" || true
cp -a "$D554/bin/." "$SCRATCH/bin/"
cp -a "$D554/left4dead2/bin" "$SCRATCH/left4dead2/bin"

for item in "$D551"/left4dead2/*; do
  base="$(basename "$item")"
  [ "$base" = "bin" ] && continue
  ln -s "$item" "$SCRATCH/left4dead2/$base"
done
for item in "$D551"/*; do
  base="$(basename "$item")"
  [ -e "$SCRATCH/$base" ] && continue
  ln -s "$item" "$SCRATCH/$base"
done
if [ -e "$D551/bin/libSDL2-2.0.so.0" ] && [ ! -e "$SCRATCH/bin/libSDL2-2.0.so.0" ]; then
  cp -a "$D551/bin/libSDL2-2.0.so.0" "$SCRATCH/bin/libSDL2-2.0.so.0"
fi
echo "550" > "$SCRATCH/steam_appid.txt"

cp -f "$TIER0_SO" "$SCRATCH/bin/libtier0.so"
cp -f "$VSTDLIB_SO" "$SCRATCH/bin/libvstdlib.so"
cp -f "$TOGL_SO" "$SCRATCH/bin/libtogl.so"
cp -f "$LAUNCHER_SO" "$SCRATCH/bin/launcher.so"
cp -f "$SHADERAPI_SO" "$SCRATCH/bin/shaderapidx9.so"

echo "=== 5-binary replacement hashes ==="
sha256sum "$SCRATCH/bin/libtier0.so" "$SCRATCH/bin/libvstdlib.so" "$SCRATCH/bin/libtogl.so" "$SCRATCH/bin/launcher.so" "$SCRATCH/bin/shaderapidx9.so"

echo "=== ldd -r on 5-binary set ==="
for so in libtier0.so libvstdlib.so libtogl.so launcher.so shaderapidx9.so; do
  echo "--- $so ---"
  LD_LIBRARY_PATH="$SCRATCH/bin:$SCRATCH/bin/linux32" ldd -r "$SCRATCH/bin/$so" 2>&1 \
    | grep -E "undefined symbol|not found" || echo "0 unresolved"
done

echo "=== ldd -r on retail engine.so and materialsystem.so against source-built libtier0/libvstdlib ==="
for so in engine.so materialsystem.so filesystem_stdio.so; do
  [ -f "$SCRATCH/bin/$so" ] || continue
  echo "--- retail $so ---"
  LD_LIBRARY_PATH="$SCRATCH/bin:$SCRATCH/bin/linux32" ldd -r "$SCRATCH/bin/$so" 2>&1 \
    | grep -E "undefined symbol|not found" | head -n 25 || echo "0 unresolved"
done

echo "=== Booting hl2_linux with 5-binary core+graphics set ==="
LOG="/var/tmp/l4d2-core5-boot.log"
(
  cd "$SCRATCH"
  export LD_LIBRARY_PATH="$SCRATCH/bin:$SCRATCH/bin/linux32"
  export LIBGL_ALWAYS_SOFTWARE=1
  export SDL_AUDIODRIVER=dummy
  export SteamAppId=550
  export SteamGameId=550
  timeout --signal=INT 30s xvfb-run -a -s "-screen 0 640x480x24" \
    ./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure +map c1m1_hotel \
    >"$LOG" 2>&1 || echo "Exit code (CORE5): $?"
)
echo "--- Log ($(wc -l < "$LOG") lines) ---"
cat "$LOG"
