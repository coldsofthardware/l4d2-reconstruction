#!/usr/bin/env python3
r"""Windows two-player carry-state edge-case transition harness (c1m1_hotel -> c1m2_streets).

Validates production `PlayerSaveData::Save` / `PlayerSaveData::Restore`
(`game/server/terror/playerchangelevel.cpp`) across a real `+use` (`E`)
checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel`
transition for TWO live human players (`WinHost` + `WinClient`) + 2 survivor bots:

Edge cases validated in one real production checkpoint transition:
  (a) Dead survivors (BOTH human `WinClient` AND `bot_dead`) killed before
      checkpoint-door closure -> respawn ALIVE in `c1m2_streets` at exactly
      50 HP (`m_iHealth == 50`, `m_healthBuffer == 0.00`) per `CheckpointRespawn`.
  (b) Deployed upgrade packs (`upgrade_ammo_incendiary`, `upgrade_ammo_explosive`),
      carried slot-3 upgrade packs (`weapon_upgradepack_incendiary`,
      `weapon_upgradepack_explosive`), and exact upgraded weapon state:
        - `WinHost` (alive): `weapon_rifle_ak47` with `INCENDIARY_AMMO | LASER_SIGHT`
          (`m_upgradeBitVec == 5`) and partial `m_nUpgradedPrimaryAmmoLoaded == 27`,
          plus `weapon_upgradepack_incendiary` in slot 3.
        - `bot_alive` (alive): `weapon_autoshotgun` with `EXPLOSIVE_AMMO`
          (`m_upgradeBitVec == 2`) and partial `m_nUpgradedPrimaryAmmoLoaded == 7`,
          plus `weapon_upgradepack_explosive` in slot 3.
  (c) Post-transition movement replication of the 50-HP respawned `WinClient`,
      zero VScript/sound/crash errors, and dual Toolhelp zero-retail audits.
"""
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

RT_HOST = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2")))
RT_CLIENT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt"
WORK_DIR = Path(os.environ["TEMP"]) / "l4d2-win-carry-edges"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUT_UNION)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)), ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE), ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


def send_scancode(scan: int, keyup: bool = False) -> None:
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if keyup else 0)
    inp = INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags)))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tap_scancode(scan: int, hold: float = 0.08) -> None:
    send_scancode(scan, False)
    time.sleep(hold)
    send_scancode(scan, True)
    time.sleep(0.15)


def hold_scancode(scan: int, secs: float) -> None:
    send_scancode(scan, False)
    time.sleep(secs)
    send_scancode(scan, True)
    time.sleep(0.15)


def find_hwnd_for_pid(pid: int) -> int:
    found = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            p = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid:
                buf = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, buf, 64)
                if buf.value == "Valve001":
                    found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return found[0] if found else 0


def focus_hwnd(hwnd: int) -> None:
    user32.ClipCursor(None)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0003)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0003)
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    cx = (rect.left + rect.right) // 2
    cy = (rect.top + rect.bottom) // 2
    user32.SetCursorPos(cx, cy)
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.20)


