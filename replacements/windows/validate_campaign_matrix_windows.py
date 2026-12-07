#!/usr/bin/env python3
"""
Automated Windows zero-retail campaign-map runtime matrix harness.

Boots the same 15 representative official L4D2 campaign maps on the zero-retail
Windows scratch runtime (%TEMP%\\l4d2-win-scratch-rt), collecting per-map:
  - boot success / failure and time to 'Redownloading all lightmaps'
  - exact VScript / Squirrel error messages and counts
  - missing sound ('Failed to load sound') error counts
  - crash / early-exit detection
  - director script initialization & NextBot simulation activity
  - live 32-bit Toolhelp module audit (0 retail depot_551 / Miles / CEF / Bink hits)

Usage:
  python replacements/windows/validate_campaign_matrix_windows.py
  python replacements/windows/validate_campaign_matrix_windows.py --maps c2m5_concert c14m1_junkyard
"""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
import re
import subprocess
import time
from pathlib import Path

SCRATCH_RT = Path(os.environ.get("SCRATCH_RT", os.path.expandvars(r"%TEMP%\l4d2-win-scratch-rt")))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", os.path.expandvars(r"%TEMP%\l4d2-win-maptest")))
LOG_DIR = WORK_ROOT / "logs"

DEFAULT_MAPS = [
    ("Dead Center", "c1m1_hotel", "start"),
    ("Dead Center", "c1m4_atrium", "finale"),
    ("Dark Carnival", "c2m1_highway", "start"),
    ("Dark Carnival", "c2m5_concert", "finale"),
    ("Swamp Fever", "c3m1_plankcountry", "start"),
    ("Swamp Fever", "c3m4_plantation", "finale"),
    ("Hard Rain", "c4m1_milltown_a", "start"),
    ("Hard Rain", "c4m5_milltown_escape", "finale"),
    ("The Parish", "c5m1_waterfront", "start"),
    ("The Parish", "c5m5_bridge", "finale"),
    ("The Passing", "c6m1_riverbank", "start"),
    ("The Passing", "c6m3_port", "finale"),
    ("No Mercy", "c8m1_apartment", "start"),
    ("The Last Stand", "c14m1_junkyard", "start"),
    ("The Last Stand", "c14m2_lighthouse", "finale"),
]

# Remaining 42 intermediate and DLC official L4D2 campaign maps (57 total with DEFAULT_MAPS)
REMAINING_MAPS = [
    ("Dead Center", "c1m2_streets", "mid"),
    ("Dead Center", "c1m3_mall", "mid"),
    ("Dark Carnival", "c2m2_fairgrounds", "mid"),
    ("Dark Carnival", "c2m3_coaster", "mid"),
    ("Dark Carnival", "c2m4_barns", "mid"),
    ("Swamp Fever", "c3m2_swamp", "mid"),
    ("Swamp Fever", "c3m3_shantytown", "mid"),
    ("Hard Rain", "c4m2_sugarmill_a", "mid"),
    ("Hard Rain", "c4m3_sugarmill_b", "mid"),
    ("Hard Rain", "c4m4_milltown_b", "mid"),
    ("The Parish", "c5m2_park", "mid"),
    ("The Parish", "c5m3_cemetery", "mid"),
    ("The Parish", "c5m4_quarter", "mid"),
    ("The Passing", "c6m2_bedlam", "mid"),
    ("The Sacrifice", "c7m1_docks", "start"),
    ("The Sacrifice", "c7m2_barge", "mid"),
    ("The Sacrifice", "c7m3_port", "finale"),
    ("No Mercy", "c8m2_subway", "mid"),
    ("No Mercy", "c8m3_sewers", "mid"),
    ("No Mercy", "c8m4_interior", "mid"),
    ("No Mercy", "c8m5_rooftop", "finale"),
    ("Crash Course", "c9m1_alleys", "start"),
    ("Crash Course", "c9m2_lots", "finale"),
    ("Death Toll", "c10m1_caves", "start"),
    ("Death Toll", "c10m2_drainage", "mid"),
    ("Death Toll", "c10m3_ranchhouse", "mid"),
    ("Death Toll", "c10m4_mainstreet", "mid"),
    ("Death Toll", "c10m5_houseboat", "finale"),
    ("Dead Air", "c11m1_greenhouse", "start"),
    ("Dead Air", "c11m2_offices", "mid"),
    ("Dead Air", "c11m3_garage", "mid"),
    ("Dead Air", "c11m4_terminal", "mid"),
    ("Dead Air", "c11m5_runway", "finale"),
    ("Blood Harvest", "c12m1_hilltop", "start"),
    ("Blood Harvest", "c12m2_traintunnel", "mid"),
    ("Blood Harvest", "c12m3_bridge", "mid"),
    ("Blood Harvest", "c12m4_barn", "mid"),
    ("Blood Harvest", "c12m5_cornfield", "finale"),
    ("Cold Stream", "c13m1_alpinecreek", "start"),
    ("Cold Stream", "c13m2_southpinestream", "mid"),
    ("Cold Stream", "c13m3_memorialbridge", "mid"),
    ("Cold Stream", "c13m4_cutthroatcreek", "finale"),
]

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

