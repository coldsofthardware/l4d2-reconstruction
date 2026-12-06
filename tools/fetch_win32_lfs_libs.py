#!/usr/bin/env python3
"""Download only the Windows x86 .lib Git LFS objects needed for the L4D2 build."""

import concurrent.futures
import json
import os
import sys
import urllib.request

LFS_BATCH_URL = "https://github.com/3kh0/left-4-dead-2.git/info/lfs/objects/batch"

INCLUDE_PREFIXES = (
    "dx9sdk/lib/",
    "engine/voice_codecs/speex/",
    "lib/win32/release/",
    "lib/common/zlib/",
    "lib/common/libpng/",
    "lib/common/vc7/",
    "lib/common/vc8/",
    "lib/common/cairo/",
    "tier0/DESKey/",
)

INCLUDE_EXACT = {
    "lib/public/socketlib.lib",
    "lib/public/vpklib.lib",
    "lib/common/Steam.lib",
    "lib/common/binkw32.lib",
    "lib/common/blobulator.lib",
    "lib/common/bzip2.lib",
    "lib/common/expdlln.lib",
    "lib/common/fileextd.lib",
    "lib/common/jpeglib.lib",
    "lib/common/lgLcd.lib",
    "lib/common/libclient.lib",
    "lib/common/librpc.lib",
    "lib/common/libsupp.lib",
    "lib/common/lua.lib",
    "lib/common/mss32.lib",
    "lib/common/mxtoolkitwin32.lib",
    "lib/common/parsifal.lib",
    "lib/common/sqlwrapper.lib",
    "lib/common/trktooln.lib",
    "lib/common/unicows.lib",
    "lib/common/vtuneapi.lib",
    "lib/public/SDL2.lib",
    "lib/public/ati_compress_mt_vc8.lib",
    "lib/public/nvtc.lib",
    "lib/public/nvtristrip.lib",
    "lib/public/npsclient.lib",
    "lib/public/steam_api.lib",
    "lib/public/unitlib.lib",
    "utils/vmpi/ZLib.lib",
}


def find_pointers(root: str):
    ptrs = []
    for dp, _, fn in os.walk(root):
        if ".git" in dp.split(os.sep):
            continue
        for f in fn:
            if not f.lower().endswith(".lib"):
                continue
            fp = os.path.join(dp, f)
            rel = os.path.relpath(fp, root).replace("\\", "/")
            if not (rel in INCLUDE_EXACT or any(rel.startswith(p) for p in INCLUDE_PREFIXES)):
                continue
            with open(fp, "rb") as fh:
                raw = fh.read(256)
            if not raw.startswith(b"version https://git-lfs"):
                continue
            oid, sz = None, None
            for line in raw.decode("utf-8", errors="ignore").splitlines():
                if line.startswith("oid sha256:"):
                    oid = line.split(":", 1)[1].strip()
                elif line.startswith("size "):
                    sz = int(line.split()[1])
            if oid and sz:
                ptrs.append((rel, fp, oid, sz))
    return ptrs


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <source_root>", file=sys.stderr)
        sys.exit(2)
    root = os.path.abspath(sys.argv[1])
    ptrs = find_pointers(root)
    if not ptrs:
        print("No unresolved required Windows LFS .lib pointers found.")
        return

    total_mib = sum(x[3] for x in ptrs) / (1024 * 1024)
    print(f"Fetching {len(ptrs)} Windows LFS .lib files ({total_mib:.2f} MiB)...")

    payload = json.dumps({
        "operation": "download",
        "transfers": ["basic"],
        "objects": [{"oid": oid, "size": sz} for _, _, oid, sz in ptrs],
    }).encode("utf-8")
    req = urllib.request.Request(
        LFS_BATCH_URL,
        data=payload,
        headers={
            "Accept": "application/vnd.git-lfs+json",
            "Content-Type": "application/vnd.git-lfs+json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read().decode("utf-8"))

    href_map = {}
    for obj in resp.get("objects", []):
        dl = obj.get("actions", {}).get("download", {})
        if "href" in dl:
            href_map[obj["oid"]] = (dl["href"], dl.get("header", {}))

    def fetch_one(item):
        rel, fp, oid, sz = item
        if oid not in href_map:
            return (rel, False, "missing download href in batch response")
        href, hdrs = href_map[oid]
        req2 = urllib.request.Request(href, headers=hdrs)
        with urllib.request.urlopen(req2, timeout=120) as r2:
            data = r2.read()
        if len(data) != sz:
            return (rel, False, f"size mismatch {len(data)} != {sz}")
        tmp = fp + ".tmp"
        with open(tmp, "wb") as out:
            out.write(data)
        os.replace(tmp, fp)
        return (rel, True, len(data))

    ok, fail = 0, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for rel, success, info in ex.map(fetch_one, ptrs):
            if success:
                ok += 1
            else:
                fail.append((rel, info))

    print(f"Done: {ok} downloaded, {len(fail)} failed.")
    for rel, info in fail:
        print(f"  FAIL: {rel}: {info}", file=sys.stderr)
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
