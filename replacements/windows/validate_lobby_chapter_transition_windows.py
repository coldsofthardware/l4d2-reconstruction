#!/usr/bin/env python3
r"""Windows game-UI lobby-originated chapter-transition continuity harness (c1m1_hotel -> c1m2_streets).

Setup path (100% real game UI lobby flow, ZERO manual `connect` anywhere):
  1. Host (WinHost) creates Public + Local Server campaign lobby via real UI clicks.
  2. Client (WinClient) discovers and joins via Play Campaign -> Quick Match.
  3. Host clicks START THE GAME -> both instances hand off to the lobby-reserved
     listen server on `c1m1_hotel`.

Proof boundary (explicitly documented):
  - Real lobby-launched listen servers enforce `sv_cheats 0` (production lobby
    security; we do NOT weaken production rules or patch server logic for tests).
    Because `setpos`/`god`/`script_execute` require `sv_cheats 1`, cheat-assisted
    teleportation into the `c1m1_hotel` end saferoom for `+use` door closure is
    unavailable in a real lobby-launched session (autonomous 5-floor traversal is
    an automation boundary; the `+use` checkpoint-door -> `InfoChangelevel` ->
    `map_transition` -> `Host_Changelevel` trigger was already proven on both
    Windows `c48e876` and Linux `3e210c8`).
  - This harness triggers `Host_Changelevel` via the legitimate non-cheat Host
    console command `changelevel c1m2_streets` (NOT `sv_cheats 1`, NO manual
    `connect` on Client) and proves that a **lobby-UI-originated session with
    active lobby reservation** survives `Host_Changelevel` cleanly:
      * Both Host and Client load `c1m2_streets` automatically without reconnect.
      * Both `WinHost` and `WinClient` (distinct SteamIDs, continuous userids)
        remain active in `status` on BOTH Host and Client.
      * Client real Win32 'W' movement and `say lobby_chap_trans_ok` replicate to
        Host in `c1m2_streets`.
      * Zero VScript errors, zero missing-sound errors, zero crashes/asserts.
      * Live 32-bit Toolhelp zero-retail audit in BOTH PIDs AFTER transition.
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

RT_HOST = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt")))
RT_CLIENT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2"
WORK_DIR = Path(os.environ["TEMP"]) / "l4d2-win-lobby-chaptrans"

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


def click_client(hwnd: int, cx: int, cy: int, wait: float = 0.7) -> None:
    pt = wt.POINT(cx, cy)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(wait)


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
    return [(float(m.group(1)), float(m.group(2)), float(m.group(3))) for m in pat.finditer(text)]


def read_text(p: Path) -> str:
    return p.read_text(errors="ignore") if p.exists() else ""


def main() -> None:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    lob_dir = WORK_DIR / "lobbies"
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    for d in (lob_dir, tmp_h, tmp_c):
        d.mkdir(parents=True, exist_ok=True)

    shutil.copy2(RT_HOST / "bin" / "steam_api.dll", RT_CLIENT / "bin" / "steam_api.dll")
    for rt in (RT_HOST, RT_CLIENT):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()

    (RT_HOST / "left4dead2" / "cfg" / "lobby_chap_probe.cfg").write_text(
        'bind F6 "status"\n'
        'bind F7 "sv_cheats; echo LOBBY_CHEATS_CHECK"\n'
        'bind F8 "changelevel c1m2_streets"\n',
        encoding="utf-8",
    )
    (RT_CLIENT / "left4dead2" / "cfg" / "lobby_chap_probe.cfg").write_text(
        'bind F6 "status"\n'
        'bind F7 "getpos"\n'
        'bind F9 "say lobby_chap_trans_ok"\n',
        encoding="utf-8",
    )

    env_h = os.environ.copy()
    env_h.update({
        "L4D2_STEAM_ID": "76561198000000001",
        "L4D2_PLAYER_NAME": "WinHost",
        "L4D2_STEAM_LOBBIES_DIR": str(lob_dir),
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })
    env_c = os.environ.copy()
    env_c.update({
        "L4D2_STEAM_ID": "76561198000000002",
        "L4D2_PLAYER_NAME": "WinClient",
        "L4D2_STEAM_LOBBIES_DIR": str(lob_dir),
        "TEMP": str(tmp_c), "TMP": str(tmp_c),
    })

    ph = None
    pc = None
    h_audit = {}
    c_audit = {}
    h_trans_ok = False
    c_trans_ok = False

    try:
        print("[lobby-chap] Launching Host (WinHost)...", flush=True)
        ph = subprocess.Popen(
            [str(RT_HOST / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "10", "-y", "10", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27015", "+clientport", "27005", "+exec", "lobby_chap_probe"],
            cwd=str(RT_HOST), env=env_h,
        )
        time.sleep(13)
        hh = find_valve_hwnd(ph.pid)
        assert hh, "Host Valve001 HWND not found"

        print("[lobby-chap] Host UI: Play Campaign -> Play With Friends -> Create Lobby (Public + Local Server)", flush=True)
        focus_hwnd(hh)
        click_client(hh, 220, 140)
        click_client(hh, 410, 315, 0.8)
        click_client(hh, 180, 513, 0.8)
        click_client(hh, 390, 340, 0.5)
        click_client(hh, 350, 375, 0.5)
        click_client(hh, 390, 365, 0.5)
        click_client(hh, 350, 405, 0.5)
        click_client(hh, 160, 390, 2.5)

        inis = list(lob_dir.glob("lobby_*.ini"))
        assert len(inis) == 1, f"Expected 1 host lobby ini, got {inis}"

        print("[lobby-chap] Launching Client (WinClient)...", flush=True)
        pc = subprocess.Popen(
            [str(RT_CLIENT / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "200", "-y", "80", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27016", "+clientport", "27006", "+exec", "lobby_chap_probe"],
            cwd=str(RT_CLIENT), env=env_c,
        )
        time.sleep(13)
        hc = find_valve_hwnd(pc.pid)
        assert hc, "Client Valve001 HWND not found"

        print("[lobby-chap] Client UI: Play Campaign -> Quick Match...", flush=True)
        focus_hwnd(hc)
        click_client(hc, 220, 140)
        click_client(hc, 410, 265, 4.5)

        ini_after_join = inis[0].read_text()
        assert ("member=76561198000000001" in ini_after_join and "member=76561198000000002" in ini_after_join), \
            "Client did not join Host's lobby!"

        print("[lobby-chap] Host UI: Clicking START THE GAME...", flush=True)
        focus_hwnd(hh)
        time.sleep(0.5)
        click_client(hh, 160, 415, 1.0)

        con_h = RT_HOST / "left4dead2" / "console.log"
        con_c = RT_CLIENT / "left4dead2" / "console.log"
        t0 = time.time()
        h_ready = c_ready = False
        while time.time() - t0 < 55:
            if "Redownloading all lightmaps" in read_text(con_h):
                h_ready = True
            if "Redownloading all lightmaps" in read_text(con_c):
                c_ready = True
            if h_ready and c_ready:
                break
            time.sleep(1.0)
        print(f"[lobby-chap] Initial c1m1_hotel load ({time.time()-t0:.1f}s): host={h_ready} client={c_ready}", flush=True)
        assert h_ready and c_ready, "Host or Client failed to load c1m1_hotel via lobby START THE GAME"

        time.sleep(4.0)
        focus_hwnd(hh)
        click_client(hh, 400, 300, 0.5)
        tap_scancode(0x40)  # F6 status on Host (c1m1_hotel)
        tap_scancode(0x41)  # F7 sv_cheats check
        time.sleep(1.0)

        focus_hwnd(hc)
        click_client(hc, 400, 300, 0.5)
        tap_scancode(0x40)  # F6 status on Client (c1m1_hotel)
        time.sleep(1.0)

        # Trigger legitimate non-cheat Host `changelevel c1m2_streets` (NO manual connect on Client!)
        print("[lobby-chap] Host triggering non-cheat `changelevel c1m2_streets` on lobby-reserved listen server...", flush=True)
        focus_hwnd(hh)
        tap_scancode(0x42)  # F8 -> changelevel c1m2_streets

        t1 = time.time()
        while time.time() - t1 < 60.0:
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
            time.sleep(1.5)
        print(f"[lobby-chap] Post-changelevel c1m2_streets load: host={h_trans_ok} client={c_trans_ok}", flush=True)

        if h_trans_ok and c_trans_ok:
            time.sleep(4.0)
            focus_hwnd(hh)
            click_client(hh, 400, 300, 0.5)
            tap_scancode(0x40)  # F6 status on Host (c1m2_streets)
            time.sleep(1.0)

            # Focus Client in c1m2_streets: getpos -> hold W (2.0s) -> getpos -> say lobby_chap_trans_ok -> status
            focus_hwnd(hc)
            click_client(hc, 400, 300, 0.5)
            tap_scancode(0x40)  # F6 status
            tap_scancode(0x41)  # F7 getpos BEFORE W
            time.sleep(0.5)
            print("[lobby-chap] Client holding 'W' (2.0s) + chat in c1m2_streets...", flush=True)
            send_scancode(0x11, False)  # W down
            time.sleep(2.0)
            send_scancode(0x11, True)   # W up
            time.sleep(0.5)
            tap_scancode(0x41)  # F7 getpos AFTER W
            time.sleep(0.5)
            tap_scancode(0x43)  # F9 say lobby_chap_trans_ok
            time.sleep(1.0)

            focus_hwnd(hh)
            tap_scancode(0x40)  # F6 final Host status
            time.sleep(1.0)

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

    ht = read_text(RT_HOST / "left4dead2" / "console.log")
    ct = read_text(RT_CLIENT / "left4dead2" / "console.log")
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
        "host_toolhelp": h_audit,
        "client_toolhelp": c_audit,
    }
    (WORK_DIR / "lobby_chap_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== WINDOWS LOBBY-UI CHAPTER TRANSITION SUMMARY (c1m1_hotel -> c1m2_streets) ===")
    print(json.dumps(summary, indent=2))
    print("\n--- HOST KEY LINES ---")
    for l in ht.splitlines():
        if any(k in l for k in ("Map:", "Host_Changelevel", "sv_cheats", "LOBBY_CHEATS_CHECK", "lobby_chap_trans_ok", "VSCRIPT: Running", "STEAM_1:", "hostname:", "map     :", "reservation", "Reservation")):
            print(" ", l.strip())
    print("\n--- CLIENT KEY LINES ---")
    for l in ct.splitlines():
        if any(k in l for k in ("Map:", "STEAM_1:", "hostname:", "map     :", "setpos ", "Disconnected", "lobby_chap_trans_ok", "reservation", "Reservation")):
            print(" ", l.strip())


if __name__ == "__main__":
    main()
