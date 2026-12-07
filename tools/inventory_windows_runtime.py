#!/usr/bin/env python3
"""Live Windows 32-bit (WOW64) runtime module & PE import inventory for L4D2 reconstruction.

Launches runtime/left4dead2.exe on +map c1m1_hotel without modifying any runtime binaries,
captures every loaded 32-bit module via CreateToolhelp32Snapshot(TH32CS_SNAPMODULE|TH32CS_SNAPMODULE32),
hashes each binary, compares against steamcmd depot_551, reads Win32 FileVersionInfo metadata,
parses direct PE import tables, and prints a structured provenance + import report.
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import struct
import subprocess
import time
from pathlib import Path

REPO = Path(r"C:\Users\Administrator\repos\l4d2-reconstruction")
RUNTIME = Path(os.environ.get("RUNTIME_DIR", str(REPO / "runtime")))
DEPOT_551 = REPO / "steamcmd" / "steamapps" / "content" / "app_550" / "depot_551"
OUT_JSON = Path(os.environ.get("TEMP", r"C:\Temp")) / "win_runtime_inventory.json"

TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE),
        ("szModule", wt.WCHAR * 256),
        ("szExePath", wt.WCHAR * 260),
    ]


def enum_modules_32(pid: int) -> list[dict]:
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.Module32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
    k32.Module32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
    k32.CloseHandle.argtypes = [wt.HANDLE]

    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap == INVALID_HANDLE_VALUE:
        raise OSError(f"CreateToolhelp32Snapshot failed: {ctypes.GetLastError()}")
    mods = []
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(me)
        if k32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                mods.append({
                    "name": me.szModule,
                    "path": me.szExePath,
                    "base_size": int(me.modBaseSize),
                })
                if not k32.Module32NextW(snap, ctypes.byref(me)):
                    break
    finally:
        k32.CloseHandle(snap)
    return mods


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pe_imports(p: Path) -> list[str]:
    """Parse IMAGE_DIRECTORY_ENTRY_IMPORT DLL names from a 32/64-bit PE file."""
    try:
        data = p.read_bytes()
    except OSError:
        return []
    if len(data) < 0x100 or data[:2] != b"MZ":
        return []
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if e_lfanew + 24 > len(data) or data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
        return []
    _, num_sections, _, _, _, opt_size, _ = struct.unpack_from("<HHIIIHH", data, e_lfanew + 4)
    opt_off = e_lfanew + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (96 if magic == 0x10B else 112)
    imp_rva, imp_size = struct.unpack_from("<II", data, dd_off + 8)
    if imp_rva == 0:
        return []
    sec_off = opt_off + opt_size
    sections = []
    for i in range(num_sections):
        so = sec_off + i * 40
        vsize, va, rsize, rptr = struct.unpack_from("<IIII", data, so + 8)
        sections.append((va, max(vsize, rsize), rptr))

    def rva_to_off(rva: int) -> int | None:
        for va, span, rptr in sections:
            if va <= rva < va + span:
                return rptr + (rva - va)
        return None

    off = rva_to_off(imp_rva)
    if off is None:
        return []
    dlls = []
    while off + 20 <= len(data):
        orig_thunk, ts, fwd, name_rva, first_thunk = struct.unpack_from("<IIIII", data, off)
        if orig_thunk == 0 and name_rva == 0 and first_thunk == 0:
            break
        noff = rva_to_off(name_rva)
        if noff is not None:
            end = data.find(b"\x00", noff)
            if end != -1:
                dlls.append(data[noff:end].decode("ascii", errors="replace"))
        off += 20
    return dlls


def get_version_info_batch(paths: list[str]) -> dict[str, dict]:
    if not paths:
        return {}
    ps = (
        "$paths = @(" + ",".join("'" + p.replace("'", "''") + "'" for p in paths) + ");"
        "$out = @{};"
        "foreach ($p in $paths) {"
        "  if (Test-Path $p) {"
        "    $vi = (Get-Item $p).VersionInfo;"
        "    $out[$p] = @{ CompanyName=$vi.CompanyName; ProductName=$vi.ProductName; FileDescription=$vi.FileDescription; FileVersion=$vi.FileVersion };"
        "  }"
        "}"
        "$out | ConvertTo-Json -Depth 3 -Compress"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=False)
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    try:
        return json.loads(res.stdout)
    except json.JSONDecodeError:
        return {}


def main() -> None:
    con_log = RUNTIME / "left4dead2" / "console.log"
    if con_log.exists():
        con_log.unlink()

    cmd = [
        str(RUNTIME / "left4dead2.exe"),
        "-windowed", "-w", "1280", "-h", "720",
        "-novid", "-condebug",
        "+mat_queue_mode", "0", "+map", "c1m1_hotel",
    ]
    print(f"[inv] Launching: {' '.join(cmd)}", flush=True)
    proc = subprocess.Popen(cmd, cwd=str(RUNTIME))
    loaded = []
    boot_marker = None
    t0 = time.time()
    try:
        while time.time() - t0 < 55.0:
            if proc.poll() is not None:
                print(f"[inv] Process exited early with code {proc.returncode}", flush=True)
                break
            if con_log.is_file():
                txt = con_log.read_text(errors="replace")
                for marker in ("Survivor unpaused the game", "Redownloading all lightmaps", "NextBot tickrate changed", "Compact freed"):
                    if marker in txt:
                        boot_marker = f"{marker} at t={time.time() - t0:.1f}s"
                        break
                if boot_marker:
                    time.sleep(3.0)
                    break
            time.sleep(1.0)
        if proc.poll() is None:
            loaded = enum_modules_32(proc.pid)
            print(f"[inv] Captured {len(loaded)} loaded modules (marker={boot_marker})", flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    # Hash depot_551 binaries for exact byte-match comparison
    depot_hashes = {}
    if DEPOT_551.is_dir():
        for ext in ("*.dll", "*.exe", "*.asi", "*.flt"):
            for f in DEPOT_551.rglob(ext):
                try:
                    depot_hashes[sha256_file(f)] = str(f.relative_to(DEPOT_551))
                except OSError:
                    pass

    rt_str = str(RUNTIME).lower()
    seen_paths = set()
    non_os_loaded = []
    os_loaded = []
    for m in loaded:
        pl = m["path"].lower()
        if pl in seen_paths:
            continue
        seen_paths.add(pl)
        if pl.startswith("c:\\windows\\"):
            os_loaded.append(m)
        else:
            p = Path(m["path"])
            h = sha256_file(p) if p.is_file() else ""
            sz = p.stat().st_size if p.is_file() else 0
            in_rt = pl.startswith(rt_str)
            rel = str(p.relative_to(RUNTIME)) if in_rt else m["path"]
            non_os_loaded.append({
                "name": m["name"],
                "rel_path": rel,
                "path": m["path"],
                "size": sz,
                "sha256": h,
                "matches_depot_551": depot_hashes.get(h),
                "imports": parse_pe_imports(p) if p.is_file() else [],
            })

    vi_map = get_version_info_batch([m["path"] for m in non_os_loaded])
    for m in non_os_loaded:
        m["version_info"] = vi_map.get(m["path"], {})

    # Also inventory non-loaded binaries present on disk in runtime/
    loaded_paths = {m["path"].lower() for m in loaded}
    disk_only = []
    for ext in ("*.dll", "*.exe", "*.asi", "*.flt"):
        for f in sorted(RUNTIME.rglob(ext)):
            if str(f).lower() in loaded_paths:
                continue
            h = sha256_file(f)
            disk_only.append({
                "rel_path": str(f.relative_to(RUNTIME)),
                "size": f.stat().st_size,
                "sha256": h,
                "matches_depot_551": depot_hashes.get(h),
            })

    report = {
        "boot_marker": boot_marker,
        "total_loaded": len(loaded),
        "os_loaded_count": len(os_loaded),
        "non_os_loaded_count": len(non_os_loaded),
        "non_os_loaded": sorted(non_os_loaded, key=lambda x: x["rel_path"].lower()),
        "disk_only_count": len(disk_only),
        "disk_only": disk_only,
    }
    OUT_JSON.write_text(json.dumps(report, indent=2))
    print(f"\n[inv] Wrote {OUT_JSON}")
    print(f"[inv] Total loaded: {len(loaded)} ({len(os_loaded)} Windows OS, {len(non_os_loaded)} non-OS); disk-only in runtime/: {len(disk_only)}\n")
    print("=== NON-OS LOADED MODULES ===")
    for m in report["non_os_loaded"]:
        src = f"DEPOT_551({m['matches_depot_551']})" if m["matches_depot_551"] else "LOCAL/REPLACEMENT"
        co = (m["version_info"].get("CompanyName") or "").strip()
        desc = (m["version_info"].get("FileDescription") or "").strip()
        non_os_imps = [i for i in m["imports"] if i.lower() not in (
            "kernel32.dll", "user32.dll", "gdi32.dll", "advapi32.dll", "shell32.dll",
            "ole32.dll", "oleaut32.dll", "ws2_32.dll", "wsock32.dll", "winmm.dll",
            "comdlg32.dll", "comctl32.dll", "version.dll", "shlwapi.dll", "imm32.dll",
            "d3d9.dll", "dsound.dll", "dinput8.dll", "dbghelp.dll", "psapi.dll",
            "iphlpapi.dll", "wininet.dll", "crypt32.dll", "rpcrt4.dll", "setupapi.dll",
            "uxtheme.dll", "msimg32.dll", "netapi32.dll", "secur32.dll", "usp10.dll",
            "winspool.drv", "opengl32.dll", "glu32.dll", "dxgi.dll", "bcrypt.dll",
            "ncrypt.dll", "avrt.dll", "dwmapi.dll", "cfgmgr32.dll", "wintrust.dll",
            "oleacc.dll", "wtsapi32.dll", "userenv.dll", "powrprof.dll",
        ) and not i.lower().startswith(("api-ms-win-", "vcruntime", "msvcp", "ucrtbase"))]
        print(f"  {m['rel_path']:38s} {m['size']:10d} B  {m['sha256'][:12]}  [{src}]  co='{co}' desc='{desc}'  non_os_imp={non_os_imps}")


if __name__ == "__main__":
    main()
