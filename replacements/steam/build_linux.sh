#!/usr/bin/env bash
set -euo pipefail

SRC_ROOT="${SRC_ROOT:-/mnt/c/Users/Administrator/repos/left-4-dead-2}"
REPO_ROOT="${REPO_ROOT:-/mnt/c/Users/Administrator/repos/l4d2-reconstruction}"
OUT_DIR="${OUT_DIR:-/var/tmp/l4d2-linux-steam}"
mkdir -p "$OUT_DIR"

echo "=== Building 32-bit Linux offline libsteam_api.so ==="
g++ -m32 -O2 -fPIC -mstackrealign -shared \
  -std=gnu++98 -fpermissive -fno-exceptions \
  -Wno-write-strings -Wno-deprecated -Wno-unknown-pragmas -Wno-unused-function -Wno-unused-variable -Wno-format \
  -DLINUX=1 -D_LINUX=1 -DPOSIX=1 -D_POSIX=1 -DGNUC=1 \
  -DSTEAM_API_EXPORTS=1 -DVERSION_SAFE_STEAM_API_INTERFACES=1 \
  -I"$SRC_ROOT/public" \
  -I"$SRC_ROOT/public/steam" \
  -I"$REPO_ROOT/replacements/steam" \
  -Wl,-soname,libsteam_api.so \
  "$REPO_ROOT/replacements/steam/steam_api_l4d2.cpp" \
  -lpthread -ldl -lm \
  -o "$OUT_DIR/libsteam_api.so"

echo "Built: $OUT_DIR/libsteam_api.so"
stat -c "Size: %s bytes" "$OUT_DIR/libsteam_api.so"
sha256sum "$OUT_DIR/libsteam_api.so"
echo "=== Exported Steam symbols ==="
nm -D --defined-only "$OUT_DIR/libsteam_api.so" | grep -E "Steam|HSteam" | wc -l
echo "=== ldd -r ==="
ldd -r "$OUT_DIR/libsteam_api.so" 2>&1 | grep -E "undefined|not found" || echo "0 unresolved symbols"
