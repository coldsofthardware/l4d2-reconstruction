#!/usr/bin/env bash
set -euo pipefail

REPO="/mnt/c/Users/Administrator/repos/l4d2-reconstruction"
D551="$REPO/steamcmd/steamapps/content/app_550/depot_551"
D554="$REPO/steamcmd/steamapps/content/app_550/depot_554"
TOGL_SO="${1:-/var/tmp/l4d2-togl-build/libtogl.so}"
LAUNCHER_SO="${2:-/var/tmp/l4d2-linux-consumers/launcher.so}"
SHADERAPI_SO="${3:-/var/tmp/l4d2-linux-consumers/shaderapidx9.so}"
SCRATCH_BASE="${4:-/var/tmp/l4d2-linux-retail-baseline}"
SCRATCH_TRIPLET="${5:-/var/tmp/l4d2-linux-retail-triplet}"

assemble_scratch() {
  local dst="$1"
  rm -rf "$dst"
  mkdir -p "$dst/bin" "$dst/left4dead2"
  cp -a "$D554/hl2_linux" "$dst/"
  [ -f "$D554/hl2.sh" ] && cp -a "$D554/hl2.sh" "$dst/" || true
  cp -a "$D554/bin/." "$dst/bin/"
  cp -a "$D554/left4dead2/bin" "$dst/left4dead2/bin"

  for item in "$D551"/left4dead2/*; do
    local base
    base="$(basename "$item")"
    [ "$base" = "bin" ] && continue
    ln -s "$item" "$dst/left4dead2/$base"
  done
  for item in "$D551"/*; do
    local base
    base="$(basename "$item")"
    [ -e "$dst/$base" ] && continue
    ln -s "$item" "$dst/$base"
  done
  if [ -e "$D551/bin/libSDL2-2.0.so.0" ] && [ ! -e "$dst/bin/libSDL2-2.0.so.0" ]; then
    cp -a "$D551/bin/libSDL2-2.0.so.0" "$dst/bin/libSDL2-2.0.so.0"
  fi
  echo "550" > "$dst/steam_appid.txt"
}

run_boot() {
  local label="$1"
  local dir="$2"
  local log="$3"
  echo "=== Running $label ($dir) ==="
  (
    cd "$dir"
    export LD_LIBRARY_PATH="$dir/bin:$dir/bin/linux32"
    export LIBGL_ALWAYS_SOFTWARE=1
    export SDL_AUDIODRIVER=dummy
    export SteamAppId=550
    export SteamGameId=550
    timeout --signal=INT 30s xvfb-run -a -s "-screen 0 640x480x24" \
      ./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -condebug +map c1m1_hotel \
      >"$log" 2>&1 || echo "Exit code ($label): $?"
  )
  echo "--- Log ($label, $(wc -l < "$log") lines) ---"
  cat "$log"
}

echo "=== 1. Assembling clean retail baseline and triplet scratch copies ==="
assemble_scratch "$SCRATCH_BASE"
assemble_scratch "$SCRATCH_TRIPLET"

echo "=== 2. Substituting ONLY libtogl.so + launcher.so + shaderapidx9.so into triplet ==="
cp -f "$TOGL_SO" "$SCRATCH_TRIPLET/bin/libtogl.so"
cp -f "$LAUNCHER_SO" "$SCRATCH_TRIPLET/bin/launcher.so"
cp -f "$SHADERAPI_SO" "$SCRATCH_TRIPLET/bin/shaderapidx9.so"

echo "--- Retail baseline hashes ---"
sha256sum "$SCRATCH_BASE/bin/libtogl.so" "$SCRATCH_BASE/bin/launcher.so" "$SCRATCH_BASE/bin/shaderapidx9.so"
echo "--- Paired triplet hashes ---"
sha256sum "$SCRATCH_TRIPLET/bin/libtogl.so" "$SCRATCH_TRIPLET/bin/launcher.so" "$SCRATCH_TRIPLET/bin/shaderapidx9.so"

echo "=== 3. ldd -r check on triplet inside scratch retail bin/ ==="
LD_LIBRARY_PATH="$SCRATCH_TRIPLET/bin:$SCRATCH_TRIPLET/bin/linux32" \
  ldd -r "$SCRATCH_TRIPLET/bin/libtogl.so" "$SCRATCH_TRIPLET/bin/launcher.so" "$SCRATCH_TRIPLET/bin/shaderapidx9.so" 2>&1 \
  | grep -E "undefined symbol|not found" || echo "0 unresolved symbols in triplet against retail libtier0/libvstdlib/libSDL2"

run_boot "RETAIL_BASELINE" "$SCRATCH_BASE" "/var/tmp/l4d2-triplet-baseline.log"
run_boot "PAIRED_TRIPLET" "$SCRATCH_TRIPLET" "/var/tmp/l4d2-triplet-run.log"
