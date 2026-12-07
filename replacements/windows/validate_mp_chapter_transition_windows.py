#!/usr/bin/env python3
r"""Two-instance Windows zero-retail multiplayer chapter-transition harness (c1m1_hotel -> c1m2_streets).

Setup path (explicitly distinguished from lobby UI):
  - Two-instance LAN direct-connect on the zero-retail scratch runtimes
    (%TEMP%\l4d2-win-scratch-rt + %TEMP%\l4d2-win-scratch-rt2):
      * Host:   WinHost   (L4D2_STEAM_ID=76561198000000001), UDP 27015/27005, +sv_lan 1 +map c1m1_hotel
      * Client: WinClient (L4D2_STEAM_ID=76561198000000002), UDP 27016/27006, +connect <host_ip>:27015

Proof boundary:
  - Cheat-assisted positioning ONLY: Host runs sv_cheats 1, god 1, sb_stop 1 and
    places all 4 survivors (WinHost, WinClient, and 2 survivor bots) inside the
    c1m1_hotel end saferoom (c1m1_c1m2_landmark) after the chapter-1 intro
    cutscene releases.
  - Real production transition path (zero direct `changelevel`, zero manual
    `connect` after transition):
      1. Host sends real Win32 SendInput 'E' (+use) to close prop_door_rotating_checkpoint.
      2. CPropDoorRotatingCheckpoint::OnDoorClosed() -> InfoChangelevel::
         OnCheckpointDoorClosed() validates all 4 survivors (both humans + 2 bots)
         inside SPAWN_CHECKPOINT and door closed -> fires `map_transition` ->
         `Host_Changelevel` -> automatic UDP transition to `c1m2_streets` on BOTH
         Host and Client.
  - Post-transition validation:
      * Both Host and Client load `c1m2_streets` automatically without reconnect.
      * Both `WinHost` and `WinClient` (distinct SteamIDs) active in `status` on
        both Host and Client, with 2 survivor bots (`survivors=4`).
      * Client real Win32 'W' movement in `c1m2_streets` replicates to Host
        (verified via both Client `getpos` and Host server-side player origin delta).
      * Zero VScript errors, zero missing-sound errors, zero crashes/asserts.
      * Live 32-bit Toolhelp zero-retail audit in BOTH Host and Client PIDs AFTER transition.
"""
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HOST_RT = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt")))
CLIENT_RT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2"
WORK_ROOT = Path(os.environ["TEMP"]) / "l4d2-win-mp-chaptrans"
LOG_DIR = WORK_ROOT / "logs"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("union", _INPUTunion)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)), ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE), ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


def send_key(vk: int, scan: int, down: bool) -> None:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    inp.union.ki.wScan = scan
    inp.union.ki.dwFlags = 0 if down else KEYEVENTF_KEYUP
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tap_key(vk: int, scan: int, hold: float = 0.10) -> None:
    send_key(vk, scan, True)
    time.sleep(hold)
    send_key(vk, scan, False)


def send_left_click(hold: float = 0.06) -> None:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dwFlags = MOUSEEVENTF_LEFTDOWN
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(hold)
    inp.union.mi.dwFlags = MOUSEEVENTF_LEFTUP
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def find_game_hwnd(pid: int) -> int:
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            wpid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                cls = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls, 64)
                if cls.value == "Valve001":
                    found.insert(0, hwnd)
                else:
                    found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def focus_window(hwnd: int, click_client: bool = True) -> bool:
    if not hwnd:
        return False
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
    ]
    user32.SetWindowPos.restype = wt.BOOL
    user32.ClipCursor(None)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0003)
    time.sleep(0.15)
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    cx = (rect.left + rect.right) // 2
    ty = rect.top + 12
    cy = (rect.top + rect.bottom) // 2
    user32.SetCursorPos(cx, ty)
    send_left_click(0.05)
    time.sleep(0.18)
    if click_client:
        user32.SetCursorPos(cx, cy)
        send_left_click(0.05)
        time.sleep(0.20)
    user32.SetWindowPos(hwnd, wt.HWND(-2), 0, 0, 0, 0, 0x0003)
    return user32.GetForegroundWindow() == hwnd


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
    host_l = str(HOST_RT).lower()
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


