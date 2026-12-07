#!/usr/bin/env bash
set -euo pipefail

# Assemble a scratch 18-binary source-built Linux stack:
#   bin/: libtier0.so, libvstdlib.so, libtogl.so, launcher.so, shaderapidx9.so,
#         filesystem_stdio.so, materialsystem.so, stdshader_dx9.so, engine.so,
#         inputsystem.so, studiorender.so, vgui2.so, vguimatsurface.so,
#         soundemittersystem.so, gameui.so
#   left4dead2/bin/: matchmaking.so, client.so, server.so
# Plus temporary validation-only 2013 libsteam_api.so (USE_2013_STEAM_API=1).

DEPOT_CONTENT="${DEPOT_CONTENT:-/mnt/c/Users/Administrator/repos/l4d2-reconstruction/steamcmd/steamapps/content/app_550/depot_551}"
DEPOT_AUDIO="${DEPOT_AUDIO:-/mnt/c/Users/Administrator/repos/l4d2-reconstruction/steamcmd/steamapps/content/app_550/depot_552}"
DEPOT_LINUX="${DEPOT_LINUX:-/mnt/c/Users/Administrator/repos/l4d2-reconstruction/steamcmd/steamapps/content/app_550/depot_554}"
SRC_ROOT="${SRC_ROOT:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
CORE_DIR="${CORE_DIR:-/var/tmp/l4d2-linux-core}"
TOGL_DIR="${TOGL_DIR:-/var/tmp/l4d2-togl-build}"
CONS_DIR="${CONS_DIR:-/var/tmp/l4d2-linux-consumers}"
MOD_DIR="${MOD_DIR:-/var/tmp/l4d2-linux-modules}"
ENG_DIR="${ENG_DIR:-/var/tmp/l4d2-linux-engine}"
SUP6_DIR="${SUP6_DIR:-/var/tmp/l4d2-linux-support6}"
RUNTIME4_DIR="${RUNTIME4_DIR:-/var/tmp/l4d2-linux-runtime4}"
VAUDIO_DIR="${VAUDIO_DIR:-/var/tmp/l4d2-linux-vaudio}"
GAME3_DIR="${GAME3_DIR:-/var/tmp/l4d2-linux-game3}"
STEAM_DIR="${STEAM_DIR:-/var/tmp/l4d2-linux-steam}"
SCRATCH="${SCRATCH:-/var/tmp/l4d2-linux-stack18}"
USE_REPLACEMENT_STEAM_API="${USE_REPLACEMENT_STEAM_API:-1}"
USE_2013_STEAM_API="${USE_2013_STEAM_API:-0}"
TIMEOUT_SECS="${TIMEOUT_SECS:-35}"

rm -rf "$SCRATCH"
mkdir -p "$SCRATCH/bin" "$SCRATCH/left4dead2/bin"