ALLOWED_GAME_BINS = {
    "left4dead2.exe", "launcher.dll", "tier0.dll", "vstdlib.dll", "steam_api.dll",
    "filesystem_stdio.dll", "engine.dll", "inputsystem.dll", "materialsystem.dll",
    "datacache.dll", "studiorender.dll", "vphysics.dll", "vguimatsurface.dll",
    "vgui2.dll", "shaderapidx9.dll", "shaderapiempty.dll", "stdshader_dx9.dll",
    "stdshader_dbg.dll", "soundemittersystem.dll", "scenefilecache.dll", "localize.dll", "gameui.dll",
    "vscript.dll", "matchmaking.dll", "valve_avi.dll", "unicode.dll",
    "vaudio_miles.dll", "vaudio_speex.dll", "server.dll", "client.dll",
    "rdynamic.dll", "video_services.dll",
}
RETAIL_FORBIDDEN = {
    "mss32.dll", "mssmp3.asi", "mssvoice.asi", "mssdolby.flt", "mssds3d.flt",
    "mssdsp.flt", "msseax.flt", "msssrs.flt",
    "chromehtml.dll", "libcef.dll", "icudt.dll", "icudt42.dll",
    "binkw32.dll", "steamclient.dll", "tier0_s.dll", "vstdlib_s.dll",
}

TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * 256),
        ("szExePath", wintypes.WCHAR * 260),
    ]


