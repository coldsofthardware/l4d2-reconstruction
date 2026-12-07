#!/usr/bin/env python3
"""
Automated Linux zero-retail campaign-map runtime matrix harness.

Boots official L4D2 campaign maps on isolated scratch copies of the zero-retail
Linux runtime under Xvfb, collecting per-map:
  - boot success / failure and time to 'Redownloading all lightmaps'
  - exact VScript / Squirrel error messages and counts
  - missing sound ('Failed to load sound') and asset error counts
  - crash / early-exit detection
  - director script initialization & bot/infected simulation activity
  - live 'status' (human + bots active) and 'getpos' position probe

Usage:
  python3 replacements/linux/validate_campaign_matrix_linux.py
  python3 replacements/linux/validate_campaign_matrix_linux.py --maps c1m1_hotel c2m5_concert
  python3 replacements/linux/validate_campaign_matrix_linux.py --workers 2
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE_RUNTIME = Path(os.environ.get("BASE_RUNTIME", "/var/tmp/l4d2-linux-stack18"))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", "/var/tmp/l4d2-linux-maptest"))
LOG_DIR = WORK_ROOT / "logs"

# 15 representative official L4D2 campaign maps:
# - All 5 base L4D2 campaigns: first map + finale (10 maps)
# - Key DLC + Anniversary (Last Stand) campaigns: first map + finale (5 maps)
DEFAULT_MAPS = [
    # Base L4D2 Campaign 1: Dead Center
    ("Dead Center", "c1m1_hotel", "start"),
    ("Dead Center", "c1m4_atrium", "finale"),
    # Base L4D2 Campaign 2: Dark Carnival
    ("Dark Carnival", "c2m1_highway", "start"),
    ("Dark Carnival", "c2m5_concert", "finale"),
    # Base L4D2 Campaign 3: Swamp Fever
    ("Swamp Fever", "c3m1_plankcountry", "start"),
    ("Swamp Fever", "c3m4_plantation", "finale"),
    # Base L4D2 Campaign 4: Hard Rain
    ("Hard Rain", "c4m1_milltown_a", "start"),
    ("Hard Rain", "c4m5_milltown_escape", "finale"),
    # Base L4D2 Campaign 5: The Parish
    ("The Parish", "c5m1_waterfront", "start"),
    ("The Parish", "c5m5_bridge", "finale"),
    # DLC1: The Passing
    ("The Passing", "c6m1_riverbank", "start"),
    ("The Passing", "c6m3_port", "finale"),
    # DLC2: No Mercy
    ("No Mercy", "c8m1_apartment", "start"),
    # Update (Anniversary): The Last Stand
    ("The Last Stand", "c14m1_junkyard", "start"),
    ("The Last Stand", "c14m2_lighthouse", "finale"),
]

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)


def prepare_worker_scratch(worker_id: int) -> Path:
    wdir = WORK_ROOT / f"worker_{worker_id}"
    if wdir.exists():
        shutil.rmtree(wdir)
    wdir.mkdir(parents=True)
    for item in BASE_RUNTIME.iterdir():
        if item.name == "left4dead2":
            l4d2_dst = wdir / "left4dead2"
            l4d2_dst.mkdir()
            for sub in item.iterdir():
                if sub.name in ("console.log", "cfg"):
                    continue
                (l4d2_dst / sub.name).symlink_to(sub)
            cfg_dst = l4d2_dst / "cfg"
            cfg_src = item / "cfg"
            if cfg_src.exists():
                shutil.copytree(cfg_src, cfg_dst)
            else:
                cfg_dst.mkdir()
            (cfg_dst / "autoexec.cfg").write_text(
                'bind "F6" "status"\n'
                'bind "F7" "getpos"\n'
            )
        else:
            (wdir / item.name).symlink_to(item)
    return wdir


def xdo(disp: str, *args: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = disp
    r = subprocess.run(["xdotool", *args], env=env, capture_output=True, text=True, timeout=10)
    return r.stdout.strip()


def run_single_map(worker_id: int, campaign: str, map_name: str, role: str, timeout_s: float) -> dict:
    disp = f":{80 + worker_id}"
    lock_file = Path(f"/tmp/.X{80 + worker_id}-lock")
    if lock_file.exists():
        try:
            lock_file.unlink()
        except OSError:
            pass

    wdir = prepare_worker_scratch(worker_id)
    con_log = wdir / "left4dead2" / "console.log"
    if con_log.exists():
        con_log.unlink()
    tmp_dir = WORK_ROOT / f"tmp_{worker_id}_{map_name}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stdout_log = LOG_DIR / f"{map_name}.stdout.log"

    xvfb = subprocess.Popen(
        ["Xvfb", disp, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    proc = None
    t0 = time.time()
    load_sec = None
    boot_ok = False
    crashed = False
    exit_code = None

    try:
        time.sleep(1.0)
        env = os.environ.copy()
        env.update({
            "DISPLAY": disp,
            "LD_LIBRARY_PATH": f"{wdir}/bin:{wdir}",
            "SDL_AUDIODRIVER": "dummy",
            "L4D2_STEAM_ID": str(76561198000000100 + worker_id),
            "L4D2_PLAYER_NAME": f"LinuxMap{worker_id}",
            "TMPDIR": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "TMP": str(tmp_dir),
        })
        cmd = [
            str(wdir / "hl2_linux"),
            "-game", "left4dead2",
            "-sw", "-w", "800", "-h", "600",
            "-novid", "-condebug", "-insecure", "-nomouse",
            "-hostport", str(27115 + worker_id * 10),
            "-clientport", str(27105 + worker_id * 10),
            "+map", map_name,
        ]
        with open(stdout_log, "w") as out_f:
            proc = subprocess.Popen(cmd, cwd=str(wdir), env=env, stdout=out_f, stderr=subprocess.STDOUT)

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
                time.sleep(1.5)

            if boot_ok and proc.poll() is None:
                # Let director scripts, mapspawn, bots, and NextBot tickrate settle
                time.sleep(6.0)
                # Click center to dismiss pause/intro if needed and probe status + getpos
                try:
                    xdo(disp, "mousemove", "--sync", "400", "300")
                    xdo(disp, "click", "1")
                    time.sleep(2.0)
                    xdo(disp, "key", "--delay", "120", "F6")
                    time.sleep(1.0)
                    xdo(disp, "key", "--delay", "120", "F7")
                    time.sleep(2.0)
                except Exception:
                    pass
                if proc.poll() is not None:
                    crashed = True
                    exit_code = proc.returncode
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        xvfb.terminate()
        try:
            xvfb.wait(timeout=3)
        except subprocess.TimeoutExpired:
            xvfb.kill()

    con_text = con_log.read_text(errors="ignore") if con_log.exists() else ""
    (LOG_DIR / f"{map_name}.console.log").write_text(con_text)

    # Extract VScript errors with context
    lines = con_text.splitlines()
    vscript_errs = []
    for i, ln in enumerate(lines):
        if VSCRIPT_ERR_RE.search(ln):
            ctx = ln.strip()
            if "AN ERROR HAS OCCURED" in ln and i + 1 < len(lines):
                ctx += " | " + lines[i + 1].strip()
            vscript_errs.append(ctx)

    snd_errs = [ln.strip() for ln in lines if "Failed to load sound" in ln]
    asset_errs = [
        ln.strip() for ln in lines
        if any(k in ln for k in ("Missing map", "Failed to load models/", "Error: Material \""))
    ]
    director_scripts = [ln.strip() for ln in lines if "VSCRIPT: Running" in ln]
    nextbot_active = any("NextBot tickrate" in ln or "Initiating" in ln for ln in lines)
    bots_active = len([ln for ln in lines if "BOT active" in ln])
    humans_active = len([ln for ln in lines if "STEAM_1:" in ln and "active" in ln])
    pos_matches = re.findall(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", con_text)
    last_pos = tuple(round(float(x), 1) for x in pos_matches[-1]) if pos_matches else None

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
        "missing_asset_count": len(asset_errs),
        "director_scripts": director_scripts[:6],
        "nextbot_active": nextbot_active,
        "humans_active": humans_active,
        "bots_active": bots_active,
        "pos": last_pos,
    }
    status_str = "PASS" if (boot_ok and not crashed and len(vscript_errs) == 0 and len(snd_errs) == 0) else "ISSUE"
    print(
        f"[{status_str}] {map_name:22s} ({campaign:14s}/{role:6s}) "
        f"boot={boot_ok} t={load_sec}s vscript_err={len(vscript_errs)} "
        f"snd_err={len(snd_errs)} bots={bots_active} humans={humans_active} "
        f"nextbot={nextbot_active} pos={last_pos}",
        flush=True,
    )
    if vscript_errs:
        for e in vscript_errs[:5]:
            print(f"    VSCRIPT_ERR: {e}", flush=True)
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", nargs="*", help="Subset of map names to run")
    ap.add_argument("--workers", type=int, default=2, help="Parallel Xvfb workers")
    ap.add_argument("--timeout", type=float, default=180.0, help="Per-map boot timeout in seconds")
    args = ap.parse_args()

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if args.maps:
        known = {m: (c, r) for c, m, r in DEFAULT_MAPS}
        targets = [(known.get(m, ("Custom", "map"))[0], m, known.get(m, ("Custom", "map"))[1]) for m in args.maps]
    else:
        targets = DEFAULT_MAPS

    print(f"[matrix] Running {len(targets)} official L4D2 campaign maps with {args.workers} parallel workers...", flush=True)
    # Proper worker-slot pool so each Xvfb display (:80, :81, ...) is exclusive
    import queue
    slot_q: queue.Queue[int] = queue.Queue()
    for w in range(args.workers):
        slot_q.put(w)

    def _run_with_slot(camp: str, m: str, role: str) -> dict:
        slot = slot_q.get()
        try:
            return run_single_map(slot, camp, m, role, args.timeout)
        finally:
            slot_q.put(slot)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        ordered = [ex.submit(_run_with_slot, c, m, r) for c, m, r in targets]
        results = [f.result() for f in ordered]

    summary_path = WORK_ROOT / "matrix_results.json"
    summary_path.write_text(json.dumps(results, indent=2))
    print(f"\n[matrix] Saved JSON results to {summary_path}", flush=True)
    total = len(results)
    booted = sum(1 for r in results if r["boot_ok"] and not r["crashed"])
    clean_vs = sum(1 for r in results if r["vscript_err_count"] == 0)
    clean_snd = sum(1 for r in results if r["missing_sound_count"] == 0)
    print(f"[matrix] Summary: booted={booted}/{total}, zero_vscript_err={clean_vs}/{total}, zero_snd_err={clean_snd}/{total}", flush=True)


if __name__ == "__main__":
    main()
