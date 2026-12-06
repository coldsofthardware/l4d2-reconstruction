#!/usr/bin/env bash
set -euo pipefail

REPO="/mnt/c/Users/Administrator/repos/l4d2-reconstruction"
D551="$REPO/steamcmd/steamapps/content/app_550/depot_551"
D554="$REPO/steamcmd/steamapps/content/app_550/depot_554"
REPL_TOGL="${1:-/var/tmp/l4d2-togl-build-retail/libtogl.so}"
SCRATCH="${2:-/var/tmp/l4d2-linux-retail}"

echo "=== 1. Assembling scratch retail Linux runtime at $SCRATCH ==="
rm -rf "$SCRATCH"
mkdir -p "$SCRATCH"

# Copy Linux binaries from depot_554 so we can safely substitute bin/libtogl.so
cp -a "$D554/hl2_linux" "$D554/hl2.sh" "$SCRATCH/"
chmod +x "$SCRATCH/hl2_linux" "$SCRATCH/hl2.sh"
cp -a "$D554/bin" "$SCRATCH/bin"

# Merge left4dead2/ (symlinks for depot_551 VPKs/assets, real copy for depot_554 Linux bin/)
mkdir -p "$SCRATCH/left4dead2"
for item in "$D551/left4dead2"/*; do
  base="$(basename "$item")"
  [ "$base" = "bin" ] && continue
  ln -s "$item" "$SCRATCH/left4dead2/$base"
done
cp -a "$D554/left4dead2/bin" "$SCRATCH/left4dead2/bin"

# Symlink remaining top-level content dirs from depot_551 (platform, hl2, left4dead2_dlc1..3, update, etc.)
for item in "$D551"/*; do
  base="$(basename "$item")"
  [ "$base" = "bin" ] && continue
  [ "$base" = "left4dead2" ] && continue
  [ -e "$SCRATCH/$base" ] && continue
  ln -s "$item" "$SCRATCH/$base"
done

# Copy only libSDL2-2.0.so.0 from depot_551 (let system libfreetype6:i386 satisfy vguimatsurface.so without legacy libpng12)
if [ -e "$D551/bin/libSDL2-2.0.so.0" ] && [ ! -e "$SCRATCH/bin/libSDL2-2.0.so.0" ]; then
  cp -a "$D551/bin/libSDL2-2.0.so.0" "$SCRATCH/bin/libSDL2-2.0.so.0"
fi

echo "550" > "$SCRATCH/steam_appid.txt"

echo "=== 2. Retail depot_554 libtogl.so hash & dynsym diff vs replacement ==="
sha256sum "$SCRATCH/bin/libtogl.so" "$REPL_TOGL"
python3 "$REPO/replacements/togl/compare_dynsym.py" "$SCRATCH/bin/libtogl.so" "$REPL_TOGL" || true

echo "=== 3. Checking ldd for retail launcher.so & shaderapidx9.so ==="
LD_LIBRARY_PATH="$SCRATCH/bin:$SCRATCH/bin/linux32" ldd "$SCRATCH/hl2_linux" "$SCRATCH/bin/launcher.so" "$SCRATCH/bin/shaderapidx9.so" "$SCRATCH/bin/libtogl.so" | grep -E "=>|not found" || true

run_client() {
  local label="$1"
  local logfile="$2"
  echo "=== Running $label ==="
  rm -f "$logfile"
  (
    cd "$SCRATCH"
    export LD_LIBRARY_PATH="$SCRATCH/bin:$SCRATCH/bin/linux32:${LD_LIBRARY_PATH:-}"
    export LIBGL_ALWAYS_SOFTWARE=1
    export SDL_AUDIODRIVER=dummy
    export SteamAppId=550
    export SteamGameId=550
    timeout --signal=TERM 30s xvfb-run -a -s "-screen 0 640x480x24" \
      ./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -condebug +map c1m1_hotel \
      > "$logfile" 2>&1
  ) || echo "Exit code ($label): $?"
  echo "--- Output ($label, first 80 lines) ---"
  head -n 80 "$logfile" || true
  if [ -f "$SCRATCH/left4dead2/console.log" ]; then
    echo "--- console.log ($label, last 60 lines) ---"
    tail -n 60 "$SCRATCH/left4dead2/console.log" || true
    mv "$SCRATCH/left4dead2/console.log" "${logfile%.log}_console.log"
  fi
}

run_client "BASELINE_RETAIL" "/var/tmp/l4d2-retail-baseline.log"

echo "=== 4. Substituting ONLY bin/libtogl.so with replacement ==="
cp -f "$REPL_TOGL" "$SCRATCH/bin/libtogl.so"
sha256sum "$SCRATCH/bin/libtogl.so"

run_client "REPLACEMENT_TOGL" "/var/tmp/l4d2-retail-replacement.log"