def audit_modules_win32(pid: int) -> dict:
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap in (0, -1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return {"total": 0, "game": 0, "retail": ["snapshot_failed"]}
    mods = []
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        if k32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                mods.append((me.szModule.lower(), me.szExePath))
                if not k32.Module32NextW(snap, ctypes.byref(me)):
                    break
    finally:
        k32.CloseHandle(snap)

    rt_prefix = str(SCRATCH_RT).lower()
    game_mods = []
    retail_hits = []
    for name, path in mods:
        pl = path.lower()
        if name in RETAIL_FORBIDDEN:
            retail_hits.append(path)
        elif pl.startswith(rt_prefix):
            game_mods.append(name)
            if name not in ALLOWED_GAME_BINS:
                retail_hits.append(path)
    return {"total": len(mods), "game": len(game_mods), "retail": retail_hits}


def run_single_map(campaign: str, map_name: str, role: str, timeout_s: float) -> dict:
    con_log = SCRATCH_RT / "left4dead2" / "console.log"
    if con_log.exists():
        try:
            con_log.unlink()
        except OSError:
            pass

    env = os.environ.copy()
    env["L4D2_STEAM_ID"] = "76561198000000101"
    env["L4D2_PLAYER_NAME"] = "WinMapTest"

    cmd = [
        str(SCRATCH_RT / "left4dead2.exe"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-insecure", "-nomouse", "-multirun",
        "+map", map_name,
    ]
    t0 = time.time()
    load_sec = None
    boot_ok = False
    crashed = False
    exit_code = None
    audit = {"total": 0, "game": 0, "retail": []}

    proc = subprocess.Popen(cmd, cwd=str(SCRATCH_RT), env=env)
    try:
        while time.time() - t0 < timeout_s:
            if proc.poll() is not None:
                crashed = True
                exit_code = proc.returncode
                break
            if con_log.exists():
                txt = con_log.read_text(errors="ignore")
                if "Redownloading all lightmaps" in txt:
                    boot_ok = True
                    load_sec = round(time.time() - t0, 1)
                    break
            time.sleep(1.0)

        if boot_ok and proc.poll() is None:
            time.sleep(6.0)
            if proc.poll() is None:
                audit = audit_modules_win32(proc.pid)
            else:
                crashed = True
                exit_code = proc.returncode
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        time.sleep(1.0)

    con_text = con_log.read_text(errors="ignore") if con_log.exists() else ""
    (LOG_DIR / f"{map_name}.console.log").write_text(con_text, encoding="utf-8", errors="ignore")

    lines = con_text.splitlines()
    vscript_errs = []
    for i, ln in enumerate(lines):
        if VSCRIPT_ERR_RE.search(ln):
            ctx = ln.strip()
            if "AN ERROR HAS OCCURED" in ln and i + 1 < len(lines):
                ctx += " | " + lines[i + 1].strip()
            vscript_errs.append(ctx)

    snd_errs = [ln.strip() for ln in lines if "Failed to load sound" in ln]
    director_scripts = [ln.strip() for ln in lines if "VSCRIPT: Running" in ln]
    anv_active = any("anv_mapfixes" in ln or "mapspawn" in ln for ln in lines)
    nextbot_active = any("NextBot tickrate" in ln or "Initiating" in ln for ln in lines)

    result = {
        "campaign": campaign,
        "map": map_name,
        "role": role,
        "boot_ok": boot_ok,
        "crashed": crashed,
        "exit_code": exit_code,
        "load_sec": load_sec,
        "vscript_err_count": len(vscript_errs),
        "vscript_errors": vscript_errs[:10],
        "missing_sound_count": len(snd_errs),
        "missing_sounds": snd_errs[:5],
        "director_scripts": director_scripts[:6],
        "anv_or_mapspawn_active": anv_active,
        "nextbot_active": nextbot_active,
        "toolhelp_total": audit["total"],
        "toolhelp_game": audit["game"],
        "toolhelp_retail": audit["retail"],
    }
    status_str = "PASS" if (boot_ok and not crashed and len(vscript_errs) == 0 and len(snd_errs) == 0 and len(audit["retail"]) == 0) else "ISSUE"
    print(
        f"[{status_str}] {map_name:22s} ({campaign:14s}/{role:6s}) "
        f"boot={boot_ok} t={load_sec}s vscript_err={len(vscript_errs)} "
        f"snd_err={len(snd_errs)} nextbot={nextbot_active} anv={anv_active} "
        f"mods={audit['total']}(game={audit['game']},retail={len(audit['retail'])})",
        flush=True,
    )
    if vscript_errs:
        for e in vscript_errs[:5]:
            print(f"    VSCRIPT_ERR: {e}", flush=True)
    if snd_errs:
        for e in snd_errs[:3]:
            print(f"    SND_ERR: {e}", flush=True)
    if audit["retail"]:
        print(f"    RETAIL_HITS: {audit['retail']}", flush=True)
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", nargs="*", help="Subset of map names to run")
    ap.add_argument("--remaining", action="store_true", help="Run the 42 remaining intermediate/DLC campaign maps")
    ap.add_argument("--all", action="store_true", help="Run all 57 playable official L4D2 campaign maps")
    ap.add_argument("--timeout", type=float, default=90.0, help="Per-map boot timeout in seconds")
    args = ap.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if args.maps:
        known = {m: (c, r) for c, m, r in (DEFAULT_MAPS + REMAINING_MAPS)}
        targets = [(known.get(m, ("Custom", "map"))[0], m, known.get(m, ("Custom", "map"))[1]) for m in args.maps]
    elif args.all:
        targets = DEFAULT_MAPS + REMAINING_MAPS
    elif args.remaining:
        targets = REMAINING_MAPS
    else:
        targets = DEFAULT_MAPS

    print(f"[win-matrix] Running {len(targets)} official L4D2 campaign maps on {SCRATCH_RT}...", flush=True)
    results = [run_single_map(c, m, r, args.timeout) for c, m, r in targets]

    summary_path = WORK_ROOT / "matrix_results.json"
    summary_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    total = len(results)
    booted = sum(1 for r in results if r["boot_ok"] and not r["crashed"])
    clean_vs = sum(1 for r in results if r["vscript_err_count"] == 0)
    clean_snd = sum(1 for r in results if r["missing_sound_count"] == 0)
    clean_rt = sum(1 for r in results if len(r["toolhelp_retail"]) == 0)
    print(f"\n[win-matrix] Summary: booted={booted}/{total}, zero_vscript_err={clean_vs}/{total}, zero_snd_err={clean_snd}/{total}, zero_retail={clean_rt}/{total}", flush=True)


if __name__ == "__main__":
    main()
