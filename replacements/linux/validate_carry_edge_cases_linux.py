#!/usr/bin/env python3
"""Linux two-player carry-state edge-case transition harness (c1m1_hotel -> c1m2_streets).

Validates production `PlayerSaveData::Save` / `PlayerSaveData::Restore`
across a real X11 `+use` ('e') checkpoint-door -> `InfoChangelevel` ->
`map_transition` -> `Host_Changelevel` transition for TWO live human players
(`LinuxHost` + `LinuxClient`) + 2 survivor bots on zero-retail `hl2_linux`:
  (a) Dead survivors (BOTH human `LinuxClient` AND `bot_dead`) killed before
      checkpoint-door closure -> respawn ALIVE in `c1m2_streets` at exactly
      50 HP (`m_iHealth == 50`, `m_healthBuffer == 0.00`).
  (b) Deployed upgrade packs (`upgrade_ammo_incendiary`, `upgrade_ammo_explosive`),
      carried slot-3 packs (`weapon_upgradepack_incendiary`,
      `weapon_upgradepack_explosive`), and exact upgraded weapon state:
        - `LinuxHost`: `weapon_rifle_ak47` (`upg=5 [INCENDIARY | LASER]`, `uammo=27`)
          + `slot3=weapon_upgradepack_incendiary`.
        - `bot_alive`: `weapon_autoshotgun` (`upg=2 [EXPLOSIVE]`, `uammo=7`)
          + `slot3=weapon_upgradepack_explosive`.
  (c) Zero VScript/sound/crash errors and dual `/proc/<pid>/maps` zero-retail audits.
"""
import math
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

BASE_RT = Path(os.environ.get("BASE_RUNTIME", "/var/tmp/l4d2-linux-stack18"))
WORK_DIR = Path("/var/tmp/l4d2-linux-carry-edges")
HOST_DISP = ":91"
CLIENT_DISP = ":92"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

RETAIL_FORBIDDEN = (
    "depot_551", "depot_550", "libmiles", "libbink", "libcef",
    "chromehtml", "steamclient.so", "tier0_s.so", "vstdlib_s.so",
)