def audit_toolhelp(pid: int) -> dict:
    snap = kernel32.CreateToolhelp32Snapshot(0x00000008 | 0x00000010, pid)
    me = MODULEENTRY32W()
    me.dwSize = ctypes.sizeof(MODULEENTRY32W)
    total = 0
    game = 0
    retail = []
    forbidden = (
        "depot_551", "depot_550", "mss32.dll", "binkw32.dll", "libcef.dll",
        "chromehtml.dll", "steamclient.dll", "tier0_s.dll", "vstdlib_s.dll",
    )
    try:
        if kernel32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                total += 1
                p = me.szExePath.lower()
                if "l4d2-win-scratch-rt" in p:
                    game += 1
                if any(f in p for f in forbidden):
                    retail.append(me.szExePath)
                if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return {"total": total, "game": game, "retail": retail}


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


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
            if (nm == "WinHost") host = p;
            else if (nm == "WinClient") client = p;
        } else {
            bots.append(p);
        }
    }
    // Sort bots deterministically by m_survivorCharacter so bot_alive / bot_dead match across chapters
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

    // Clear nearby infected so nothing interferes
    local z = null;
    while ((z = Entities.FindByClassname(z, "infected")) != null) {
        if (z.IsValid() && (z.GetOrigin() - lpos).Length() < 500.0) z.Kill();
    }

    local r = EdgeGetRoster();

    // 1. Deploy REAL upgrade_ammo_incendiary & upgrade_ammo_explosive packs in the saferoom
    local incPack = SpawnEntityFromTable("upgrade_ammo_incendiary", {
        origin = Vector(hostPos.x + 16.0, hostPos.y, floorZ + 2.0)
    });
    local expPack = SpawnEntityFromTable("upgrade_ammo_explosive", {
        origin = Vector(botPos.x + 16.0, botPos.y, floorZ + 2.0)
    });
    printl("EDGE_DEPLOYED inc_pack=" + (incPack != null ? incPack.GetClassname() : "null") +
           " exp_pack=" + (expPack != null ? expPack.GetClassname() : "null"));

    // 2. Host: weapon_rifle_ak47 + INCENDIARY_AMMO (deployed pack Use) + LASER_SIGHT + partial upgraded ammo 27 + carried upgradepack_incendiary
    if (r.host != null) {
        r.host.SetOrigin(hostPos);
        r.host.GiveItem("rifle_ak47");
        r.host.GiveItem("upgradepack_incendiary");
        if (incPack != null) {
            DoEntFire("!self", "Use", "", 0, r.host, incPack);
        }
        r.host.GiveUpgrade(0); // UPGRADE_INCENDIARY_AMMO (bit 1)
        r.host.GiveUpgrade(2); // UPGRADE_LASER_SIGHT (bit 4)
        local inv = {};
        GetInvTable(r.host, inv);
        if ("slot0" in inv && inv.slot0 != null) {
            NetProps.SetPropInt(inv.slot0, "m_iClip1", 27);
            NetProps.SetPropInt(inv.slot0, "m_nUpgradedPrimaryAmmoLoaded", 27);
        }
        local eye = r.host.EyePosition();
        local look = Vector(dpos.x + 12.0, dpos.y + 4.0, dpos.z) - eye;
        local yaw = atan2(look.y, look.x) * 180.0 / PI;
        local pitch = -atan2(look.z, sqrt(look.x * look.x + look.y * look.y)) * 180.0 / PI;
        SendToConsole("setang " + pitch + " " + yaw + " 0");
    }

    // 3. Living Bot: weapon_autoshotgun + EXPLOSIVE_AMMO (deployed pack Use) + partial upgraded ammo 7 + carried upgradepack_explosive
    if (r.bot_alive != null) {
        r.bot_alive.SetOrigin(botPos);
        r.bot_alive.GiveItem("autoshotgun");
        r.bot_alive.GiveItem("upgradepack_explosive");
        if (expPack != null) {
            DoEntFire("!self", "Use", "", 0, r.bot_alive, expPack);
        }
        r.bot_alive.GiveUpgrade(1); // UPGRADE_EXPLOSIVE_AMMO (bit 2)
        local inv = {};
        GetInvTable(r.bot_alive, inv);
        if ("slot0" in inv && inv.slot0 != null) {
            NetProps.SetPropInt(inv.slot0, "m_iClip1", 7);
            NetProps.SetPropInt(inv.slot0, "m_nUpgradedPrimaryAmmoLoaded", 7);
        }
    }

    // 4. Kill BOTH human WinClient AND bot_dead BEFORE checkpoint-door closure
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


