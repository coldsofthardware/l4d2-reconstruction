#!/usr/bin/env python3
r"""Windows two-player non-default campaign carry-state transition harness (c1m1_hotel -> c1m2_streets).

Validates production `PlayerSaveData::Save` / `PlayerSaveData::Restore`
(`game/server/terror/playerchangelevel.cpp`) across a real `+use` (`E`)
checkpoint-door -> `InfoChangelevel` -> `map_transition` -> `Host_Changelevel`
transition for TWO live human players (`WinHost` + `WinClient`) + 2 survivor bots:

Pre-transition non-default state established on `c1m1_hotel` (via `sv_cheats 1`
test setup ONLY; ZERO post-transition mutations and ZERO direct `changelevel`):
  - WinHost:
      * perm HP = 47, temp HP (m_healthBuffer) = 25.0
      * slot 0: weapon_rifle_ak47 (clip1 = 23, reserve ammo = 180)
      * slot 1: weapon_pistol_magnum (clip1 = 6)
      * slot 2: weapon_molotov
      * slot 3: weapon_first_aid_kit
      * slot 4: weapon_pain_pills
  - WinClient:
      * perm HP = 63, temp HP (m_healthBuffer) = 18.0
      * slot 0: weapon_autoshotgun (clip1 = 7, reserve ammo = 42)
      * slot 1: weapon_pistol_magnum (clip1 = 5)
      * slot 2: weapon_pipe_bomb
      * slot 3: weapon_defibrillator
      * slot 4: weapon_adrenaline

Post-transition validation on `c1m2_streets` (NO manual `connect` after transition):
  - Exact per-player pre/post inventory of perm HP, temp HP, survivor character,
    all 5 weapon slots (slot 0..4 classnames), primary clip1 & reserve ammo,
    secondary clip1, active weapon.
  - Client real Win32 'W' movement replicated to Host in `c1m2_streets`.
  - Zero VScript errors, zero missing-sound errors, zero crashes/asserts.
  - Live 32-bit Toolhelp zero-retail audit in BOTH PIDs AFTER transition.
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

RT_HOST = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt")))
RT_CLIENT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2"
WORK_DIR = Path(os.environ["TEMP"]) / "l4d2-win-carry-state"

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


def find_valve_hwnd(pid: int) -> int:
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            p = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid:
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls, 64)
                if cls.value == "Valve001":
                    found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def focus_hwnd(hwnd: int) -> None:
    user32.ClipCursor(None)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0003)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0003)


def click_center(hwnd: int) -> None:
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    user32.SetCursorPos(cx, cy)
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.15)


def audit_toolhelp(pid: int, rt_root: Path) -> dict:
    kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x18, pid)
    if not snap or snap == wt.HANDLE(-1).value:
        return {"total": 0, "game": 0, "retail": ["snapshot_failed"]}
    total = 0
    game = 0
    retail = []
    seen = set()
    rt_l = str(rt_root).lower()
    host_l = str(RT_HOST).lower()
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(me)
        if kernel32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                p = me.szExePath
                pl = p.lower()
                if pl not in seen:
                    seen.add(pl)
                    total += 1
                    if pl.startswith(rt_l) or pl.startswith(host_l):
                        game += 1
                    if any(bad in pl for bad in ("depot_551", "steamclient.dll", "libcef", "mss32", "binkw32")):
                        retail.append(p)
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
function CarryGetHumans() {
    local host = null;
    local client = null;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null) {
        if (!p.IsValid() || !p.IsSurvivor() || IsPlayerABot(p)) continue;
        local nm = p.GetPlayerName();
        if (nm == "WinHost") host = p;
        else if (nm == "WinClient") client = p;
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
        if (nm == "WinHost") {
            p.SetOrigin(hostPos);
            local eye = p.EyePosition();
            local look = Vector(dpos.x + 12.0, dpos.y + 4.0, dpos.z) - eye;
            local yaw = atan2(look.y, look.x) * 180.0 / PI;
            local pitch = -atan2(look.z, sqrt(look.x * look.x + look.y * look.y)) * 180.0 / PI;
            SendToConsole("setang " + pitch + " " + yaw + " 0");
        } else if (nm == "WinClient") {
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
    // Refresh exact health/buffer right before door close so temp-HP decay is minimal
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
    shutil.copy2(RT_HOST / "bin" / "steam_api.dll", RT_CLIENT / "bin" / "steam_api.dll")

    for rt in (RT_HOST, RT_CLIENT):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()

    vscripts = RT_HOST / "left4dead2" / "scripts" / "vscripts"
    vscripts.mkdir(parents=True, exist_ok=True)
    (vscripts / "carry_state_helper.nut").write_text(HELPER_NUT, encoding="utf-8")

    h_cfg = RT_HOST / "left4dead2" / "cfg"
    c_cfg = RT_CLIENT / "left4dead2" / "cfg"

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
        'script CarrySetupNonDefaultState()\n'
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

    env_h = os.environ.copy()
    env_h.update({
        "L4D2_STEAM_ID": "76561198000000001",
        "L4D2_PLAYER_NAME": "WinHost",
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })
    env_c = os.environ.copy()
    env_c.update({
        "L4D2_STEAM_ID": "76561198000000002",
        "L4D2_PLAYER_NAME": "WinClient",
        "TEMP": str(tmp_c), "TMP": str(tmp_c),
    })

    con_h = RT_HOST / "left4dead2" / "console.log"
    con_c = RT_CLIENT / "left4dead2" / "console.log"

    ph = pc = None
    h_audit = {}
    c_audit = {}
    h_trans_ok = False
    c_trans_ok = False

    try:
        print(f"[win-carry] Launching Host (WinHost) on {lan_ip}:27015 c1m1_hotel...", flush=True)
        ph = subprocess.Popen(
            [str(RT_HOST / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "10", "-y", "10", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27015", "+clientport", "27005",
             "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0", "+sv_cheats", "1",
             "+exec", "carry_host", "+map", "c1m1_hotel"],
            cwd=str(RT_HOST), env=env_h,
        )
        t0 = time.time()
        while time.time() - t0 < 60:
            if "Redownloading all lightmaps" in read_text(con_h):
                break
            time.sleep(0.5)
        hh = find_valve_hwnd(ph.pid)
        assert hh, "Host HWND not found"
        focus_hwnd(hh)
        click_center(hh)

        print(f"[win-carry] Launching Client (WinClient) connecting to {lan_ip}:27015...", flush=True)
        pc = subprocess.Popen(
            [str(RT_CLIENT / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "220", "-y", "80", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27016", "+clientport", "27006",
             "+exec", "carry_client", "+connect", f"{lan_ip}:27015"],
            cwd=str(RT_CLIENT), env=env_c,
        )
        t1 = time.time()
        while time.time() - t1 < 60:
            if "Redownloading all lightmaps" in read_text(con_c):
                break
            time.sleep(0.5)
        hc = find_valve_hwnd(pc.pid)
        assert hc, "Client HWND not found"

        # Wait for chapter-1 helicopter intro release so player positioning is unlocked
        time.sleep(16.0)

        focus_hwnd(hh)
        click_center(hh)
        tap_scancode(0x40)  # F6 carry_init -> configure non-default weapons/ammo/HP/temp-HP
        time.sleep(2.5)
        tap_scancode(0x41)  # F7 carry_saferoom -> enter end saferoom & refresh exact HP/temp-HP
        time.sleep(1.5)

        print("[win-carry] Pressing real Win32 'E' (+use) on Host to close checkpoint door...", flush=True)
        tap_scancode(0x12, hold=0.14)  # E

        t2 = time.time()
        while time.time() - t2 < 55.0:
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
            time.sleep(1.0)
        print(f"[win-carry] Post-transition c1m2_streets load: host={h_trans_ok} client={c_trans_ok}", flush=True)

        if h_trans_ok and c_trans_ok:
            time.sleep(4.0)
            focus_hwnd(hh)
            click_center(hh)
            tap_scancode(0x43)  # F9 carry_post (read-only dump + status)
            time.sleep(1.5)

            focus_hwnd(hc)
            click_center(hc)
            tap_scancode(0x40)  # F6 status
            tap_scancode(0x41)  # F7 getpos BEFORE W
            time.sleep(0.5)
            send_scancode(0x11, False)  # W down
            time.sleep(1.2)
            send_scancode(0x11, True)   # W up
            time.sleep(0.5)
            tap_scancode(0x41)  # F7 getpos AFTER W
            time.sleep(0.5)

            focus_hwnd(hh)
            tap_scancode(0x44)  # F10 carry_post_move
            time.sleep(1.5)

        if ph.poll() is None:
            h_audit = audit_toolhelp(ph.pid, RT_HOST)
        if pc.poll() is None:
            c_audit = audit_toolhelp(pc.pid, RT_CLIENT)
    finally:
        for p in (pc, ph):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=6)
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
        "host_toolhelp": h_audit,
        "client_toolhelp": c_audit,
    }
    (WORK_DIR / "carry_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== WINDOWS CARRY-STATE TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
    print(json.dumps(summary, indent=2))
    print("\n--- CARRY STATE LINES ---")
    for l in ht.splitlines():
        if any(k in l for k in ("CARRY_STATE", "CARRY_META", "CARRY_ERR", "map_transition", "Host_Changelevel", "STEAM_1:", "Map:")):
            print(" ", l.strip())


if __name__ == "__main__":
    main()
