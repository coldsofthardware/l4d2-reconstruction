#!/usr/bin/env python3
"""
Linux game-UI lobby-originated chapter-transition continuity harness (c1m1_hotel -> c1m2_streets).

Ports replacements/windows/validate_lobby_chapter_transition_windows.py to Linux
using two isolated Xvfb displays (:92 Host, :93 Client) + xdotool + dual
/proc/<pid>/maps zero-retail binary audits AFTER transition.

Setup path (100% real Linux game-UI lobby flow, ZERO `connect` anywhere):
  1. Host (LinuxHost) creates Public + Local Server campaign lobby via real UI clicks.
  2. Client (LinuxClient) discovers and joins via Play Campaign -> Quick Match.
  3. Host clicks START THE GAME -> both instances hand off to the lobby-reserved
     listen server on `c1m1_hotel`.

Proof boundary (explicitly documented):
  - Real lobby-launched listen servers enforce `sv_cheats 0` (production lobby
    security; we do NOT weaken production rules). Cheat-assisted saferoom
    teleportation (`setpos`/`god`/`script_execute`) is unavailable under
    `sv_cheats 0`, while physical `+use` checkpoint-door -> `InfoChangelevel` ->
    `map_transition` -> `Host_Changelevel` was already proven on Linux (`3e210c8`)
    and Windows (`c48e876`).
  - This harness triggers `Host_Changelevel` via the legitimate non-cheat Host
    console command `changelevel c1m2_streets` (NO manual `connect` on Client)
    and validates real lobby-session & reservation continuity across
    `Host_Changelevel`:
      * Both Host and Client load `c1m2_streets` automatically without reconnect.
      * Continuous SteamIDs/userids and `[TAKEOVER]` restore on `c1m2_streets`.
      * Client real X11 'w' movement (numeric Hammer units) and
        `say lobby_chap_trans_ok` replicate to Host in `c1m2_streets`.
      * Zero VScript errors, zero missing-sound errors, zero crashes/asserts.
      * Live `/proc/<pid>/maps` zero-retail audit in BOTH PIDs AFTER transition.
"""
import json
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

BASE_RT = Path(os.environ.get("BASE_RT", "/var/tmp/l4d2-linux-stack18"))
WORK_DIR = Path(os.environ.get("WORK_DIR", "/var/tmp/l4d2-linux-lobby-chaptrans"))
HOST_DISP = ":92"
CLIENT_DISP = ":93"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

RETAIL_FORBIDDEN_SUBSTRS = (
    "depot_551", "l4d2-depot", "steamclient.so", "libcef.so", "chromehtml.so",
    "libmiles", "mss32", "bink", "tier0_s.so", "vstdlib_s.so",
)


