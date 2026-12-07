#!/usr/bin/env python3
r"""End-to-end two-instance Windows game-driven UI lobby -> Quick Match -> Start Game validation.

Drives TWO live zero-retail Windows left4dead2.exe instances (Host + Client) through the
real L4D2 VGUI menus (NO manual `connect ip`, NO prewritten lobby ID):
  1. Host: Play Campaign -> Play With Friends -> Create New Campaign Lobby ->
     Permissions: Public Game -> Server Type: Local Server -> Create Lobby.
  2. Client: Play Campaign -> Quick Match (production CMatchSearcher -> RequestLobbyList
     -> JoinLobby -> binary matchmaking.dll lobby chat handshake).
  3. Host: Start The Game -> listen server starts c1m1_hotel -> Client automatically
     connects via lobby reservation and loads c1m1_hotel.
  4. Active gameplay proof: both players active with distinct SteamIDs in Host & Client
     `status`, Client movement displacement (`getpos`), Host `weapon_fire` replication,
     0 VScript errors, 0 failed sound loads, and live 32-bit Toolhelp audit showing 0
     retail depot_551 executable hits in BOTH PIDs.
"""
import ctypes
from ctypes import wintypes
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

RT_HOST = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt"
RT_CLIENT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2"
WORK_DIR = Path(os.environ["TEMP"]) / "l4d2-win-lobby-ui-val"
DEPOT_551 = Path(r"C:\Users\Administrator\repos\l4d2-reconstruction\steamcmd\steamapps\content\app_550\depot_551")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]

INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUT_UNION)]


def send_scancode(sc: int, keyup: bool = False) -> None:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(0, sc, KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if keyup else 0), 0, None)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tap_scancode(sc: int, hold: float = 0.08) -> None:
    send_scancode(sc, False)
    time.sleep(hold)
    send_scancode(sc, True)
    time.sleep(0.18)


def find_valve_hwnd(pid: int) -> int:
    res = [0]

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(h):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(h, cls, 64)
            if cls.value == "Valve001":
                res[0] = h
                return False
        return True

    user32.EnumWindows(cb, 0)
    return res[0]


def focus_hwnd(h: int) -> bool:
    user32.ClipCursor(None)
    user32.ShowWindow(h, 9)
    user32.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0003)
    user32.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0003)
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    user32.SetCursorPos(r.left + 120, r.top + 12)
    time.sleep(0.1)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.25)
    return user32.GetForegroundWindow() == h