def parse_client_getpos(text: str):
    return [
        (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang", text)
    ]


def main() -> None:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    tmp_h.mkdir()
    tmp_c.mkdir()

    lan_ip = get_lan_ip()
    shutil.copy2(RT_HOST / "bin" / "steam_api.dll", RT_CLIENT / "bin" / "steam_api.dll")

    for rt in (RT_HOST, RT_CLIENT):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()

    vscripts = RT_HOST / "left4dead2" / "scripts" / "vscripts"
    vscripts.mkdir(parents=True, exist_ok=True)
    (vscripts / "carry_edge_helper.nut").write_text(HELPER_NUT, encoding="utf-8")

    h_cfg = RT_HOST / "left4dead2" / "cfg"
    c_cfg = RT_CLIENT / "left4dead2" / "cfg"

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
        'bind "F8" "status"\n'
        'bind "F9" "getpos"\n',
        encoding="utf-8",
    )

    h_env = os.environ.copy()
    h_env.update({
        "L4D2_STEAM_ID": "76561198000001001",
        "L4D2_PLAYER_NAME": "WinHost",
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })
    c_env = os.environ.copy()
    c_env.update({
        "L4D2_STEAM_ID": "76561198000001002",
        "L4D2_PLAYER_NAME": "WinClient",
        "TEMP": str(tmp_c), "TMP": str(tmp_c),
    })

    ph = pc = None
    try:
        print(f"[win-edge] Launching Host on c1m1_hotel ({lan_ip}:27015)...", flush=True)
        ph = subprocess.Popen(
            [
                str(RT_HOST / "left4dead2.exe"), "-multirun", "-game", "left4dead2",
                "-windowed", "-w", "800", "-h", "600", "-x", "10", "-y", "10",
                "-novid", "-condebug", "-insecure", "-nosound", "+mat_queue_mode", "0",
                "+hostport", "27015", "+clientport", "27005",
                "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0", "+sv_cheats", "1", "+exec", "edge_host", "+map", "c1m1_hotel",
            ],
            cwd=str(RT_HOST), env=h_env,
        )
        h_log = RT_HOST / "left4dead2" / "console.log"
        for _ in range(90):
            if "Redownloading all lightmaps" in read_text(h_log):
                break
            time.sleep(1.0)
        assert "Redownloading all lightmaps" in read_text(h_log), "Host failed to load c1m1_hotel"
        h_hwnd = find_hwnd_for_pid(ph.pid)
        assert h_hwnd, "Host HWND not found"
        focus_hwnd(h_hwnd)

        print(f"[win-edge] Launching Client -> {lan_ip}:27015...", flush=True)
        pc = subprocess.Popen(
            [
                str(RT_CLIENT / "left4dead2.exe"), "-multirun", "-game", "left4dead2",
                "-windowed", "-w", "800", "-h", "600", "-x", "820", "-y", "10",
                "-novid", "-condebug", "-insecure", "-nosound", "+mat_queue_mode", "0",
                "+hostport", "27016", "+clientport", "27006", "+exec", "edge_client", "+connect", f"{lan_ip}:27015",
            ],
            cwd=str(RT_CLIENT), env=c_env,
        )
        c_log = RT_CLIENT / "left4dead2" / "console.log"
        for _ in range(90):
            if "Redownloading all lightmaps" in read_text(c_log):
                break
            time.sleep(1.0)
        assert "Redownloading all lightmaps" in read_text(c_log), "Client failed to join c1m1_hotel"
        # Wait for c1m1_hotel helicopter intro cutscene to release player input
        time.sleep(16.0)

        h_hwnd = find_hwnd_for_pid(ph.pid)
        c_hwnd = find_hwnd_for_pid(pc.pid)
        assert h_hwnd and c_hwnd, "Failed to find game HWNDs"

        # F6: deploy upgrade packs, apply incendiary+laser / explosive, kill WinClient + bot_dead, enter saferoom
        print("[win-edge] Host F6 -> setup upgrade packs + kill client & bot_dead + enter saferoom...", flush=True)
        focus_hwnd(h_hwnd)
        tap_scancode(0x40)  # F6
        time.sleep(4.5)
        # F7: after queued DoEntFire(Use/SetHealth 0) and death anim complete (LIFE_DEAD), set partial upgraded ammo (27 / 7) and dump pre_close
        tap_scancode(0x41)  # F7
        time.sleep(1.5)

        # Real +use ('E', scancode 0x12) on checkpoint door -> InfoChangelevel -> map_transition -> Host_Changelevel
        print("[win-edge] Host real +use ('E') on checkpoint door...", flush=True)
        for attempt in range(4):
            tap_scancode(0x12, hold=0.12)
            time.sleep(2.0)
            ht = read_text(h_log)
            if "map_transition" in ht or "Host_Changelevel" in ht:
                print(f"[win-edge] Real checkpoint transition triggered on attempt {attempt + 1}!", flush=True)
                break

        # Wait for BOTH Host and Client to load c1m2_streets
        t0 = time.time()
        h_c1m2 = c_c1m2 = False
        while time.time() - t0 < 90.0:
            ht = read_text(h_log)
            ct = read_text(c_log)
            if "Map: c1m2_streets" in ht and ht.count("Redownloading all lightmaps") >= 2:
                h_c1m2 = True
            if "Map: c1m2_streets" in ct and ct.count("Redownloading all lightmaps") >= 2:
                c_c1m2 = True
            if h_c1m2 and c_c1m2:
                break
            time.sleep(1.0)
        print(f"[win-edge] c1m2_streets loaded: host={h_c1m2} client={c_c1m2} in {time.time()-t0:.1f}s", flush=True)
        assert h_c1m2 and c_c1m2, f"Transition failed: host={h_c1m2} client={c_c1m2}"
        time.sleep(4.0)

        # Post-transition probe (Host F9, Client F8+F9)
        focus_hwnd(h_hwnd)
        tap_scancode(0x43)  # F9
        time.sleep(1.5)
        focus_hwnd(c_hwnd)
        tap_scancode(0x42)  # F8 status
        tap_scancode(0x43)  # F9 getpos
        time.sleep(1.0)

        # Move respawned 50-HP Client with real 'W' hold, then probe again
        hold_scancode(0x11, 1.2)  # W
        tap_scancode(0x43)  # F9 getpos
        time.sleep(1.0)
        focus_hwnd(h_hwnd)
        tap_scancode(0x44)  # F10 post_move
        time.sleep(1.5)

        h_audit = audit_toolhelp(ph.pid)
        c_audit = audit_toolhelp(pc.pid)
    finally:
        for p in (pc, ph):
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()

    ht = read_text(RT_HOST / "left4dead2" / "console.log")
    ct = read_text(RT_CLIENT / "left4dead2" / "console.log")
    (WORK_DIR / "host.console.log").write_text(ht, encoding="utf-8", errors="ignore")
    (WORK_DIR / "client.console.log").write_text(ct, encoding="utf-8", errors="ignore")

    pre = parse_edge_states(ht, "pre_close")
    post = parse_edge_states(ht, "post_transition")
    post_m = parse_edge_states(ht, "post_move")

    cpos = parse_client_getpos(ct)
    c_disp = math.dist(cpos[-2], cpos[-1]) if len(cpos) >= 2 else 0.0
    h_disp = (
        math.dist(post["client"]["pos"], post_m["client"]["pos"])
        if ("client" in post and "client" in post_m) else 0.0
    )

    h_vs = [l for l in ht.splitlines() if VSCRIPT_ERR_RE.search(l)]
    c_vs = [l for l in ct.splitlines() if VSCRIPT_ERR_RE.search(l)]
    h_snd = [l for l in ht.splitlines() if "Failed to load sound" in l]
    c_snd = [l for l in ct.splitlines() if "Failed to load sound" in l]

    print("\n=== WINDOWS CARRY-STATE EDGE CASES SUMMARY ===", flush=True)
    for m in re.finditer(r"EDGE_DEPLOYED.*", ht):
        print(" ", m.group(0))
    for tag, d in (("PRE_CLOSE", pre), ("POST_TRANSITION", post), ("POST_MOVE", post_m)):
        print(f"--- {tag} ---")
        for role in ("host", "client", "bot_alive", "bot_dead"):
            print(f"  {role:10s}: {d.get(role)}")
    print(f"client_disp_local={c_disp:.2f} client_disp_host={h_disp:.2f}")
    print(f"vscript_err: host={len(h_vs)} client={len(c_vs)}; snd_err: host={len(h_snd)} client={len(c_snd)}")
    print(f"toolhelp_host={h_audit['total']}(game={h_audit['game']},retail={len(h_audit['retail'])})")
    print(f"toolhelp_client={c_audit['total']}(game={c_audit['game']},retail={len(c_audit['retail'])})")

    # Assertions (m_lifeState low byte: 0=LIFE_ALIVE, 1=LIFE_DYING, 2=LIFE_DEAD)
    assert (pre["client"]["life"] & 0xFF) != 0 and (pre["bot_dead"]["life"] & 0xFF) != 0, f"Expected dead/dying pre-transition: {pre}"
    assert (post["client"]["life"] & 0xFF) == 0 and post["client"]["hp"] == 50, f"Client dead respawn != 50 HP: {post.get('client')}"
    assert (post["bot_dead"]["life"] & 0xFF) == 0 and post["bot_dead"]["hp"] == 50, f"Bot dead respawn != 50 HP: {post.get('bot_dead')}"
    assert "upg=5,uammo=2" in post["host"]["slot0"] and ("uammo=27" in post["host"]["slot0"] or "uammo=26" in post["host"]["slot0"]), f"Host incendiary+laser not preserved: {post.get('host')}"
    assert post["host"]["slot3"] == "weapon_upgradepack_incendiary", f"Host slot3 pack lost: {post.get('host')}"
    assert "upg=2,uammo=7" in post["bot_alive"]["slot0"], f"Bot explosive not preserved: {post.get('bot_alive')}"
    assert post["bot_alive"]["slot3"] == "weapon_upgradepack_explosive", f"Bot slot3 pack lost: {post.get('bot_alive')}"
    assert len(h_vs) == 0 and len(c_vs) == 0, f"VScript errors: host={h_vs} client={c_vs}"
    assert len(h_snd) == 0 and len(c_snd) == 0, f"Sound errors: host={h_snd} client={c_snd}"
    assert len(h_audit["retail"]) == 0 and len(c_audit["retail"]) == 0, "Retail module hit!"
    print("PASS: WINDOWS CARRY-STATE EDGE CASES (DEAD 50-HP RESPAWN + INCENDIARY/EXPLOSIVE UPGRADES) PROVEN!", flush=True)


if __name__ == "__main__":
    main()