for item in "$DEPOT_CONTENT"/*; do
  base="$(basename "$item")"
  if [ "$base" = "left4dead2" ]; then
    mkdir -p "$SCRATCH/left4dead2"
    for sub in "$item"/*; do
      sbase="$(basename "$sub")"
      [ "$sbase" = "bin" ] && continue
      ln -s "$sub" "$SCRATCH/left4dead2/$sbase"
    done
  else
    ln -s "$item" "$SCRATCH/$base"
  fi
done

if [ -d "$DEPOT_AUDIO/left4dead2/sound" ] && [ ! -e "$SCRATCH/left4dead2/sound" ]; then
  ln -s "$DEPOT_AUDIO/left4dead2/sound" "$SCRATCH/left4dead2/sound"
fi

if [ -x "$CONS_DIR/hl2_linux" ]; then
  cp -a "$CONS_DIR/hl2_linux" "$SCRATCH/hl2_linux"
else
  cp -a "$DEPOT_LINUX/hl2_linux" "$SCRATCH/hl2_linux"
fi
chmod +x "$SCRATCH/hl2_linux"
for f in "$DEPOT_LINUX/bin"/*; do
  ln -sf "$f" "$SCRATCH/bin/$(basename "$f")"
done
for f in "$DEPOT_LINUX/left4dead2/bin"/*; do
  ln -sf "$f" "$SCRATCH/left4dead2/bin/$(basename "$f")"
done

# Substitute the 15 source-built bin/ modules
rm -f "$SCRATCH/bin/libtier0.so" "$SCRATCH/bin/libvstdlib.so" "$SCRATCH/bin/libtogl.so" \
      "$SCRATCH/bin/launcher.so" "$SCRATCH/bin/shaderapidx9.so" \
      "$SCRATCH/bin/filesystem_stdio.so" "$SCRATCH/bin/materialsystem.so" \
      "$SCRATCH/bin/stdshader_dx9.so" "$SCRATCH/bin/engine.so" \
      "$SCRATCH/bin/inputsystem.so" "$SCRATCH/bin/studiorender.so" \
      "$SCRATCH/bin/vgui2.so" "$SCRATCH/bin/vguimatsurface.so" \
      "$SCRATCH/bin/soundemittersystem.so" "$SCRATCH/bin/gameui.so" \
      "$SCRATCH/bin/valve_avi.so"

cp "$CORE_DIR/libtier0.so"          "$SCRATCH/bin/libtier0.so"
cp "$CORE_DIR/libvstdlib.so"        "$SCRATCH/bin/libvstdlib.so"
cp "$TOGL_DIR/libtogl.so"           "$SCRATCH/bin/libtogl.so"
cp "$CONS_DIR/launcher.so"          "$SCRATCH/bin/launcher.so"
cp "$CONS_DIR/shaderapidx9.so"      "$SCRATCH/bin/shaderapidx9.so"
cp "$MOD_DIR/filesystem_stdio.so"   "$SCRATCH/bin/filesystem_stdio.so"
cp "$MOD_DIR/materialsystem.so"     "$SCRATCH/bin/materialsystem.so"
cp "$MOD_DIR/stdshader_dx9.so"      "$SCRATCH/bin/stdshader_dx9.so"
cp "$MOD_DIR/valve_avi.so"          "$SCRATCH/bin/valve_avi.so"
cp "$ENG_DIR/engine.so"             "$SCRATCH/bin/engine.so"
cp "$SUP6_DIR/inputsystem.so"       "$SCRATCH/bin/inputsystem.so"
cp "$SUP6_DIR/studiorender.so"      "$SCRATCH/bin/studiorender.so"
cp "$SUP6_DIR/vgui2.so"             "$SCRATCH/bin/vgui2.so"
cp "$SUP6_DIR/vguimatsurface.so"    "$SCRATCH/bin/vguimatsurface.so"
cp "$SUP6_DIR/soundemittersystem.so" "$SCRATCH/bin/soundemittersystem.so"
cp "$SUP6_DIR/gameui.so"            "$SCRATCH/bin/gameui.so"

for m in datacache.so scenefilecache.so vscript.so vphysics.so; do
  if [ -f "$RUNTIME4_DIR/$m" ]; then
    rm -f "$SCRATCH/bin/$m"
    cp "$RUNTIME4_DIR/$m" "$SCRATCH/bin/$m"
  fi
done
for m in vaudio_speex.so vaudio_miles.so; do
  if [ -f "$VAUDIO_DIR/$m" ]; then
    rm -f "$SCRATCH/bin/$m"
    cp "$VAUDIO_DIR/$m" "$SCRATCH/bin/$m"
  fi
done
# Proprietary Miles runtime is no longer needed once vaudio_miles.so uses libmpg123
rm -f "$SCRATCH/bin/libmiles.so"

# Substitute the 3 source-built left4dead2/bin/ game modules
rm -f "$SCRATCH/left4dead2/bin/matchmaking.so" \
      "$SCRATCH/left4dead2/bin/client.so" \
      "$SCRATCH/left4dead2/bin/server.so"

cp "$GAME3_DIR/matchmaking.so"      "$SCRATCH/left4dead2/bin/matchmaking.so"
cp "$GAME3_DIR/client.so"           "$SCRATCH/left4dead2/bin/client.so"
cp "$GAME3_DIR/server.so"           "$SCRATCH/left4dead2/bin/server.so"

if [ "$USE_REPLACEMENT_STEAM_API" = "1" ]; then
  rm -f "$SCRATCH/bin/libsteam_api.so"
  cp "$STEAM_DIR/libsteam_api.so" "$SCRATCH/bin/libsteam_api.so"
  echo "Using source-built offline replacement libsteam_api.so (19-binary stack)."
elif [ "$USE_2013_STEAM_API" = "1" ]; then
  rm -f "$SCRATCH/bin/libsteam_api.so"
  cp "$SRC_ROOT/lib/public/linux32/libsteam_api.so" "$SCRATCH/bin/libsteam_api.so"
  echo "NOTE: Using temporary local 2013 libsteam_api.so for validation only."
fi

echo "=== ldd -r across all 18 source-built binaries ==="
for b in bin/libtier0.so bin/libvstdlib.so bin/libtogl.so bin/launcher.so bin/shaderapidx9.so \
         bin/filesystem_stdio.so bin/materialsystem.so bin/stdshader_dx9.so bin/engine.so \
         bin/inputsystem.so bin/studiorender.so bin/vgui2.so bin/vguimatsurface.so \
         bin/soundemittersystem.so bin/gameui.so \
         left4dead2/bin/matchmaking.so left4dead2/bin/client.so left4dead2/bin/server.so; do
  UNDEF=$(LD_LIBRARY_PATH="$SCRATCH/bin" ldd -r "$SCRATCH/$b" 2>&1 | grep -E "undefined|not found" || true)
  if [ -n "$UNDEF" ]; then
    echo "UNRESOLVED in $b:"
    echo "$UNDEF" | head -n 10
  else
    echo "OK   $b (0 unresolved)"
  fi
done

echo "=== Booting 18-binary source-built stack (timeout ${TIMEOUT_SECS}s) ==="
cd "$SCRATCH"
set +e
LD_LIBRARY_PATH="$SCRATCH/bin" LIBGL_ALWAYS_SOFTWARE=1 \
  timeout "$TIMEOUT_SECS" xvfb-run -a -s "-screen 0 640x480x24" \
  script -qec "./hl2_linux -game left4dead2 -novid -window -w 640 -h 480 -nosound -insecure -condebug +map c1m1_hotel" /dev/null \
  2>&1 | tee /var/tmp/stack18_boot.log
RC=${PIPESTATUS[0]}
set -e
echo "=== Boot exit code: $RC ==="