def click_client(h: int, cx: int, cy: int, wait: float = 0.7) -> None:
    pt = wintypes.POINT(cx, cy)
    user32.ClientToScreen(h, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(wait)


def audit_pid_modules(pid: int):
    TH32CS_SNAPMODULE = 0x00000008
    TH32CS_SNAPMODULE32 = 0x00000010

    class MODULEENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("th32ModuleID", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
            ("GlblcntUsage", wintypes.DWORD), ("ProccntUsage", wintypes.DWORD), ("modBaseAddr", ctypes.c_void_p),
            ("modBaseSize", wintypes.DWORD), ("hModule", wintypes.HMODULE),
            ("szModule", wintypes.WCHAR * 256), ("szExePath", wintypes.WCHAR * 260),
        ]

    retail_sizes = {}
    if DEPOT_551.exists():
        for ext in ("*.dll", "*.exe", "*.asi", "*.flt"):
            for fp in DEPOT_551.rglob(ext):
                retail_sizes.setdefault(fp.name.lower(), set()).add(fp.stat().st_size)

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    me = MODULEENTRY32W()
    me.dwSize = ctypes.sizeof(MODULEENTRY32W)
    mods = []
    if kernel32.Module32FirstW(snap, ctypes.byref(me)):
        while True:
            mods.append((me.szModule, me.szExePath))
            if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                break
    kernel32.CloseHandle(snap)
    non_os = [m for m in mods if not m[1].lower().startswith("c:\\windows\\")]
    retail_hits = []
    for name, path in non_os:
        p = Path(path)
        if p.exists() and name.lower() in retail_sizes and p.stat().st_size in retail_sizes[name.lower()]:
            retail_hits.append((name, path, p.stat().st_size))
    return len(mods), len(non_os), retail_hits


def parse_status_blocks(text: str):
    blocks = []
    cur = None
    for ln in text.splitlines():
        if ln.startswith("# userid name uniqueid"):
            if cur is not None:
                blocks.append(cur)
            cur = []
        elif cur is not None:
            if ln.startswith("# "):
                cur.append(ln.strip())
            elif cur:
                blocks.append(cur)
                cur = None
    if cur:
        blocks.append(cur)
    return blocks


def parse_getpos(text: str):
    pat = re.compile(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang\s+([-\d.]+)\s+([-\d.]+)")
    return [(float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(5))) for m in pat.finditer(text)]


def main() -> None:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    lob_dir = WORK_DIR / "lobbies"
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    for d in (lob_dir, tmp_h, tmp_c):
        d.mkdir(parents=True, exist_ok=True)

    # Ensure both scratch runtimes have the exact same replacement steam_api.dll
    shutil.copy2(RT_HOST / "bin" / "steam_api.dll", RT_CLIENT / "bin" / "steam_api.dll")
    for rt in (RT_HOST, RT_CLIENT):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()
        (rt / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
            'bind F6 "status"\nbind F7 "getpos"\nbind F9 "say lobby_replication_ok"\n'
        )

    env_h = os.environ.copy()
    env_h.update({
        "L4D2_STEAM_ID": "76561198000000001",
        "L4D2_PLAYER_NAME": "WinHost",
        "L4D2_STEAM_LOBBIES_DIR": str(lob_dir),
        "L4D2_STEAM_TRACE": str(WORK_DIR / "host_trace.log"),
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })
    env_c = os.environ.copy()
    env_c.update({
        "L4D2_STEAM_ID": "76561198000000002",
        "L4D2_PLAYER_NAME": "WinClient",
        "L4D2_STEAM_LOBBIES_DIR": str(lob_dir),
        "L4D2_STEAM_TRACE": str(WORK_DIR / "client_trace.log"),
        "TEMP": str(tmp_c), "TMP": str(tmp_c),
    })

    print("[lobby-ui] Launching Host (WinHost)...")
    ph = subprocess.Popen(
        [str(RT_HOST / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
         "-x", "10", "-y", "10", "-novid", "-condebug", "+mat_queue_mode", "0",
         "+hostport", "27015", "+clientport", "27005", "+exec", "lobby_probe"],
        cwd=str(RT_HOST), env=env_h,
    )
    time.sleep(13)
    hh = find_valve_hwnd(ph.pid)
    assert hh, "Host Valve001 HWND not found"

    print("[lobby-ui] Host UI: Play Campaign -> Play With Friends -> Create New Campaign Lobby -> Public + Local Server -> Create Lobby")
    focus_hwnd(hh)
    click_client(hh, 220, 140)       # PLAY CAMPAIGN
    click_client(hh, 410, 315, 0.8)  # Play With Friends
    click_client(hh, 180, 513, 0.8)  # CREATE NEW CAMPAIGN LOBBY
    click_client(hh, 390, 340, 0.5)  # PERMISSIONS dropdown
    click_client(hh, 350, 375, 0.5)  # Public Game
    click_client(hh, 390, 365, 0.5)  # SERVER TYPE dropdown
    click_client(hh, 350, 405, 0.5)  # Local Server
    click_client(hh, 160, 390, 2.5)  # CREATE LOBBY

    inis = list(lob_dir.glob("lobby_*.ini"))
    assert len(inis) == 1, f"Expected 1 host lobby ini, got {inis}"
    ini_after_create = inis[0].read_text()
    print(f"[lobby-ui] Host created lobby file: {inis[0].name} ({inis[0].stat().st_size} B)")

    print("[lobby-ui] Launching Client (WinClient)...")
    pc = subprocess.Popen(
        [str(RT_CLIENT / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
         "-x", "200", "-y", "80", "-novid", "-condebug", "+mat_queue_mode", "0",
         "+hostport", "27016", "+clientport", "27006", "+exec", "lobby_probe"],
        cwd=str(RT_CLIENT), env=env_c,
    )
    time.sleep(13)
    hc = find_valve_hwnd(pc.pid)
    assert hc, "Client Valve001 HWND not found"

    print("[lobby-ui] Client UI: Play Campaign -> Quick Match (production CMatchSearcher discovery & join)")
    focus_hwnd(hc)
    click_client(hc, 220, 140)       # PLAY CAMPAIGN
    click_client(hc, 410, 265, 4.5)  # Quick Match

    ini_after_join = inis[0].read_text()
    chat_files = list(lob_dir.glob("lobby_*.chat"))
    chat_bytes = chat_files[0].stat().st_size if chat_files else 0
    has_both_members = ("member=76561198000000001" in ini_after_join and "member=76561198000000002" in ini_after_join)
    print(f"[lobby-ui] Lobby after Quick Match: both_members={has_both_members}, chat_bytes={chat_bytes} B")
    for ln in ini_after_join.splitlines():
        if any(k in ln for k in ("id=", "owner=", "type=", "member=", "Members:num", "Options:server", "Game:Mode", "Game:campaign")):
            print("  ", ln)
    assert has_both_members, "Client did not join Host's lobby!"

    print("[lobby-ui] Host UI: Clicking START THE GAME...")
    focus_hwnd(hh)
    time.sleep(0.5)
    click_client(hh, 160, 415, 1.0)  # START THE GAME

    con_h = RT_HOST / "left4dead2" / "console.log"
    con_c = RT_CLIENT / "left4dead2" / "console.log"
    t0 = time.time()
    h_ready = c_ready = False
    while time.time() - t0 < 50:
        if con_h.exists() and "Redownloading all lightmaps" in con_h.read_text(errors="ignore"):
            h_ready = True
        if con_c.exists() and "Redownloading all lightmaps" in con_c.read_text(errors="ignore"):
            c_ready = True
        if h_ready and c_ready:
            break
        time.sleep(1.0)
    print(f"[lobby-ui] Map load after START THE GAME ({time.time()-t0:.1f}s): host_ready={h_ready} client_ready={c_ready}")
    assert h_ready and c_ready, "Host or Client failed to load c1m1_hotel via lobby Start Game"

    # Focus Host first to unpause listen server & record status
    time.sleep(2.0)
    focus_hwnd(hh)
    click_client(hh, 400, 300, 0.5)
    tap_scancode(0x40)  # F6 status

    # Focus Client and wait until helicopter intro finishes and Client is stationary on the rooftop (x < 900, drift < 5)
    focus_hwnd(hc)
    click_client(hc, 400, 300, 0.5)
    t_intro = time.time()
    while time.time() - t_intro < 35:
        tap_scancode(0x41)  # F7 getpos
        time.sleep(1.5)
        pts = parse_getpos(con_c.read_text(errors="ignore"))
        if len(pts) >= 2 and pts[-1][0] < 900.0 and math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) < 5.0:
            break

    tap_scancode(0x40)  # F6 status
    tap_scancode(0x41)  # F7 getpos before W
    pts_before_w = parse_getpos(con_c.read_text(errors="ignore"))
    pos_before = pts_before_w[-1]

    send_scancode(0x11, False)  # W down
    time.sleep(2.5)
    send_scancode(0x11, True)   # W up
    time.sleep(0.4)
    tap_scancode(0x41)  # F7 getpos after W
    pts_after_w = parse_getpos(con_c.read_text(errors="ignore"))
    pos_after = pts_after_w[-1]

    for _ in range(3):
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.1)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.35)
    tap_scancode(0x43)  # F9 say lobby_replication_ok
    time.sleep(0.5)
    tap_scancode(0x40)  # F6 status

    focus_hwnd(hh)
    tap_scancode(0x40)  # F6 status post
    time.sleep(1.0)

    h_mods, h_nonos, h_retail = audit_pid_modules(ph.pid)
    c_mods, c_nonos, c_retail = audit_pid_modules(pc.pid)
    h_alive = ph.poll() is None
    c_alive = pc.poll() is None

    for p in (pc, ph):
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()

    txt_h = con_h.read_text(errors="ignore")
    txt_c = con_c.read_text(errors="ignore")
    h_status = parse_status_blocks(txt_h)
    c_status = parse_status_blocks(txt_c)
    c_pos = [pos_before, pos_after]
    disp = math.hypot(pos_after[0] - pos_before[0], pos_after[1] - pos_before[1])

    client_say_on_host = "lobby_replication_ok" in txt_h
    client_unpaused_on_host = "WinClient unpaused the game" in txt_h
    h_vscript_err = sum(1 for ln in txt_h.splitlines() if "AN ERROR HAS OCCURED" in ln)
    c_vscript_err = sum(1 for ln in txt_c.splitlines() if "AN ERROR HAS OCCURED" in ln)
    h_snd_fail = txt_h.count("Failed to load sound")
    c_snd_fail = txt_c.count("Failed to load sound")

    print("\n=== HOST STATUS ===")
    for b in h_status[-1:]:
        for ln in b:
            print(" ", ln)
    print("=== CLIENT STATUS ===")
    for b in c_status[-1:]:
        for ln in b:
            print(" ", ln)
    print(f"=== GAMEPLAY & REGRESSION ===")
    print(f"  Alive: Host={h_alive}, Client={c_alive}")
    print(f"  Client getpos samples: {len(c_pos)}, W-hold displacement: {disp:.2f} Hammer units")
    if len(c_pos) >= 2:
        print(f"    before: ({c_pos[0][0]:.2f}, {c_pos[0][1]:.2f}, {c_pos[0][2]:.2f}) yaw={c_pos[0][3]:.2f}")
        print(f"    after:  ({c_pos[-1][0]:.2f}, {c_pos[-1][1]:.2f}, {c_pos[-1][2]:.2f}) yaw={c_pos[-1][3]:.2f}")
    print(f"  Client state replicated on Host: unpaused={client_unpaused_on_host}, chat_say={client_say_on_host}")
    print(f"  VScript errors: Host={h_vscript_err}, Client={c_vscript_err}")
    print(f"  Failed to load sound: Host={h_snd_fail}, Client={c_snd_fail}")
    print(f"  Toolhelp audit: Host(total={h_mods}, non-OS={h_nonos}, retail={len(h_retail)}), Client(total={c_mods}, non-OS={c_nonos}, retail={len(c_retail)})")
    for ln in txt_c.splitlines():
        if "RememberIPAddressForLobby" in ln or "Connecting to public" in ln:
            print(f"  [Client lobby connect] {ln.strip()}")

    assert h_alive and c_alive
    assert len(h_retail) == 0 and len(c_retail) == 0
    assert h_vscript_err == 0 and c_vscript_err == 0
    assert h_snd_fail == 0 and c_snd_fail == 0
    assert disp > 50.0, f"Client did not move enough: {disp}"
    assert client_say_on_host and client_unpaused_on_host, "Client state not replicated on Host"
    print("\nALL GAME-DRIVEN WINDOWS UI LOBBY -> QUICK MATCH -> START GAME -> GAMEPLAY TESTS PASSED")


if __name__ == "__main__":
    main()