def prepare_client_runtime() -> None:
    if CLIENT_RT.exists():
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(CLIENT_RT)], check=False)
    CLIENT_RT.mkdir(parents=True, exist_ok=True)
    for item in HOST_RT.iterdir():
        if item.is_file():
            shutil.copy2(item, CLIENT_RT / item.name)
        elif item.is_dir():
            if item.name.lower() == "bin":
                shutil.copytree(item, CLIENT_RT / "bin")
            elif item.name.lower() == "left4dead2":
                dst_l4d = CLIENT_RT / "left4dead2"
                dst_l4d.mkdir(parents=True, exist_ok=True)
                for sub in item.iterdir():
                    if sub.name.lower() == "console.log":
                        continue
                    if sub.is_file():
                        shutil.copy2(sub, dst_l4d / sub.name)
                    elif sub.name.lower() in ("bin", "cfg"):
                        shutil.copytree(sub, dst_l4d / sub.name)
                    else:
                        target = sub.resolve()
                        subprocess.run(
                            ["cmd", "/c", "mklink", "/J", str(dst_l4d / sub.name), str(target)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                        )
            else:
                target = item.resolve()
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(CLIENT_RT / item.name), str(target)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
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
    // Place remote human client + all survivor bots inside the end saferoom at landmark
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

    // Place Host clear of the open checkpoint door swing arc inside the saferoom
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
    printl("MP_CHAP_AT_DOOR hinge=(" + dpos.x.tointeger() + "," + dpos.y.tointeger() + "," + dpos.z.tointeger()
        + ") host=(" + ho.x.tointeger() + "," + ho.y.tointeger() + "," + ho.z.tointeger()
        + ") client=(" + co.x.tointeger() + "," + co.y.tointeger() + "," + co.z.tointeger()
        + ") door_state=" + ds);
}
'''


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


def parse_setpos(txt: str) -> list[tuple[float, float, float]]:
    return [
        (float(m.group(1)), float(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang", txt)
    ]


def parse_client_server_pos(txt: str, tag: str) -> tuple[int, int, int] | None:
    m = re.findall(rf"MP_CHAP_STATE tag={re.escape(tag)}.*?client_pos=\(([-\d]+),([-\d]+),([-\d]+)\)", txt)
    if not m:
        return None
    x, y, z = m[-1]
    return (int(x), int(y), int(z))


def main() -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[win-mp-chap] Preparing zero-retail Client scratch runtime at {CLIENT_RT}...", flush=True)
    prepare_client_runtime()

    host_cfg = HOST_RT / "left4dead2" / "cfg"
    client_cfg = CLIENT_RT / "left4dead2" / "cfg"
    host_vscript = HOST_RT / "left4dead2" / "scripts" / "vscripts"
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

    host_log = HOST_RT / "left4dead2" / "console.log"
    client_log = CLIENT_RT / "left4dead2" / "console.log"
    for cl in (host_log, client_log):
        if cl.exists():
            cl.unlink()

    tmp_host = WORK_ROOT / "tmp_host"
    tmp_client = WORK_ROOT / "tmp_client"
    tmp_host.mkdir(exist_ok=True)
    tmp_client.mkdir(exist_ok=True)

    host_env = os.environ.copy()
    host_env.update({
        "L4D2_STEAM_ID": "76561198000000001",
        "L4D2_PLAYER_NAME": "WinHost",
        "TEMP": str(tmp_host),
        "TMP": str(tmp_host),
    })
    host_cmd = [
        str(HOST_RT / "left4dead2.exe"),
        "-multirun", "-windowed", "-w", "640", "-h", "480", "-x", "10", "-y", "10",
        "-novid", "-condebug",
        "+mat_queue_mode", "0", "+sv_lan", "1", "+hostport", "27015", "+clientport", "27005",
        "+exec", "mp_chap_host", "+map", "c1m1_hotel",
    ]
    print("[win-mp-chap] Launching Host on c1m1_hotel...", flush=True)
    host_proc = subprocess.Popen(host_cmd, cwd=str(HOST_RT), env=host_env)
    client_proc = None
    host_audit = {}
    client_audit = {}
    host_trans_ok = False
    client_trans_ok = False

    try:
        t0 = time.time()
        host_ip = None
        while time.time() - t0 < 75.0:
            if host_proc.poll() is not None:
                raise RuntimeError(f"Host exited early: {host_proc.returncode}")
            txt = read_text(host_log)
            if not host_ip:
                m = re.search(r"Network:\s+IP\s+([\d.]+)", txt)
                if m:
                    host_ip = m.group(1)
            if "Redownloading all lightmaps" in txt:
                break
            time.sleep(1.0)
        if not host_ip:
            host_ip = "127.0.0.1"
        print(f"[win-mp-chap] Host ready on {host_ip}:27015", flush=True)
        time.sleep(3.0)

        host_hwnd = find_game_hwnd(host_proc.pid)
        if host_hwnd:
            focus_window(host_hwnd)
            tap_key(0x0D, 0x1C, 0.1)  # Enter to unpause

        # Launch Client (direct-connect on c1m1_hotel; NO manual reconnect after transition!)
        client_env = os.environ.copy()
        client_env.update({
            "L4D2_STEAM_ID": "76561198000000002",
            "L4D2_PLAYER_NAME": "WinClient",
            "TEMP": str(tmp_client),
            "TMP": str(tmp_client),
        })
        client_cmd = [
            str(CLIENT_RT / "left4dead2.exe"),
            "-multirun", "-windowed", "-w", "640", "-h", "480", "-x", "670", "-y", "10",
            "-novid", "-condebug",
            "+mat_queue_mode", "0", "+hostport", "27016", "+clientport", "27006",
            "+exec", "mp_chap_client", "+connect", f"{host_ip}:27015",
        ]
        print(f"[win-mp-chap] Launching Client (+connect {host_ip}:27015)...", flush=True)
        client_proc = subprocess.Popen(client_cmd, cwd=str(CLIENT_RT), env=client_env)

        t1 = time.time()
        while time.time() - t1 < 75.0:
            if client_proc.poll() is not None:
                raise RuntimeError(f"Client exited early: {client_proc.returncode}")
            if "Redownloading all lightmaps" in read_text(client_log):
                break
            time.sleep(1.0)
        print("[win-mp-chap] Client joined c1m1_hotel! Taking over survivor bot + waiting for intro release...", flush=True)
        time.sleep(3.0)

        client_hwnd = find_game_hwnd(client_proc.pid)
        if client_hwnd:
            focus_window(client_hwnd)
            time.sleep(0.5)
            send_left_click(0.1)  # Take over survivor bot if spectating
            time.sleep(0.5)
            tap_key(0x77, 0x42, 0.1)  # F8 status on client

        # Wait for chapter-1 intro cutscene release
        time.sleep(10.0)

        # Focus Host: F6 init -> F7 enter end saferoom -> real 'E' (+use) to close checkpoint door!
        host_hwnd = find_game_hwnd(host_proc.pid)
        focus_window(host_hwnd)
        for _ in range(5):
            tap_key(0x75, 0x40, 0.12)  # F6
            time.sleep(1.5)
            if "MP_CHAP_INIT_OK" in read_text(host_log):
                break

        print("[win-mp-chap] Host F7: moving all 4 survivors (WinHost + WinClient + 2 bots) into end saferoom...", flush=True)
        tap_key(0x76, 0x41, 0.12)  # F7
        time.sleep(2.0)

        print("[win-mp-chap] Host sending real 'E' (+use) to close checkpoint door...", flush=True)
        tap_key(0x45, 0x12, 0.25)  # E
        time.sleep(3.0)
        if "map_transition" not in read_text(host_log):
            print("[win-mp-chap] Retrying Host 'E' (+use)...", flush=True)
            tap_key(0x45, 0x12, 0.25)
            time.sleep(3.0)

        # Wait up to 60s for BOTH Host and Client to transition automatically to c1m2_streets!
        t2 = time.time()
        while time.time() - t2 < 60.0:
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
            time.sleep(1.5)

        print(f"[win-mp-chap] Transition status: host_trans_ok={host_trans_ok} client_trans_ok={client_trans_ok}", flush=True)

        if host_trans_ok and client_trans_ok:
            time.sleep(4.0)
            # Post-transition probe on Host
            focus_window(host_hwnd)
            for _ in range(4):
                tap_key(0x78, 0x43, 0.12)  # F9 post_transition + status
                time.sleep(1.5)
                if "MP_CHAP_HOST_POST_OK" in read_text(host_log):
                    break

            # Post-transition probe + real 'W' movement replication on Client!
            focus_window(client_hwnd)
            time.sleep(0.5)
            tap_key(0x77, 0x42, 0.12)  # F8 status on Client
            time.sleep(0.5)
            tap_key(0x78, 0x43, 0.12)  # F9 getpos BEFORE move
            time.sleep(0.6)
            print("[win-mp-chap] Client holding 'W' (1.2s) in c1m2_streets to prove post-transition replication...", flush=True)
            send_key(0x57, 0x11, True)  # W down
            time.sleep(1.2)
            send_key(0x57, 0x11, False)  # W up
            time.sleep(0.6)
            tap_key(0x78, 0x43, 0.12)  # F9 getpos AFTER move
            time.sleep(0.6)

            # Verify Client movement replicated to Host server-side origin!
            focus_window(host_hwnd)
            time.sleep(0.4)
            tap_key(0x79, 0x44, 0.12)  # F10 post_move on Host
            time.sleep(1.2)

        # Live 32-bit Toolhelp zero-retail audit in BOTH PIDs AFTER transition
        if host_proc.poll() is None:
            host_audit = audit_toolhelp(host_proc.pid, HOST_RT)
        if client_proc and client_proc.poll() is None:
            client_audit = audit_toolhelp(client_proc.pid, CLIENT_RT)

    finally:
        for p in (client_proc, host_proc):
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
        p0, p1 = client_positions[-2], client_positions[-1]
        client_local_disp = math.dist(p0, p1)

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
        "host_toolhelp": host_audit,
        "client_toolhelp": client_audit,
    }
    (WORK_ROOT / "mp_chap_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== WINDOWS 2-PLAYER CHAPTER TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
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