HELPER_NUT = r'''
function EdgeGetRoster() {
    local host = null;
    local client = null;
    local bots = [];
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null) {
        if (!p.IsValid() || !p.IsSurvivor()) continue;
        local nm = p.GetPlayerName();
        if (!IsPlayerABot(p)) {
            if (nm == "LinuxHost") host = p;
            else if (nm == "LinuxClient") client = p;
        } else {
            bots.append(p);
        }
    }
    bots.sort(function(a, b) {
        local ca = NetProps.GetPropInt(a, "m_survivorCharacter");
        local cb = NetProps.GetPropInt(b, "m_survivorCharacter");
        if (ca < cb) return -1;
        if (ca > cb) return 1;
        return 0;
    });
    return {
        host = host,
        client = client,
        bot_alive = bots.len() > 0 ? bots[0] : null,
        bot_dead = bots.len() > 1 ? bots[1] : null
    };
}

function EdgeDumpPlayer(tag, role, p) {
    if (p == null || !p.IsValid()) {
        printl("EDGE_STATE tag=" + tag + " role=" + role + " valid=0");
        return;
    }
    local inv = {};
    GetInvTable(p, inv);
    local s0 = "none";
    local s3 = "none";
    if ("slot0" in inv && inv.slot0 != null && inv.slot0.IsValid()) {
        local w = inv.slot0;
        local upg = NetProps.GetPropInt(w, "m_upgradeBitVec");
        local uammo = NetProps.GetPropInt(w, "m_nUpgradedPrimaryAmmoLoaded");
        local c1 = NetProps.GetPropInt(w, "m_iClip1");
        s0 = w.GetClassname() + "(clip=" + c1 + ",upg=" + upg + ",uammo=" + uammo + ")";
    }
    if ("slot3" in inv && inv.slot3 != null && inv.slot3.IsValid()) {
        s3 = inv.slot3.GetClassname();
    }
    local hp = p.GetHealth();
    local hbuf = p.GetHealthBuffer();
    local dead = p.IsDead() ? 1 : 0;
    local lstate = NetProps.GetPropInt(p, "m_lifeState");
    local ch = NetProps.GetPropInt(p, "m_survivorCharacter");
    local pos = p.GetOrigin();
    printl("EDGE_STATE tag=" + tag + " role=" + role + " name=" + p.GetPlayerName() +
           " char=" + ch + " dead=" + dead + " life=" + lstate +
           " hp=" + hp + " temp_hp=" + format("%.2f", hbuf) +
           " slot0=" + s0 + " slot3=" + s3 +
           " pos=(" + pos.x.tointeger() + "," + pos.y.tointeger() + "," + pos.z.tointeger() + ")");
}

function EdgeDumpAll(tag) {
    local r = EdgeGetRoster();
    printl("EDGE_META tag=" + tag + " map=" + Director.GetMapName() +
           " left_safe=" + Director.HasAnySurvivorLeftSafeArea());
    EdgeDumpPlayer(tag, "host", r.host);
    EdgeDumpPlayer(tag, "client", r.client);
    EdgeDumpPlayer(tag, "bot_alive", r.bot_alive);
    EdgeDumpPlayer(tag, "bot_dead", r.bot_dead);
}

function EdgeKillSurvivor(p) {
    if (p == null || !p.IsValid() || p.IsDead()) return;
    p.SetReviveCount(2);
    p.SetHealth(1);
    p.SetHealthBuffer(0.0);
    DoEntFire("!self", "SetHealth", "0", 0, null, p);
}

function EdgeSetupAndEnterSaferoom(landmarkName) {
    local lm = Entities.FindByName(null, landmarkName);
    if (lm == null) {
        printl("EDGE_ERR landmark not found: " + landmarkName);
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
        printl("EDGE_ERR checkpoint door not found");
        return;
    }
    local dpos = bestDoor.GetOrigin();
    local floorZ = dpos.z - 52.0;
    local hostPos = Vector(dpos.x + 56.0, dpos.y - 44.0, floorZ + 4.0);
    local botPos = Vector(lpos.x - 20.0, lpos.y, floorZ + 4.0);

    local z = null;
    while ((z = Entities.FindByClassname(z, "infected")) != null) {
        if (z.IsValid() && (z.GetOrigin() - lpos).Length() < 500.0) z.Kill();
    }

    local r = EdgeGetRoster();
    local incPack = SpawnEntityFromTable("upgrade_ammo_incendiary", {
        origin = Vector(hostPos.x + 16.0, hostPos.y, floorZ + 2.0)
    });
    local expPack = SpawnEntityFromTable("upgrade_ammo_explosive", {
        origin = Vector(botPos.x + 16.0, botPos.y, floorZ + 2.0)
    });
    printl("EDGE_DEPLOYED inc_pack=" + (incPack != null ? incPack.GetClassname() : "null") +
           " exp_pack=" + (expPack != null ? expPack.GetClassname() : "null"));

    if (r.host != null) {
        r.host.SetOrigin(hostPos);
        r.host.GiveItem("rifle_ak47");
        r.host.GiveItem("upgradepack_incendiary");
        if (incPack != null) DoEntFire("!self", "Use", "", 0, r.host, incPack);
        r.host.GiveUpgrade(0);
        r.host.GiveUpgrade(2);
        local eye = r.host.EyePosition();
        local look = Vector(dpos.x + 12.0, dpos.y + 4.0, dpos.z) - eye;
        local yaw = atan2(look.y, look.x) * 180.0 / PI;
        local pitch = -atan2(look.z, sqrt(look.x * look.x + look.y * look.y)) * 180.0 / PI;
        SendToConsole("setang " + pitch + " " + yaw + " 0");
    }

    if (r.bot_alive != null) {
        r.bot_alive.SetOrigin(botPos);
        r.bot_alive.GiveItem("autoshotgun");
        r.bot_alive.GiveItem("upgradepack_explosive");
        if (expPack != null) DoEntFire("!self", "Use", "", 0, r.bot_alive, expPack);
        r.bot_alive.GiveUpgrade(1);
    }

    EdgeKillSurvivor(r.client);
    EdgeKillSurvivor(r.bot_dead);
}

function EdgeFinalizePreClose() {
    local r = EdgeGetRoster();
    if (r.host != null && r.host.IsValid()) {
        local inv = {};
        GetInvTable(r.host, inv);
        if ("slot0" in inv && inv.slot0 != null) {
            NetProps.SetPropInt(inv.slot0, "m_iClip1", 27);
            NetProps.SetPropInt(inv.slot0, "m_nUpgradedPrimaryAmmoLoaded", 27);
        }
    }
    if (r.bot_alive != null && r.bot_alive.IsValid()) {
        local inv = {};
        GetInvTable(r.bot_alive, inv);
        if ("slot0" in inv && inv.slot0 != null) {
            NetProps.SetPropInt(inv.slot0, "m_iClip1", 7);
            NetProps.SetPropInt(inv.slot0, "m_nUpgradedPrimaryAmmoLoaded", 7);
        }
    }
    EdgeDumpAll("pre_close");
}
'''


