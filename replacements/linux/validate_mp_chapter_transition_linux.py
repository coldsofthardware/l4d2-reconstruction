#!/usr/bin/env python3
"""
Two-instance Linux zero-retail multiplayer chapter-transition harness (c1m1_hotel -> c1m2_streets).

Ports replacements/windows/validate_mp_chapter_transition_windows.py to Linux
using two isolated Xvfb displays (:90 Host, :91 Client) + xdotool + dual
/proc/<pid>/maps zero-retail binary audits AFTER transition.

Setup path (explicitly distinguished from lobby UI):
  - Two-instance LAN direct-connect on scratch copies of /var/tmp/l4d2-linux-stack18:
      * Host:   LinuxHost   (L4D2_STEAM_ID=76561198000000101), UDP 27015/27005, +sv_lan 1 +map c1m1_hotel
      * Client: LinuxClient (L4D2_STEAM_ID=76561198000000102), UDP 27016/27006, +connect <host_ip>:27015
        (c1m1_hotel initial join only — ZERO manual `connect` after transition).

Proof boundary:
  - Cheat-assisted positioning ONLY: Host runs sv_cheats 1, god 1, sb_stop 1 and
    places all 4 survivors (LinuxHost, LinuxClient, and 2 bots) inside the
    c1m1_hotel end saferoom (c1m1_c1m2_landmark) after the chapter-1 intro
    cutscene releases.
  - Real production transition path (zero direct `changelevel`, zero manual
    reconnect):
      1. Host sends real X11 xdotool 'e' (+use) to close prop_door_rotating_checkpoint.
      2. CPropDoorRotatingCheckpoint::OnDoorClosed() -> InfoChangelevel::
         OnCheckpointDoorClosed() validates all 4 survivors (2 humans + 2 bots)
         inside SPAWN_CHECKPOINT and door closed -> fires `map_transition` ->
         `Host_Changelevel` -> automatic UDP transition to `c1m2_streets` on BOTH
         Host and Client.
  - Post-transition validation:
      * Both Host and Client load `c1m2_streets` automatically without reconnect.
      * Continuous SteamIDs/userids on both sides, `survivors=4`, `humans=2`.
      * Client real X11 'w' hold in `c1m2_streets` replicates to Host (verified
        via Client `getpos` displacement AND Host server-side origin delta).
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
WORK_ROOT = Path(os.environ.get("WORK_ROOT", "/var/tmp/l4d2-linux-mp-chaptrans"))
LOG_DIR = WORK_ROOT / "logs"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

RETAIL_FORBIDDEN_SUBSTRS = (
    "depot_551", "l4d2-depot", "steamclient.so", "libcef.so", "chromehtml.so",
    "libmiles", "mss32", "bink", "tier0_s.so", "vstdlib_s.so",
)

HELPER_NUT = r'''
// Server-side positioning & state inspection helper for 2-player chapter transition.
// Never calls changelevel; transition occurs only via real +use on checkpoint door.

function MpGetPlayers()
{
    local host = null;
    local client = null;
    local bots = [];
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
    {
        if (!p.IsSurvivor()) continue;
        if (!IsPlayerABot(p))
        {
            if (p.GetEntityIndex() == 1)
                host = p;
            else
                client = p;
        }
        else
        {
            bots.append(p);
        }
    }
    return { host = host, client = client, bots = bots };
}

function MpChapPrintState(tag)
{
    local info = MpGetPlayers();
    local survs = 0;
    local humans = 0;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
    {
        if (p.IsSurvivor() && p.GetHealth() > 0)
        {
            survs++;
            if (!IsPlayerABot(p)) humans++;
        }
    }
    local hpos = info.host != null ? info.host.GetOrigin() : Vector(0,0,0);
    local cpos = info.client != null ? info.client.GetOrigin() : Vector(0,0,0);
    local hwep = (info.host != null && info.host.GetActiveWeapon() != null) ? info.host.GetActiveWeapon().GetClassname() : "none";
    local cwep = (info.client != null && info.client.GetActiveWeapon() != null) ? info.client.GetActiveWeapon().GetClassname() : "none";
    local hhp = info.host != null ? info.host.GetHealth() : -1;
    local chp = info.client != null ? info.client.GetHealth() : -1;
    printl("MP_CHAP_STATE tag=" + tag
        + " map=" + Director.GetMapName()
        + " survivors=" + survs
        + " humans=" + humans
        + " host_hp=" + hhp + " host_wep=" + hwep
        + " host_pos=(" + hpos.x.tointeger() + "," + hpos.y.tointeger() + "," + hpos.z.tointeger() + ")"
        + " client_hp=" + chp + " client_wep=" + cwep
        + " client_pos=(" + cpos.x.tointeger() + "," + cpos.y.tointeger() + "," + cpos.z.tointeger() + ")"
        + " left_safe=" + Director.HasAnySurvivorLeftSafeArea());
}

function MpChapEnterEndSaferoom(landmarkName)
{
    local lm = Entities.FindByName(null, landmarkName);
    if (lm == null) { printl("MP_CHAP_ERR no_landmark " + landmarkName); return; }
    local lpos = lm.GetOrigin();

    local door = null;
    local bestDist = 1e9;
    local e = null;
    while ((e = Entities.FindByClassname(e, "prop_door_rotating_checkpoint")) != null)
    {
        local d = (e.GetOrigin() - lpos).Length();
        if (d < bestDist) { bestDist = d; door = e; }
    }
    if (door == null) { printl("MP_CHAP_ERR no_checkpoint_door"); return; }
    local dpos = door.GetOrigin();
    local floorZ = dpos.z - 52.0;

    local info = MpGetPlayers();
    local idx = 0;
    if (info.client != null)
    {
        info.client.SetOrigin(Vector(lpos.x - 24, lpos.y, floorZ + 4));
        idx++;
    }
    foreach (b in info.bots)
    {
        b.SetOrigin(Vector(lpos.x + idx * 22, lpos.y, floorZ + 4));
        idx++;
    }

    local standPos = Vector(dpos.x + 56.0, dpos.y - 44.0, floorZ + 4);
    if (info.host != null)
    {
        info.host.SetOrigin(standPos);
        SendToConsole("setpos " + standPos.x + " " + standPos.y + " " + standPos.z);
        local eye = Vector(standPos.x, standPos.y, standPos.z + 62.0);
        local tgt = Vector(dpos.x + 26.0, dpos.y, dpos.z);
        local dx = tgt.x - eye.x;
        local dy = tgt.y - eye.y;
        local dz = tgt.z - eye.z;
        local horiz = sqrt(dx * dx + dy * dy);
        local pitch = -atan2(dz, horiz) * 180.0 / 3.14159265;
        local yaw = atan2(dy, dx) * 180.0 / 3.14159265;
        SendToConsole("setang " + pitch + " " + yaw + " 0");
    }
    local ds = NetProps.GetPropInt(door, "m_eDoorState");
    local ho = info.host != null ? info.host.GetOrigin() : Vector(0,0,0);
    local co = info.client != null ? info.client.GetOrigin() : Vector(0,0,0);
    local moved = ((ho - standPos).Length() < 120.0) ? 1 : 0;
    printl("MP_CHAP_AT_DOOR hinge=(" + dpos.x.tointeger() + "," + dpos.y.tointeger() + "," + dpos.z.tointeger()
        + ") host=(" + ho.x.tointeger() + "," + ho.y.tointeger() + "," + ho.z.tointeger()
        + ") client=(" + co.x.tointeger() + "," + co.y.tointeger() + "," + co.z.tointeger()
        + ") door_state=" + ds + " moved=" + moved);
}
'''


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
        if len(parts) < 6:
            continue
        if "x" not in parts[1]:
            continue
        path = parts[5]
        if not path.startswith("/"):
            continue
        exec_paths.add(path)
        pl = path.lower()
        if any(bad in pl for bad in RETAIL_FORBIDDEN_SUBSTRS):
            retail.append(path)
        if path.startswith(rt_str) or path.startswith(base_str):
            game_bins.add(Path(path).name)
    return {"exec_maps": len(exec_paths), "game_bins": len(game_bins), "retail": retail}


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


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


def find_game_wid(display: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = display
    for args in (["xdotool", "search", "--name", "Left 4 Dead 2"], ["xdotool", "search", "--onlyvisible", "--class", ".*"]):
        r = subprocess.run(args, env=env, capture_output=True, text=True)
        wids = [w.strip() for w in r.stdout.splitlines() if w.strip()]
        if wids:
            return wids[-1]
    return ""


def xkey(display: str, wid: str, key: str, hold: float = 0.28) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "windowfocus", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "keydown", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(hold)
    subprocess.run(["xdotool", "keyup", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def xclick(display: str, wid: str) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "mousemove", "--window", wid, "320", "240"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "click", "1"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parse_setpos(txt: str) -> list[tuple[float, float, float]]:
    return [
        (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang", txt)
    ]


def parse_client_server_pos(txt: str, tag: str):
    m = re.findall(rf"MP_CHAP_STATE tag={re.escape(tag)}.*?client_pos=\(([-\d]+),([-\d]+),([-\d]+)\)", txt)
    if not m:
        return None
    x, y, z = m[-1]
    return (int(x), int(y), int(z))


def main() -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    host_rt = WORK_ROOT / "rt_host"
    client_rt = WORK_ROOT / "rt_client"
    print("[linux-mp-chap] Preparing zero-retail Host & Client scratch runtimes...", flush=True)
    make_scratch_rt(host_rt)
    make_scratch_rt(client_rt)

    host_cfg = host_rt / "left4dead2" / "cfg"
    client_cfg = client_rt / "left4dead2" / "cfg"
    host_vscript = host_rt / "left4dead2" / "scripts" / "vscripts"
    host_vscript.mkdir(parents=True, exist_ok=True)
    (host_vscript / "mp_chap_helper.nut").write_text(HELPER_NUT, encoding="utf-8")

    (host_cfg / "mp_chap_host.cfg").write_text(
        'bind "F6" "exec mp_chap_init"\n'
        'bind "F7" "exec mp_chap_saferoom"\n'
        'bind "F8" "status"\n'
        'bind "F9" "exec mp_chap_post"\n'
        'bind "F10" "exec mp_chap_post_move"\n',
        encoding="utf-8",
    )
    (host_cfg / "mp_chap_init.cfg").write_text(
        "sv_cheats 1\n"
        "god 1\n"
        "sb_stop 1\n"
        "display_game_events 1\n"
        "script_execute mp_chap_helper\n"
        'script MpChapPrintState("pre_move")\n'
        "status\n"
        "echo MP_CHAP_INIT_OK\n",
        encoding="utf-8",
    )
    (host_cfg / "mp_chap_saferoom.cfg").write_text(
        'script MpChapEnterEndSaferoom("c1m1_c1m2_landmark")\n'
        'script MpChapPrintState("in_saferoom")\n',
        encoding="utf-8",
    )
    (host_cfg / "mp_chap_post.cfg").write_text(
        "sv_cheats 1\n"
        "script_execute mp_chap_helper\n"
        'script MpChapPrintState("post_transition")\n'
        "status\n"
        "echo MP_CHAP_HOST_POST_OK\n",
        encoding="utf-8",
    )
    (host_cfg / "mp_chap_post_move.cfg").write_text(
        "script_execute mp_chap_helper\n"
        'script MpChapPrintState("post_move")\n'
        "echo MP_CHAP_HOST_MOVE_OK\n",
        encoding="utf-8",
    )
    (client_cfg / "mp_chap_client.cfg").write_text(
        'bind "F8" "status"\n'
        'bind "F9" "getpos"\n',
        encoding="utf-8",
    )

    host_disp = ":90"
    client_disp = ":91"
    xvfb_h = subprocess.Popen(
        ["Xvfb", host_disp, "-screen", "0", "640x480x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    xvfb_c = subprocess.Popen(
        ["Xvfb", client_disp, "-screen", "0", "640x480x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    host_tmp = WORK_ROOT / "tmp_host"
    client_tmp = WORK_ROOT / "tmp_client"
    host_tmp.mkdir(exist_ok=True)
    client_tmp.mkdir(exist_ok=True)

    host_env = os.environ.copy()
    host_env.update({
        "DISPLAY": host_disp,
        "LD_LIBRARY_PATH": f"{host_rt}/bin:{host_rt}/left4dead2/bin:" + host_env.get("LD_LIBRARY_PATH", ""),
        "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": "76561198000000101",
        "L4D2_PLAYER_NAME": "LinuxHost",
        "TMPDIR": str(host_tmp),
    })
    host_cmd = [
        str(host_rt / "hl2_linux"),
        "-game", "left4dead2",
        "-sw", "-w", "640", "-h", "480",
        "-novid", "-condebug", "-dev",
        "-port", "27015", "-clientport", "27005",
        "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0", "+sv_cheats", "1",
        "+exec", "mp_chap_host", "+map", "c1m1_hotel",
    ]
    host_log = host_rt / "left4dead2" / "console.log"
    client_log = client_rt / "left4dead2" / "console.log"

    print("[linux-mp-chap] Launching Host on c1m1_hotel...", flush=True)
    host_proc = subprocess.Popen(
        host_cmd, cwd=str(host_rt), env=host_env,
        stdout=open(LOG_DIR / "host.stdout.log", "w"), stderr=subprocess.STDOUT,
    )
    client_proc = None
    host_audit = {}
    client_audit = {}
    host_trans_ok = False
    client_trans_ok = False

    try:
        t0 = time.time()
        host_ip = subprocess.check_output(["hostname", "-I"], text=True).strip().split()[0]
        while time.time() - t0 < 180.0:
            if host_proc.poll() is not None:
                raise RuntimeError(f"Host exited early: {host_proc.returncode}")
            txt = read_text(host_log)
            if "Redownloading all lightmaps" in txt:
                break
            time.sleep(1.5)
        print(f"[linux-mp-chap] Host ready on {host_ip}:27015", flush=True)
        time.sleep(4.0)
        host_wid = find_game_wid(host_disp)
        xkey(host_disp, host_wid, "Return", 0.25)

        client_env = os.environ.copy()
        client_env.update({
            "DISPLAY": client_disp,
            "LD_LIBRARY_PATH": f"{client_rt}/bin:{client_rt}/left4dead2/bin:" + client_env.get("LD_LIBRARY_PATH", ""),
            "SDL_AUDIODRIVER": "dummy",
            "L4D2_STEAM_ID": "76561198000000102",
            "L4D2_PLAYER_NAME": "LinuxClient",
            "TMPDIR": str(client_tmp),
        })
        client_cmd = [
            str(client_rt / "hl2_linux"),
            "-game", "left4dead2",
            "-sw", "-w", "640", "-h", "480",
            "-novid", "-condebug", "-dev",
            "-clientport", "27006",
            "+exec", "mp_chap_client", "+connect", f"{host_ip}:27015",
        ]
        print(f"[linux-mp-chap] Launching Client (+connect {host_ip}:27015)...", flush=True)
        client_proc = subprocess.Popen(
            client_cmd, cwd=str(client_rt), env=client_env,
            stdout=open(LOG_DIR / "client.stdout.log", "w"), stderr=subprocess.STDOUT,
        )

        t1 = time.time()
        while time.time() - t1 < 180.0:
            if client_proc.poll() is not None:
                raise RuntimeError(f"Client exited early: {client_proc.returncode}")
            if "Redownloading all lightmaps" in read_text(client_log):
                break
            time.sleep(1.5)
        print("[linux-mp-chap] Client joined c1m1_hotel! Taking over bot + waiting for intro release...", flush=True)
        time.sleep(4.0)
        client_wid = find_game_wid(client_disp)
        xclick(client_disp, client_wid)
        time.sleep(1.0)
        xkey(client_disp, client_wid, "F8", 0.30)

        time.sleep(15.0)
        host_wid = find_game_wid(host_disp) or host_wid
        for _ in range(6):
            xkey(host_disp, host_wid, "F6", 0.30)
            time.sleep(3.0)
            if "MP_CHAP_INIT_OK" in read_text(host_log):
                break

        for attempt in range(20):
            print(f"[linux-mp-chap] Host F7 (attempt {attempt + 1}): move all 4 survivors into end saferoom...", flush=True)
            xkey(host_disp, host_wid, "F7", 0.30)
            time.sleep(4.0)
            if "moved=1" in read_text(host_log):
                break
            time.sleep(4.0)

        for e_try in range(4):
            print(f"[linux-mp-chap] Host sending real X11 'e' (+use) try {e_try + 1}...", flush=True)
            xkey(host_disp, host_wid, "e", 0.55)
            time.sleep(4.0)
            ht = read_text(host_log)
            if "map_transition" in ht or "Host_Changelevel" in ht:
                break

        # Wait up to 180s for BOTH Host and Client to transition automatically to c1m2_streets!
        t2 = time.time()
        while time.time() - t2 < 180.0:
            if host_proc.poll() is not None or client_proc.poll() is not None:
                break
            ht = read_text(host_log)
            ct = read_text(client_log)
            if "Map: c1m2_streets" in ht and ht.count("Redownloading all lightmaps") >= 2:
                host_trans_ok = True
            if "Map: c1m2_streets" in ct and ct.count("Redownloading all lightmaps") >= 2:
                client_trans_ok = True
            if host_trans_ok and client_trans_ok:
                break
            time.sleep(2.0)

        print(f"[linux-mp-chap] Transition status: host_trans_ok={host_trans_ok} client_trans_ok={client_trans_ok}", flush=True)

        if host_trans_ok and client_trans_ok:
            time.sleep(6.0)
            host_wid = find_game_wid(host_disp) or host_wid
            client_wid = find_game_wid(client_disp) or client_wid
            xkey(host_disp, host_wid, "Return", 0.25)
            time.sleep(2.0)
            for _ in range(5):
                xkey(host_disp, host_wid, "F9", 0.30)
                time.sleep(3.0)
                if "MP_CHAP_HOST_POST_OK" in read_text(host_log):
                    break

            xkey(client_disp, client_wid, "F8", 0.30)
            time.sleep(1.5)
            xkey(client_disp, client_wid, "F9", 0.30)  # getpos BEFORE move
            time.sleep(1.5)
            print("[linux-mp-chap] Client holding 'w' (2.5s) in c1m2_streets to prove post-transition replication...", flush=True)
            xkey(client_disp, client_wid, "w", 2.5)
            time.sleep(1.5)
            xkey(client_disp, client_wid, "F9", 0.30)  # getpos AFTER move
            time.sleep(1.5)

            for _ in range(4):
                xkey(host_disp, host_wid, "F10", 0.30)
                time.sleep(2.5)
                if "MP_CHAP_HOST_MOVE_OK" in read_text(host_log):
                    break

        if host_proc.poll() is None:
            host_audit = audit_proc_maps(host_proc.pid, host_rt)
        if client_proc and client_proc.poll() is None:
            client_audit = audit_proc_maps(client_proc.pid, client_rt)

    finally:
        for p in (client_proc, host_proc, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    p.kill()

    ht = read_text(host_log)
    ct = read_text(client_log)
    (LOG_DIR / "host.console.log").write_text(ht, encoding="utf-8", errors="ignore")
    (LOG_DIR / "client.console.log").write_text(ct, encoding="utf-8", errors="ignore")

    host_vscript_errs = [l.strip() for l in ht.splitlines() if VSCRIPT_ERR_RE.search(l)]
    client_vscript_errs = [l.strip() for l in ct.splitlines() if VSCRIPT_ERR_RE.search(l)]
    host_snd_errs = [l.strip() for l in ht.splitlines() if "Failed to load sound" in l]
    client_snd_errs = [l.strip() for l in ct.splitlines() if "Failed to load sound" in l]

    client_positions = parse_setpos(ct)
    client_local_disp = 0.0
    if len(client_positions) >= 2:
        client_local_disp = math.dist(client_positions[-2], client_positions[-1])

    srv_before = parse_client_server_pos(ht, "post_transition")
    srv_after = parse_client_server_pos(ht, "post_move")
    srv_disp = math.dist(srv_before, srv_after) if (srv_before and srv_after) else 0.0

    summary = {
        "host_trans_ok": host_trans_ok,
        "client_trans_ok": client_trans_ok,
        "host_vscript_err": len(host_vscript_errs),
        "client_vscript_err": len(client_vscript_errs),
        "host_snd_err": len(host_snd_errs),
        "client_snd_err": len(client_snd_errs),
        "client_local_disp": round(client_local_disp, 2),
        "host_replicated_client_pos_before": srv_before,
        "host_replicated_client_pos_after": srv_after,
        "host_replicated_client_disp": round(srv_disp, 2),
        "host_maps_audit": host_audit,
        "client_maps_audit": client_audit,
    }
    (WORK_ROOT / "mp_chap_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== LINUX 2-PLAYER CHAPTER TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
    print(json.dumps(summary, indent=2))
    print("\n--- HOST KEY LINES ---")
    for l in ht.splitlines():
        if any(k in l for k in ("MP_CHAP_", "map_transition", "Host_Changelevel", "Map:", "VSCRIPT: Running", "STEAM_1:", "hostname:", "map     :", "TAKEOVER")):
            print(" ", l.strip())
    print("\n--- CLIENT KEY LINES ---")
    for l in ct.splitlines():
        if any(k in l for k in ("Map:", "STEAM_1:", "hostname:", "map     :", "setpos ", "Disconnected", "Server shutting down", "Connected to")):
            print(" ", l.strip())


if __name__ == "__main__":
    main()
