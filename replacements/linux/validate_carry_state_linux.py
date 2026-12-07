#!/usr/bin/env python3
"""
Linux two-player non-default campaign carry-state transition harness (c1m1_hotel -> c1m2_streets).

Ports replacements/windows/validate_carry_state_windows.py to Linux using two
isolated Xvfb displays (:94 Host, :95 Client) + xdotool + dual /proc/<pid>/maps
zero-retail binary audits AFTER transition.

Validates production `PlayerSaveData::Save` / `PlayerSaveData::Restore`
(`game/server/terror/playerchangelevel.cpp`) across a real X11 `+use` (`e`)
checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel`
transition for TWO live human players (`LinuxHost` + `LinuxClient`) + 2 bots:
  - LinuxHost:
      * perm HP = 47, temp HP (m_healthBuffer) = 25.0
      * slot 0: weapon_rifle_ak47 (clip1 = 23, reserve ammo = 180)
      * slot 1: weapon_pistol_magnum (clip1 = 6)
      * slot 2: weapon_molotov
      * slot 3: weapon_first_aid_kit
      * slot 4: weapon_pain_pills
  - LinuxClient:
      * perm HP = 63, temp HP (m_healthBuffer) = 18.0
      * slot 0: weapon_autoshotgun (clip1 = 7, reserve ammo = 42)
      * slot 1: weapon_pistol_magnum (clip1 = 5)
      * slot 2: weapon_pipe_bomb
      * slot 3: weapon_defibrillator
      * slot 4: weapon_adrenaline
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
WORK_DIR = Path(os.environ.get("WORK_DIR", "/var/tmp/l4d2-linux-carry-state"))
HOST_DISP = ":94"
CLIENT_DISP = ":95"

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
function CarryGetHumans() {
    local host = null;
    local client = null;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null) {
        if (!p.IsValid() || !p.IsSurvivor() || IsPlayerABot(p)) continue;
        local nm = p.GetPlayerName();
        if (nm == "LinuxHost") host = p;
        else if (nm == "LinuxClient") client = p;
    }
    return { host = host, client = client };
}

function CarryDumpPlayer(tag, role, p) {
    if (p == null || !p.IsValid()) {
        printl("CARRY_STATE tag=" + tag + " role=" + role + " valid=0");
        return;
    }
    local inv = {};
    GetInvTable(p, inv);
    local slots = ["slot0", "slot1", "slot2", "slot3", "slot4"];
    local sdesc = [];
    foreach (k in slots) {
        if (k in inv && inv[k] != null && inv[k].IsValid()) {
            local w = inv[k];
            local cls = w.GetClassname();
            local c1 = NetProps.GetPropInt(w, "m_iClip1");
            local atype = NetProps.GetPropInt(w, "m_iPrimaryAmmoType");
            local res = -1;
            if (atype >= 0) {
                res = NetProps.GetPropIntArray(p, "m_iAmmo", atype);
            }
            sdesc.append(k + "=" + cls + "(clip=" + c1 + ",res=" + res + ")");
        } else {
            sdesc.append(k + "=none");
        }
    }
    local aw = p.GetActiveWeapon();
    local awcls = aw != null ? aw.GetClassname() : "none";
    local hp = p.GetHealth();
    local hbuf = p.GetHealthBuffer();
    local pos = p.GetOrigin();
    local ch = NetProps.GetPropInt(p, "m_survivorCharacter");
    printl("CARRY_STATE tag=" + tag + " role=" + role + " name=" + p.GetPlayerName() +
           " char=" + ch + " hp=" + hp + " temp_hp=" + format("%.2f", hbuf) +
           " active=" + awcls + " " +
           sdesc[0] + " " + sdesc[1] + " " + sdesc[2] + " " + sdesc[3] + " " + sdesc[4] +
           " pos=(" + pos.x.tointeger() + "," + pos.y.tointeger() + "," + pos.z.tointeger() + ")");
}

function CarryDumpAll(tag) {
    local h = CarryGetHumans();
    local surv = 0;
    local humans = 0;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null) {
        if (p.IsValid() && p.IsSurvivor()) {
            surv++;
            if (!IsPlayerABot(p)) humans++;
        }
    }
    printl("CARRY_META tag=" + tag + " map=" + Director.GetMapName() +
           " survivors=" + surv + " humans=" + humans + " left_safe=" + Director.HasAnySurvivorLeftSafeArea());
    CarryDumpPlayer(tag, "host", h.host);
    CarryDumpPlayer(tag, "client", h.client);
}

function CarrySetWeaponAmmo(p, slotKey, newClip, newReserve) {
    local inv = {};
    GetInvTable(p, inv);
    if (slotKey in inv && inv[slotKey] != null && inv[slotKey].IsValid()) {
        local w = inv[slotKey];
        if (newClip >= 0) NetProps.SetPropInt(w, "m_iClip1", newClip);
        if (newReserve >= 0) {
            local atype = NetProps.GetPropInt(w, "m_iPrimaryAmmoType");
            if (atype >= 0) {
                NetProps.SetPropIntArray(p, "m_iAmmo", newReserve, atype);
            }
        }
    }
}

function CarrySetupNonDefaultState() {
    local h = CarryGetHumans();
    if (h.host != null) {
        h.host.GiveItem("rifle_ak47");
        h.host.GiveItem("pistol_magnum");
        h.host.GiveItem("molotov");
        h.host.GiveItem("first_aid_kit");
        h.host.GiveItem("pain_pills");
        CarrySetWeaponAmmo(h.host, "slot0", 23, 180);
        CarrySetWeaponAmmo(h.host, "slot1", 6, -1);
        h.host.SetHealth(47);
        h.host.SetHealthBuffer(25.0);
    }
    if (h.client != null) {
        h.client.GiveItem("autoshotgun");
        h.client.GiveItem("pistol_magnum");
        h.client.GiveItem("pipe_bomb");
        h.client.GiveItem("defibrillator");
        h.client.GiveItem("adrenaline");
        CarrySetWeaponAmmo(h.client, "slot0", 7, 42);
        CarrySetWeaponAmmo(h.client, "slot1", 5, -1);
        h.client.SetHealth(63);
        h.client.SetHealthBuffer(18.0);
    }
    CarryDumpAll("pre_transition_configured");
}

function CarryEnterEndSaferoom(landmarkName) {
    local lm = Entities.FindByName(null, landmarkName);
    if (lm == null) {
        printl("CARRY_ERR landmark not found: " + landmarkName);
        return;
    }
    local lpos = lm.GetOrigin();
    local bestDoor = null;
    local bestDist = 999999.0;
    local d = null;
    while ((d = Entities.FindByClassname(d, "prop_door_rotating_checkpoint")) != null) {
        local dist = (d.GetOrigin() - lpos).Length();
        if (dist < bestDist) {
            bestDist = dist;
            bestDoor = d;
        }
    }
    if (bestDoor == null) {
        printl("CARRY_ERR checkpoint door not found");
        return;
    }
    local dpos = bestDoor.GetOrigin();
    local floorZ = dpos.z - 52.0;
    local hostPos = Vector(dpos.x + 56.0, dpos.y - 44.0, floorZ + 4.0);
    local clientPos = Vector(lpos.x - 24.0, lpos.y, floorZ + 4.0);

    local idx = 0;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null) {
        if (!p.IsValid() || !p.IsSurvivor()) continue;
        local nm = p.GetPlayerName();
        if (nm == "LinuxHost") {
            p.SetOrigin(hostPos);
            local eye = p.EyePosition();
            local look = Vector(dpos.x + 12.0, dpos.y + 4.0, dpos.z) - eye;
            local yaw = atan2(look.y, look.x) * 180.0 / PI;
            local pitch = -atan2(look.z, sqrt(look.x * look.x + look.y * look.y)) * 180.0 / PI;
            SendToConsole("setang " + pitch + " " + yaw + " 0");
        } else if (nm == "LinuxClient") {
            p.SetOrigin(clientPos);
        } else {
            p.SetOrigin(Vector(lpos.x + 28.0 * (idx % 2), lpos.y + 28.0 * (idx / 2), floorZ + 4.0));
            idx++;
        }
    }
    local z = null;
    while ((z = Entities.FindByClassname(z, "infected")) != null) {
        if (z.IsValid() && (z.GetOrigin() - lpos).Length() < 400.0) {
            z.Kill();
        }
    }
    local h = CarryGetHumans();
    if (h.host != null) {
        h.host.SetHealth(47);
        h.host.SetHealthBuffer(25.0);
    }
    if (h.client != null) {
        h.client.SetHealth(63);
        h.client.SetHealthBuffer(18.0);
    }
    CarryDumpAll("in_saferoom_pre_close");
}
'''


def get_lan_ip() -> str:
    try:
        out = subprocess.check_output(["hostname", "-I"], text=True).strip().split()
        for ip in out:
            if not ip.startswith("127.") and ":" not in ip:
                return ip
    except Exception:
        pass
    return "127.0.0.1"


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


def xkey(display: str, wid: str, key: str, hold: float = 0.28) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "windowfocus", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "keydown", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(hold)
    subprocess.run(["xdotool", "keyup", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parse_client_getpos(text: str):
    return [
        (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang", text)
    ]


def parse_host_client_pos(text: str, tag: str):
    m = None
    for hit in re.finditer(rf"CARRY_STATE tag={re.escape(tag)} role=client .*?pos=\(([-\d]+),([-\d]+),([-\d]+)\)", text):
        m = hit
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def main() -> None:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    tmp_h.mkdir()
    tmp_c.mkdir()

    lan_ip = get_lan_ip()
    host_rt = WORK_DIR / "rt_host"
    client_rt = WORK_DIR / "rt_client"
    print(f"[linux-carry] Preparing zero-retail Host & Client runtimes (LAN IP {lan_ip})...", flush=True)
    make_scratch_rt(host_rt)
    make_scratch_rt(client_rt)

    vscripts = host_rt / "left4dead2" / "scripts" / "vscripts"
    vscripts.mkdir(parents=True, exist_ok=True)
    (vscripts / "carry_state_helper.nut").write_text(HELPER_NUT, encoding="utf-8")

    h_cfg = host_rt / "left4dead2" / "cfg"
    c_cfg = client_rt / "left4dead2" / "cfg"

    (h_cfg / "carry_host.cfg").write_text(
        'bind "F6" "exec carry_init"\n'
        'bind "F7" "exec carry_saferoom"\n'
        'bind "F8" "status"\n'
        'bind "F9" "exec carry_post"\n'
        'bind "F10" "exec carry_post_move"\n',
        encoding="utf-8",
    )
    (h_cfg / "carry_init.cfg").write_text(
        "sv_cheats 1\n"
        "god 1\n"
        "sb_stop 1\n"
        "display_game_events 1\n"
        "script_execute carry_state_helper\n"
        "script CarrySetupNonDefaultState()\n"
        "status\n"
        "echo CARRY_INIT_OK\n",
        encoding="utf-8",
    )
    (h_cfg / "carry_saferoom.cfg").write_text(
        'script CarryEnterEndSaferoom("c1m1_c1m2_landmark")\n',
        encoding="utf-8",
    )
    (h_cfg / "carry_post.cfg").write_text(
        "sv_cheats 1\n"
        "script_execute carry_state_helper\n"
        'script CarryDumpAll("post_transition")\n'
        "status\n"
        "echo CARRY_POST_OK\n",
        encoding="utf-8",
    )
    (h_cfg / "carry_post_move.cfg").write_text(
        'script CarryDumpAll("post_move")\n'
        "status\n"
        "echo CARRY_POST_MOVE_OK\n",
        encoding="utf-8",
    )
    (c_cfg / "carry_client.cfg").write_text(
        'bind "F6" "status"\n'
        'bind "F7" "getpos"\n',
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

    env_h = os.environ.copy()
    env_h.update({
        "DISPLAY": HOST_DISP,
        "TMPDIR": str(tmp_h),
        "LC_ALL": "en_US.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": "76561198000000101",
        "L4D2_PLAYER_NAME": "LinuxHost",
        "LD_LIBRARY_PATH": f"{host_rt}/bin:{host_rt}/left4dead2/bin",
    })
    env_c = os.environ.copy()
    env_c.update({
        "DISPLAY": CLIENT_DISP,
        "TMPDIR": str(tmp_c),
        "LC_ALL": "en_US.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": "76561198000000102",
        "L4D2_PLAYER_NAME": "LinuxClient",
        "LD_LIBRARY_PATH": f"{client_rt}/bin:{client_rt}/left4dead2/bin",
    })

    con_h = host_rt / "left4dead2" / "console.log"
    con_c = client_rt / "left4dead2" / "console.log"

    ph = pc = None
    h_audit = {}
    c_audit = {}
    h_trans_ok = False
    c_trans_ok = False

    try:
        print(f"[linux-carry] Launching Host (LinuxHost) on {lan_ip}:27015 c1m1_hotel...", flush=True)
        ph = subprocess.Popen(
            [str(host_rt / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
             "-sw", "-w", "800", "-h", "600", "-condebug",
             "-port", "27015", "-clientport", "27005",
             "+mat_queue_mode", "0", "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0",
             "+sv_cheats", "1", "+exec", "carry_host", "+map", "c1m1_hotel"],
            cwd=str(host_rt), env=env_h,
            stdout=open(WORK_DIR / "host_stdout.log", "wb"), stderr=subprocess.STDOUT,
        )
        t0 = time.time()
        while time.time() - t0 < 150:
            if "Redownloading all lightmaps" in read_text(con_h):
                break
            time.sleep(1.5)
        wh = wait_window(HOST_DISP, ph.pid, 60.0)
        assert wh, "Host X11 window not found"

        print(f"[linux-carry] Launching Client (LinuxClient) connecting to {lan_ip}:27015...", flush=True)
        pc = subprocess.Popen(
            [str(client_rt / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
             "-sw", "-w", "800", "-h", "600", "-condebug",
             "-clientport", "27006", "+mat_queue_mode", "0",
             "+exec", "carry_client", "+connect", f"{lan_ip}:27015"],
            cwd=str(client_rt), env=env_c,
            stdout=open(WORK_DIR / "client_stdout.log", "wb"), stderr=subprocess.STDOUT,
        )
        t1 = time.time()
        while time.time() - t1 < 150:
            if "Redownloading all lightmaps" in read_text(con_c):
                break
            time.sleep(1.5)
        wc = wait_window(CLIENT_DISP, pc.pid, 60.0)
        assert wc, "Client X11 window not found"

        # Wait for chapter-1 helicopter intro release under software OpenGL
        time.sleep(25.0)

        print("[linux-carry] Configuring non-default HP/temp-HP/5-slot loadouts & entering end saferoom...", flush=True)
        xkey(HOST_DISP, wh, "F6", 0.35)
        time.sleep(4.0)
        xkey(HOST_DISP, wh, "F7", 0.35)
        time.sleep(3.0)

        print("[linux-carry] Pressing real X11 'e' (+use) on Host to close checkpoint door...", flush=True)
        xkey(HOST_DISP, wh, "e", 0.35)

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
        print(f"[linux-carry] Post-transition c1m2_streets load: host={h_trans_ok} client={c_trans_ok}", flush=True)

        if h_trans_ok and c_trans_ok:
            # Wait for Host to see humans=2 (LinuxClient finished spawning & takeover on c1m2_streets)
            t3 = time.time()
            while time.time() - t3 < 60.0:
                xkey(HOST_DISP, wh, "F9", 0.30)  # read-only post_transition dump + status
                time.sleep(3.0)
                if "CARRY_META tag=post_transition map=c1m2_streets survivors=4 humans=2" in read_text(con_h):
                    break

            xkey(CLIENT_DISP, wc, "F6", 0.30)  # Client status
            time.sleep(1.5)
            xkey(CLIENT_DISP, wc, "F7", 0.30)  # Client getpos BEFORE w
            time.sleep(1.5)
            print("[linux-carry] Client holding 'w' (2.5s) in c1m2_streets...", flush=True)
            xkey(CLIENT_DISP, wc, "w", 2.5)
            time.sleep(1.5)
            xkey(CLIENT_DISP, wc, "F7", 0.30)  # Client getpos AFTER w
            time.sleep(1.5)
            xkey(HOST_DISP, wh, "F10", 0.35)  # Host post_move dump
            time.sleep(2.0)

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

    ht = read_text(con_h)
    ct = read_text(con_c)
    (WORK_DIR / "host.console.log").write_text(ht, encoding="utf-8", errors="ignore")
    (WORK_DIR / "client.console.log").write_text(ct, encoding="utf-8", errors="ignore")

    h_vscript_err = sum(1 for l in ht.splitlines() if VSCRIPT_ERR_RE.search(l))
    c_vscript_err = sum(1 for l in ct.splitlines() if VSCRIPT_ERR_RE.search(l))
    h_snd_err = ht.count("Failed to load sound")
    c_snd_err = ct.count("Failed to load sound")

    pts = parse_client_getpos(ct)
    c_local_disp = math.dist(pts[-2], pts[-1]) if len(pts) >= 2 else 0.0
    p_before = parse_host_client_pos(ht, "post_transition")
    p_after = parse_host_client_pos(ht, "post_move")
    h_rep_disp = math.dist(p_before, p_after) if (p_before and p_after) else 0.0

    summary = {
        "host_trans_ok": h_trans_ok,
        "client_trans_ok": c_trans_ok,
        "map_transition_event": "map_transition" in ht,
        "host_changelevel": "Host_Changelevel" in ht,
        "client_local_disp": round(c_local_disp, 2),
        "host_replicated_disp": round(h_rep_disp, 2),
        "host_vscript_err": h_vscript_err,
        "client_vscript_err": c_vscript_err,
        "host_snd_err": h_snd_err,
        "client_snd_err": c_snd_err,
        "host_maps_audit": h_audit,
        "client_maps_audit": c_audit,
    }
    (WORK_DIR / "carry_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== LINUX CARRY-STATE TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
    print(json.dumps(summary, indent=2))
    print("\n--- CARRY STATE LINES ---")
    for l in ht.splitlines():
        if any(k in l for k in ("CARRY_STATE", "CARRY_META", "CARRY_ERR", "map_transition", "Host_Changelevel", "STEAM_1:", "Map:", "TAKEOVER")):
            print(" ", l.strip())


if __name__ == "__main__":
    main()