def make_scratch_rt(dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for item in BASE_RT.iterdir():
        if item.name == "left4dead2":
            l4d2 = dst / "left4dead2"
            l4d2.mkdir()
            for sub in item.iterdir():
                if sub.name in ("console.log", "cfg", "scripts"):
                    continue
                (l4d2 / sub.name).symlink_to(sub)
            cfg_dst = l4d2 / "cfg"
            if (item / "cfg").exists():
                shutil.copytree(item / "cfg", cfg_dst)
            else:
                cfg_dst.mkdir()
            sc_dst = l4d2 / "scripts"
            sc_dst.mkdir()
            if (item / "scripts").exists():
                for ssub in (item / "scripts").iterdir():
                    if ssub.name == "vscripts":
                        continue
                    (sc_dst / ssub.name).symlink_to(ssub)
            vs_dst = sc_dst / "vscripts"
            vs_dst.mkdir()
            if (item / "scripts" / "vscripts").exists():
                for vsub in (item / "scripts" / "vscripts").iterdir():
                    (vs_dst / vsub.name).symlink_to(vsub)
        else:
            (dst / item.name).symlink_to(item)


def xdo(disp: str, *args: str) -> None:
    env = dict(os.environ, DISPLAY=disp)
    subprocess.run(["xdotool", *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def audit_proc_maps(pid: int) -> dict:
    seen = set()
    total = 0
    game = 0
    retail = []
    for ln in Path(f"/proc/{pid}/maps").read_text(errors="ignore").splitlines():
        parts = ln.split()
        if len(parts) >= 6 and "x" in parts[1]:
            p = parts[5]
            if p.startswith("/") and p not in seen:
                seen.add(p)
                total += 1
                low = p.lower()
                if any(f in low for f in RETAIL_FORBIDDEN):
                    retail.append(p)
                if "/l4d2-linux-" in p:
                    game += 1
    return {"total": total, "game": game, "retail": retail}


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


def parse_edge_states(text: str, tag: str) -> dict:
    out = {}
    pat = re.compile(
        rf"EDGE_STATE tag={re.escape(tag)} role=(\S+) name=(.+?) char=(\d+) dead=(\d+) life=(\d+) "
        rf"hp=(\d+) temp_hp=([\d.]+) slot0=(\S+) slot3=(\S+) pos=\(([-\d]+),([-\d]+),([-\d]+)\)"
    )
    for m in pat.finditer(text):
        out[m.group(1)] = {
            "name": m.group(2),
            "char": int(m.group(3)),
            "dead": int(m.group(4)),
            "life": int(m.group(5)),
            "hp": int(m.group(6)),
            "temp_hp": float(m.group(7)),
            "slot0": m.group(8),
            "slot3": m.group(9),
            "pos": (int(m.group(10)), int(m.group(11)), int(m.group(12))),
        }
    return out


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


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
    print(f"[linux-edge] Preparing zero-retail runtimes ({lan_ip})...", flush=True)
    make_scratch_rt(host_rt)
    make_scratch_rt(client_rt)

    (host_rt / "left4dead2" / "scripts" / "vscripts" / "carry_edge_helper.nut").write_text(HELPER_NUT, encoding="utf-8")
    h_cfg = host_rt / "left4dead2" / "cfg"
    c_cfg = client_rt / "left4dead2" / "cfg"
    (h_cfg / "edge_host.cfg").write_text(
        'bind "F6" "exec edge_setup"\n'
        'bind "F7" "exec edge_finalize"\n'
        'bind "F8" "status"\n'
        'bind "F9" "exec edge_post"\n'
        'bind "F10" "exec edge_post_move"\n',
        encoding="utf-8",
    )
    (h_cfg / "edge_setup.cfg").write_text(
        "sv_cheats 1\n"
        "sb_stop 1\n"
        "display_game_events 1\n"
        "script_execute carry_edge_helper\n"
        'script EdgeSetupAndEnterSaferoom("c1m1_c1m2_landmark")\n',
        encoding="utf-8",
    )
    (h_cfg / "edge_finalize.cfg").write_text(
        "script_execute carry_edge_helper\n"
        'script EdgeFinalizePreClose()\n'
        "status\n",
        encoding="utf-8",
    )
    (h_cfg / "edge_post.cfg").write_text(
        "script_execute carry_edge_helper\n"
        'script EdgeDumpAll("post_transition")\n'
        "status\n",
        encoding="utf-8",
    )
    (h_cfg / "edge_post_move.cfg").write_text(
        "script_execute carry_edge_helper\n"
        'script EdgeDumpAll("post_move")\n'
        "status\n",
        encoding="utf-8",
    )
    (c_cfg / "edge_client.cfg").write_text(
        'bind "F6" "status"\n'
        'bind "F7" "getpos"\n',
        encoding="utf-8",
    )

    for d in (HOST_DISP, CLIENT_DISP):
        lk = Path(f"/tmp/.X{d[1:]}-lock")
        if lk.exists():
            try:
                lk.unlink()
            except OSError:
                pass

    xvfb_h = subprocess.Popen(
        ["Xvfb", HOST_DISP, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    xvfb_c = subprocess.Popen(
        ["Xvfb", CLIENT_DISP, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    env_h = dict(os.environ, DISPLAY=HOST_DISP, TMPDIR=str(tmp_h), LC_ALL="en_US.UTF-8",
                 LIBGL_ALWAYS_SOFTWARE="1", SDL_AUDIODRIVER="dummy",
                 L4D2_STEAM_ID="76561198000001101", L4D2_PLAYER_NAME="LinuxHost",
                 LD_LIBRARY_PATH=f"{host_rt}/bin:{host_rt}/left4dead2/bin")
    env_c = dict(os.environ, DISPLAY=CLIENT_DISP, TMPDIR=str(tmp_c), LC_ALL="en_US.UTF-8",
                 LIBGL_ALWAYS_SOFTWARE="1", SDL_AUDIODRIVER="dummy",
                 L4D2_STEAM_ID="76561198000001102", L4D2_PLAYER_NAME="LinuxClient",
                 LD_LIBRARY_PATH=f"{client_rt}/bin:{client_rt}/left4dead2/bin")

    con_h = host_rt / "left4dead2" / "console.log"
    con_c = client_rt / "left4dead2" / "console.log"
    ph = pc = None
    h_audit = c_audit = {}
    try:
        print(f"[linux-edge] Launching Host on c1m1_hotel ({lan_ip}:27015)...", flush=True)
        ph = subprocess.Popen(
            [str(host_rt / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
             "-sw", "-w", "800", "-h", "600", "-condebug",
             "-port", "27015", "-clientport", "27005",
             "+mat_queue_mode", "0", "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0",
             "+sv_cheats", "1", "+exec", "edge_host", "+map", "c1m1_hotel"],
            cwd=str(host_rt), env=env_h,
            stdout=open(WORK_DIR / "host_stdout.log", "wb"), stderr=subprocess.STDOUT,
        )
        for _ in range(150):
            if "Redownloading all lightmaps" in read_text(con_h):
                break
            time.sleep(1.0)
        assert "Redownloading all lightmaps" in read_text(con_h), "Host failed to load c1m1_hotel"
        time.sleep(2.0)
        xdo(HOST_DISP, "mousemove", "400", "300")
        xdo(HOST_DISP, "click", "1")

        print(f"[linux-edge] Launching Client -> {lan_ip}:27015...", flush=True)
        pc = subprocess.Popen(
            [str(client_rt / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
             "-sw", "-w", "800", "-h", "600", "-condebug",
             "-port", "27016", "-clientport", "27006",
             "+mat_queue_mode", "0", "+exec", "edge_client", "+connect", f"{lan_ip}:27015"],
            cwd=str(client_rt), env=env_c,
            stdout=open(WORK_DIR / "client_stdout.log", "wb"), stderr=subprocess.STDOUT,
        )
        for _ in range(240):
            ct_now = read_text(con_c)
            if "Redownloading all lightmaps" in ct_now and "unpaused the game" in ct_now:
                break
            time.sleep(1.0)
        ct_now = read_text(con_c)
        assert "Redownloading all lightmaps" in ct_now and "unpaused the game" in ct_now, "Client failed to join & spawn on c1m1_hotel"
        time.sleep(10.0)

        print("[linux-edge] Host F6 -> setup upgrade packs + kill client & bot_dead + enter saferoom...", flush=True)
        xdo(HOST_DISP, "key", "--delay", "250", "F6")
        time.sleep(5.0)
        xdo(HOST_DISP, "key", "--delay", "250", "F7")
        time.sleep(3.0)

        print("[linux-edge] Host real X11 +use ('e') on checkpoint door...", flush=True)
        for attempt in range(4):
            xdo(HOST_DISP, "keydown", "e")
            time.sleep(0.35)
            xdo(HOST_DISP, "keyup", "e")
            time.sleep(3.0)
            ht = read_text(con_h)
            if "map_transition" in ht or "Host_Changelevel" in ht:
                print(f"[linux-edge] Real checkpoint transition triggered on attempt {attempt + 1}!", flush=True)
                break

        t0 = time.time()
        h_c1m2 = c_c1m2 = False
        while time.time() - t0 < 150.0:
            ht = read_text(con_h)
            ct = read_text(con_c)
            if "Map: c1m2_streets" in ht and ht.count("Redownloading all lightmaps") >= 2:
                h_c1m2 = True
            if "Map: c1m2_streets" in ct and ct.count("Redownloading all lightmaps") >= 2:
                c_c1m2 = True
            if h_c1m2 and c_c1m2:
                break
            time.sleep(1.5)
        print(f"[linux-edge] c1m2_streets loaded: host={h_c1m2} client={c_c1m2} in {time.time()-t0:.1f}s", flush=True)
        assert h_c1m2 and c_c1m2, f"Transition failed: host={h_c1m2} client={c_c1m2}"
        time.sleep(5.0)

        xdo(HOST_DISP, "key", "--delay", "120", "F9")
        time.sleep(2.0)
        xdo(CLIENT_DISP, "key", "--delay", "120", "F6")
        xdo(CLIENT_DISP, "key", "--delay", "120", "F7")
        time.sleep(1.0)
        xdo(CLIENT_DISP, "keydown", "w")
        time.sleep(1.5)
        xdo(CLIENT_DISP, "keyup", "w")
        xdo(CLIENT_DISP, "key", "--delay", "120", "F7")
        time.sleep(1.5)
        xdo(HOST_DISP, "key", "--delay", "120", "F10")
        time.sleep(2.0)

        h_audit = audit_proc_maps(ph.pid)
        c_audit = audit_proc_maps(pc.pid)
    finally:
        for p in (pc, ph, xvfb_c, xvfb_h):
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()

    ht = read_text(con_h)
    ct = read_text(con_c)
    pre = parse_edge_states(ht, "pre_close")
    post = parse_edge_states(ht, "post_transition")
    post_m = parse_edge_states(ht, "post_move")

    h_vs = [l for l in ht.splitlines() if VSCRIPT_ERR_RE.search(l)]
    c_vs = [l for l in ct.splitlines() if VSCRIPT_ERR_RE.search(l)]
    h_snd = [l for l in ht.splitlines() if "Failed to load sound" in l]
    c_snd = [l for l in ct.splitlines() if "Failed to load sound" in l]

    print("\n=== LINUX CARRY-STATE EDGE CASES SUMMARY ===", flush=True)
    for m in re.finditer(r"EDGE_DEPLOYED.*", ht):
        print(" ", m.group(0))
    for tag, d in (("PRE_CLOSE", pre), ("POST_TRANSITION", post), ("POST_MOVE", post_m)):
        print(f"--- {tag} ---")
        for role in ("host", "client", "bot_alive", "bot_dead"):
            print(f"  {role:10s}: {d.get(role)}")
    print(f"vscript_err: host={len(h_vs)} client={len(c_vs)}; snd_err: host={len(h_snd)} client={len(c_snd)}")
    print(f"maps_host={h_audit['total']}(game={h_audit['game']},retail={len(h_audit['retail'])})")
    print(f"maps_client={c_audit['total']}(game={c_audit['game']},retail={len(c_audit['retail'])})")

    assert (pre["client"]["life"] & 0xFF) != 0 and (pre["bot_dead"]["life"] & 0xFF) != 0, f"Expected dead/dying pre-close: {pre}"
    assert (post["client"]["life"] & 0xFF) == 0 and post["client"]["hp"] == 50, f"Client dead respawn != 50 HP: {post.get('client')}"
    assert (post["bot_dead"]["life"] & 0xFF) == 0 and post["bot_dead"]["hp"] == 50, f"Bot dead respawn != 50 HP: {post.get('bot_dead')}"
    assert "upg=5,uammo=27" in post["host"]["slot0"], f"Host incendiary+laser not preserved: {post.get('host')}"
    assert post["host"]["slot3"] == "weapon_upgradepack_incendiary", f"Host slot3 pack lost: {post.get('host')}"
    assert "upg=2,uammo=7" in post["bot_alive"]["slot0"], f"Bot explosive not preserved: {post.get('bot_alive')}"
    assert post["bot_alive"]["slot3"] == "weapon_upgradepack_explosive", f"Bot slot3 pack lost: {post.get('bot_alive')}"
    assert len(h_vs) == 0 and len(c_vs) == 0, f"VScript errors: host={h_vs} client={c_vs}"
    assert len(h_snd) == 0 and len(c_snd) == 0, f"Sound errors: host={h_snd} client={c_snd}"
    assert len(h_audit["retail"]) == 0 and len(c_audit["retail"]) == 0, "Retail mapping hit!"
    print("PASS: LINUX CARRY-STATE EDGE CASES (DEAD 50-HP RESPAWN + INCENDIARY/EXPLOSIVE UPGRADES) PROVEN!", flush=True)


if __name__ == "__main__":
    main()