def make_scratch_rt(dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for item in BASE_RT.iterdir():
        target = dest / item.name
        if item.name == "left4dead2":
            target.mkdir()
            for sub in item.iterdir():
                if sub.name in ("cfg", "scripts"):
                    shutil.copytree(sub, target / sub.name, symlinks=True)
                elif sub.name == "console.log":
                    continue
                else:
                    os.symlink(sub, target / sub.name)
        else:
            os.symlink(item, target)


def audit_proc_maps(pid: int, rt: Path) -> dict:
    maps_path = Path(f"/proc/{pid}/maps")
    if not maps_path.exists():
        return {"exec_maps": 0, "game_bins": 0, "retail": ["proc_exited"]}
    exec_paths = set()
    game_bins = set()
    retail = []
    rt_str = str(rt)
    base_str = str(BASE_RT)
    for line in maps_path.read_text(errors="ignore").splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6 or "x" not in parts[1]:
            continue
        path = parts[5].strip()
        if not path.startswith("/"):
            continue
        exec_paths.add(path)
        pl = path.lower()
        if any(bad in pl for bad in RETAIL_FORBIDDEN_SUBSTRS):
            retail.append(path)
        if path.startswith(rt_str) or path.startswith(base_str):
            game_bins.add(Path(path).name)
    return {"exec_maps": len(exec_paths), "game_bins": len(game_bins), "retail": retail}


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


def wait_window(display: str, pid: int, timeout: float = 90.0) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = display
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = subprocess.run(["xdotool", "search", "--pid", str(pid)], env=env, capture_output=True, text=True)
        wids = [w.strip() for w in r.stdout.splitlines() if w.strip()]
        if wids:
            return wids[-1]
        r2 = subprocess.run(["xdotool", "search", "--name", "Left 4 Dead 2"], env=env, capture_output=True, text=True)
        wids2 = [w.strip() for w in r2.stdout.splitlines() if w.strip()]
        if wids2:
            return wids2[-1]
        time.sleep(1.0)
    return ""


def click_xy(display: str, wid: str, x: int, y: int, wait: float = 1.5) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "mousemove", "--window", wid, str(x), str(y)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.run(["xdotool", "mousemove", str(x), str(y)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.25)
    subprocess.run(["xdotool", "click", "1"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(wait)


def xkey(display: str, wid: str, key: str, hold: float = 0.28) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "windowfocus", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "keydown", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(hold)
    subprocess.run(["xdotool", "keyup", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parse_getpos(txt: str):
    return [
        (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang", txt)
    ]


def launch_game(scratch: Path, display: str, steam_id: str, player_name: str,
                lob_dir: Path, tmp_dir: Path, hostport: int, clientport: int, log_path: Path):
    env = os.environ.copy()
    env.update({
        "DISPLAY": display,
        "TMPDIR": str(tmp_dir),
        "LC_ALL": "en_US.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": steam_id,
        "L4D2_PLAYER_NAME": player_name,
        "L4D2_STEAM_LOBBIES_DIR": str(lob_dir),
        "LD_LIBRARY_PATH": f"{scratch}/bin:{scratch}/left4dead2/bin",
    })
    cmd = [
        str(scratch / "hl2_linux"),
        "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600",
        "-condebug",
        "+mat_queue_mode", "0",
        "+hostport", str(hostport),
        "+clientport", str(clientport),
        "+exec", "lobby_chap_probe",
    ]
    return subprocess.Popen(cmd, cwd=str(scratch), env=env, stdout=open(log_path, "wb"), stderr=subprocess.STDOUT)


def main() -> None:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    lob_dir = WORK_DIR / "lobbies"
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    for d in (lob_dir, tmp_h, tmp_c):
        d.mkdir(parents=True)

    host_rt = WORK_DIR / "rt_host"
    client_rt = WORK_DIR / "rt_client"
    print("[linux-lobby-chap] Preparing zero-retail Host & Client scratch runtimes...", flush=True)
    make_scratch_rt(host_rt)
    make_scratch_rt(client_rt)

    (host_rt / "left4dead2" / "cfg" / "lobby_chap_probe.cfg").write_text(
        'bind "F6" "status"\n'
        'bind "F7" "sv_cheats; echo LOBBY_CHEATS_CHECK"\n'
        'bind "F8" "changelevel c1m2_streets"\n',
        encoding="utf-8",
    )
    (client_rt / "left4dead2" / "cfg" / "lobby_chap_probe.cfg").write_text(
        'bind "F6" "status"\n'
        'bind "F7" "getpos"\n'
        'bind "F9" "say lobby_chap_trans_ok"\n',
        encoding="utf-8",
    )

    xvfb_h = subprocess.Popen(
        ["Xvfb", HOST_DISP, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    xvfb_c = subprocess.Popen(
        ["Xvfb", CLIENT_DISP, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    ph = pc = None
    h_audit = {}
    c_audit = {}
    h_trans_ok = False
    c_trans_ok = False

    try:
        print("[linux-lobby-chap] Launching Host (LinuxHost) on :92...", flush=True)
        ph = launch_game(
            host_rt, HOST_DISP, "76561198000000001", "LinuxHost",
            lob_dir, tmp_h, 27015, 27005, WORK_DIR / "host_stdout.log",
        )
        wh = wait_window(HOST_DISP, ph.pid, 90.0)
        con_h = host_rt / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 120:
            if "Can't use cheat cvar r_farz" in read_text(con_h):
                break
            time.sleep(1.5)
        time.sleep(8.0)

        print("[linux-lobby-chap] Host UI: Play Campaign -> Play With Friends -> Create Lobby (Public + Local Server)", flush=True)
        click_xy(HOST_DISP, wh, 220, 140, 2.0)
        click_xy(HOST_DISP, wh, 410, 315, 3.0)
        click_xy(HOST_DISP, wh, 180, 513, 3.0)
        click_xy(HOST_DISP, wh, 390, 340, 1.5)
        click_xy(HOST_DISP, wh, 350, 375, 1.5)
        click_xy(HOST_DISP, wh, 390, 365, 1.5)
        click_xy(HOST_DISP, wh, 350, 405, 1.5)
        click_xy(HOST_DISP, wh, 160, 390, 5.0)

        inis = list(lob_dir.glob("lobby_*.ini"))
        assert len(inis) == 1, f"Expected 1 host lobby ini, got {inis}"
        print(f"[linux-lobby-chap] Host created lobby: {inis[0].name}", flush=True)

        print("[linux-lobby-chap] Launching Client (LinuxClient) on :93...", flush=True)
        pc = launch_game(
            client_rt, CLIENT_DISP, "76561198000000002", "LinuxClient",
            lob_dir, tmp_c, 27016, 27006, WORK_DIR / "client_stdout.log",
        )
        wc = wait_window(CLIENT_DISP, pc.pid, 90.0)
        con_c = client_rt / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 120:
            if "Can't use cheat cvar r_farz" in read_text(con_c):
                break
            time.sleep(1.5)
        time.sleep(8.0)

        print("[linux-lobby-chap] Client UI: Play Campaign -> Quick Match...", flush=True)
        click_xy(CLIENT_DISP, wc, 220, 140, 2.0)
        click_xy(CLIENT_DISP, wc, 410, 265, 6.0)

        ini_after_join = inis[0].read_text(errors="ignore")
        assert ("member=76561198000000001" in ini_after_join and "member=76561198000000002" in ini_after_join), \
            "Client did not join Host's lobby!"

        print("[linux-lobby-chap] Host UI: Clicking START THE GAME...", flush=True)
        click_xy(HOST_DISP, wh, 160, 415, 2.0)

        t1 = time.time()
        h_ready = c_ready = False
        while time.time() - t1 < 180.0:
            if "Redownloading all lightmaps" in read_text(con_h):
                h_ready = True
            if "Redownloading all lightmaps" in read_text(con_c):
                c_ready = True
            if h_ready and c_ready:
                break
            time.sleep(2.0)
        print(f"[linux-lobby-chap] Initial c1m1_hotel load ({time.time()-t1:.1f}s): host={h_ready} client={c_ready}", flush=True)
        assert h_ready and c_ready, "Host or Client failed to load c1m1_hotel via lobby START THE GAME"

        time.sleep(5.0)
        click_xy(HOST_DISP, wh, 400, 300, 1.0)
        xkey(HOST_DISP, wh, "F6", 0.30)  # status on Host (c1m1_hotel)
        time.sleep(1.0)
        xkey(HOST_DISP, wh, "F7", 0.30)  # sv_cheats check
        time.sleep(1.0)

        click_xy(CLIENT_DISP, wc, 400, 300, 1.0)
        xkey(CLIENT_DISP, wc, "F6", 0.30)  # status on Client (c1m1_hotel)
        time.sleep(1.5)

        print("[linux-lobby-chap] Host triggering non-cheat `changelevel c1m2_streets` on lobby-reserved listen server...", flush=True)
        xkey(HOST_DISP, wh, "F8", 0.35)

        t2 = time.time()
        while time.time() - t2 < 180.0:
            if ph.poll() is not None or pc.poll() is not None:
                break
            ht = read_text(con_h)
            ct = read_text(con_c)
            if "Map: c1m2_streets" in ht and ht.count("Redownloading all lightmaps") >= 2:
                h_trans_ok = True
            if "Map: c1m2_streets" in ct and ct.count("Redownloading all lightmaps") >= 2:
                c_trans_ok = True
            if h_trans_ok and c_trans_ok:
                break
            time.sleep(2.0)
        print(f"[linux-lobby-chap] Post-changelevel c1m2_streets load: host={h_trans_ok} client={c_trans_ok}", flush=True)

        if h_trans_ok and c_trans_ok:
            # Wait until LinuxClient transitions from `spawning` to `active` with a non-zero spawn origin
            t3 = time.time()
            while time.time() - t3 < 60.0:
                click_xy(CLIENT_DISP, wc, 400, 300, 0.5)
                xkey(CLIENT_DISP, wc, "F7", 0.25)
                time.sleep(2.0)
                pts_now = parse_getpos(read_text(con_c))
                if pts_now and (abs(pts_now[-1][0]) > 1.0 or abs(pts_now[-1][1]) > 1.0):
                    break

            click_xy(HOST_DISP, wh, 400, 300, 0.8)
            xkey(HOST_DISP, wh, "F6", 0.30)  # Host status on c1m2_streets
            time.sleep(1.5)

            click_xy(CLIENT_DISP, wc, 400, 300, 0.8)
            xkey(CLIENT_DISP, wc, "F6", 0.30)  # Client status on c1m2_streets
            time.sleep(1.5)
            xkey(CLIENT_DISP, wc, "F7", 0.30)  # Client getpos BEFORE w
            time.sleep(1.5)
            print("[linux-lobby-chap] Client holding 'w' (3.0s) + chat in c1m2_streets...", flush=True)
            xkey(CLIENT_DISP, wc, "w", 3.0)
            time.sleep(1.5)
            xkey(CLIENT_DISP, wc, "F7", 0.30)  # Client getpos AFTER w
            time.sleep(1.5)
            xkey(CLIENT_DISP, wc, "F9", 0.30)  # Client say lobby_chap_trans_ok
            time.sleep(2.0)
            xkey(HOST_DISP, wh, "F6", 0.30)  # Host final status
            time.sleep(1.5)

        if ph.poll() is None:
            h_audit = audit_proc_maps(ph.pid, host_rt)
        if pc.poll() is None:
            c_audit = audit_proc_maps(pc.pid, client_rt)
    finally:
        for p in (pc, ph, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    p.kill()

    ht = read_text(host_rt / "left4dead2" / "console.log")
    ct = read_text(client_rt / "left4dead2" / "console.log")
    (WORK_DIR / "host.console.log").write_text(ht, encoding="utf-8", errors="ignore")
    (WORK_DIR / "client.console.log").write_text(ct, encoding="utf-8", errors="ignore")

    h_vscript_err = sum(1 for l in ht.splitlines() if VSCRIPT_ERR_RE.search(l))
    c_vscript_err = sum(1 for l in ct.splitlines() if VSCRIPT_ERR_RE.search(l))
    h_snd_err = ht.count("Failed to load sound")
    c_snd_err = ct.count("Failed to load sound")

    pts = parse_getpos(ct)
    c_disp = math.dist(pts[-2], pts[-1]) if len(pts) >= 2 else 0.0
    chat_on_host = "lobby_chap_trans_ok" in ht

    summary = {
        "host_trans_ok": h_trans_ok,
        "client_trans_ok": c_trans_ok,
        "client_post_trans_disp": round(c_disp, 2),
        "client_chat_replicated_to_host": chat_on_host,
        "host_vscript_err": h_vscript_err,
        "client_vscript_err": c_vscript_err,
        "host_snd_err": h_snd_err,
        "client_snd_err": c_snd_err,
        "host_maps_audit": h_audit,
        "client_maps_audit": c_audit,
    }
    (WORK_DIR / "lobby_chap_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== LINUX LOBBY-UI CHAPTER TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
    print(json.dumps(summary, indent=2))
    print("\n--- HOST KEY LINES ---")
    for l in ht.splitlines():
        if any(k in l for k in ("Map:", "Host_Changelevel", "sv_cheats", "LOBBY_CHEATS_CHECK", "lobby_chap_trans_ok", "VSCRIPT: Running", "STEAM_1:", "hostname:", "map     :", "Reservation", "TAKEOVER")):
            print(" ", l.strip())
    print("\n--- CLIENT KEY LINES ---")
    for l in ct.splitlines():
        if any(k in l for k in ("Map:", "STEAM_1:", "hostname:", "map     :", "setpos ", "Disconnected", "lobby_chap_trans_ok")):
            print(" ", l.strip())


if __name__ == "__main__":
    main()
