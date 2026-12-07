#!/usr/bin/env python3
r"""Two-instance Windows LAN/listen-server multiplayer validation harness for the zero-retail L4D2 runtime.

Creates a second zero-retail scratch runtime (%TEMP%\l4d2-win-scratch-rt2) cloned from
%TEMP%\l4d2-win-scratch-rt (using junctions for large content directories), launches:
  - Host:   L4D2_STEAM_ID=76561198000000001, L4D2_PLAYER_NAME=WinHost,   UDP 27015/27005, -multirun, +sv_lan 1 +map c1m1_hotel
  - Client: L4D2_STEAM_ID=76561198000000002, L4D2_PLAYER_NAME=WinClient, UDP 27016/27006, -multirun, +connect <host_ip>:27015

Proves:
  1. Offline Steam auth & UDP connection on non-loopback IPv4 with zero kicks/drops.
  2. Both players active in `status` on BOTH Host and Client with distinct SteamIDs.
  3. Client X11/Win32 SendInput bot takeover + WASD movement + primary fire replicated to Host
     (bot removed from BOTH Host and Client `status`, Client position changed, Host logs `weapon_fire`).
  4. Zero VScript errors and zero `Failed to load sound` warnings on both instances.
  5. Live 32-bit Toolhelp audit in BOTH Host and Client PIDs proving 0 retail depot_551 executable binaries.
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

REPO = Path(r"C:\Users\Administrator\repos\l4d2-reconstruction")
HOST_RT = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt")))
CLIENT_RT = Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt2"
DEPOT_551 = REPO / "steamcmd" / "steamapps" / "content" / "app_550" / "depot_551"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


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


def send_key(vk: int, scan: int, down: bool) -> None:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    inp.union.ki.wScan = scan
    inp.union.ki.dwFlags = 0 if down else KEYEVENTF_KEYUP
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tap_key(vk: int, scan: int, hold: float = 0.08) -> None:
    send_key(vk, scan, True)
    time.sleep(hold)
    send_key(vk, scan, False)


def send_left_click(hold: float = 0.08) -> None:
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


def focus_window(hwnd: int) -> bool:
    if not hwnd:
        return False
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
    ]
    user32.SetWindowPos.restype = wt.BOOL
    # Release any Source engine ClipCursor lock held by the previously focused window
    user32.ClipCursor(None)
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0003)  # HWND_TOPMOST
    time.sleep(0.15)
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    # Click the title bar first so the OS switches foreground without sending a game shot,
    # then click client center to focus Source input
    cx = (rect.left + rect.right) // 2
    ty = rect.top + 12
    cy = (rect.top + rect.bottom) // 2
    user32.SetCursorPos(cx, ty)
    send_left_click(0.05)
    time.sleep(0.2)
    user32.SetCursorPos(cx, cy)
    send_left_click(0.05)
    time.sleep(0.3)
    user32.SetWindowPos(hwnd, wt.HWND(-2), 0, 0, 0, 0, 0x0003)  # HWND_NOTOPMOST
    return user32.GetForegroundWindow() == hwnd


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("GlblcntUsage", wt.DWORD), ("ProccntUsage", wt.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)), ("modBaseSize", wt.DWORD),
        ("hModule", wt.HMODULE), ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


def enum_modules_32(pid: int) -> list[str]:
    kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x18, pid)
    paths = []
    seen = set()
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(me)
        if kernel32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                p = me.szExePath
                if p.lower() not in seen:
                    seen.add(p.lower())
                    paths.append(p)
                if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return paths


def prepare_client_runtime() -> None:
    """Create a clean second zero-retail scratch runtime sharing content via junctions."""
    if CLIENT_RT.exists():
        # Remove only non-junction files/dirs cleanly
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(CLIENT_RT)], check=False)
    CLIENT_RT.mkdir(parents=True, exist_ok=True)
    # Copy top-level files (left4dead2.exe, steam_appid.txt, etc.)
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
                    if sub.name.lower() in ("console.log",):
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


def parse_setpos(txt: str) -> list[tuple[float, float, float, float, float]]:
    return [
        tuple(float(m.group(i)) for i in range(1, 6))
        for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang\s+([-\d.]+)\s+([-\d.]+)", txt)
    ]


def parse_status_blocks(txt: str) -> list[list[str]]:
    blocks = []
    cur = None
    for line in txt.splitlines():
        if line.startswith("# userid name"):
            cur = []
        elif cur is not None:
            if line.strip() == "#end":
                blocks.append(cur)
                cur = None
            elif line.startswith("#"):
                cur.append(line.strip())
    return blocks


def main() -> None:
    print(f"[win-mp] Preparing zero-retail Client scratch runtime at {CLIENT_RT}...", flush=True)
    prepare_client_runtime()

    for rt in (HOST_RT, CLIENT_RT):
        (rt / "left4dead2" / "cfg" / "mp_probe.cfg").write_text(
            'bind "F8" "status"\nbind "F9" "getpos"\nbind "F11" "sv_cheats 1; display_game_events 1"\n'
        )
        cl = rt / "left4dead2" / "console.log"
        if cl.exists():
            cl.unlink()

    host_log = HOST_RT / "left4dead2" / "console.log"
    client_log = CLIENT_RT / "left4dead2" / "console.log"

    tmp_host = Path(os.environ["TEMP"]) / "l4d2-win-mp-tmp-host"
    tmp_client = Path(os.environ["TEMP"]) / "l4d2-win-mp-tmp-client"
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
        "+exec", "mp_probe", "+map", "c1m1_hotel",
    ]
    print(f"[win-mp] Launching Host: {' '.join(host_cmd)}", flush=True)
    host_proc = subprocess.Popen(host_cmd, cwd=str(HOST_RT), env=host_env)
    client_proc = None
    host_mods = []
    client_mods = []

    try:
        t0 = time.time()
        host_ip = None
        while time.time() - t0 < 75.0:
            if host_proc.poll() is not None:
                print(f"[win-mp] Host exited early: {host_proc.returncode}", flush=True)
                return
            if host_log.is_file():
                ht = host_log.read_text(errors="replace")
                if "Survivor unpaused the game" in ht or "WinHost unpaused the game" in ht:
                    # Extract non-loopback IPv4 bound by engine
                    m = re.search(r"NET_GetBindAddresses found (\d+\.\d+\.\d+\.\d+):", ht)
                    host_ip = m.group(1) if m else "172.16.255.2"
                    print(f"[win-mp] Host active on c1m1_hotel at t={time.time() - t0:.1f}s (host_ip={host_ip})", flush=True)
                    break
            time.sleep(1.0)
        if not host_ip:
            print("[win-mp] Timed out waiting for Host", flush=True)
            return

        # Enable post-map game-event logging on Host so Client's weapon_fire events are logged server-side
        host_hwnd = find_game_hwnd(host_proc.pid)
        focus_window(host_hwnd)
        tap_key(0x7A, 0x57)  # F11 -> sv_cheats 1; display_game_events 1
        time.sleep(0.5)

        client_env = os.environ.copy()
        client_env.update({
            "L4D2_STEAM_ID": "76561198000000002",
            "L4D2_PLAYER_NAME": "WinClient",
            "TEMP": str(tmp_client),
            "TMP": str(tmp_client),
        })
        client_cmd = [
            str(CLIENT_RT / "left4dead2.exe"),
            "-multirun", "-windowed", "-w", "640", "-h", "480", "-x", "660", "-y", "10",
            "-novid", "-condebug",
            "+mat_queue_mode", "0", "+hostport", "27016", "+clientport", "27006",
            "+exec", "mp_probe", "+connect", f"{host_ip}:27015",
        ]
        print(f"[win-mp] Launching Client: {' '.join(client_cmd)}", flush=True)
        client_proc = subprocess.Popen(client_cmd, cwd=str(CLIENT_RT), env=client_env)

        t1 = time.time()
        connected = False
        while time.time() - t1 < 75.0:
            if client_proc.poll() is not None:
                print(f"[win-mp] Client exited early: {client_proc.returncode}", flush=True)
                return
            if client_log.is_file() and "Redownloading all lightmaps" in client_log.read_text(errors="replace"):
                connected = True
                print(f"[win-mp] Client connected & loaded c1m1_hotel at t={time.time() - t1:.1f}s", flush=True)
                break
            time.sleep(1.0)
        if not connected:
            print("[win-mp] Timed out waiting for Client to load map", flush=True)
            return

        time.sleep(4.0)
        client_hwnd = find_game_hwnd(client_proc.pid)
        print(f"[win-mp] HWNDs: Host={hex(host_hwnd)} Client={hex(client_hwnd)}", flush=True)

        # Pre-takeover status on BOTH Host and Client, and baseline getpos on Client
        focus_window(host_hwnd)
        tap_key(0x77, 0x42)  # F8 -> status
        time.sleep(0.6)
        focus_window(client_hwnd)
        tap_key(0x77, 0x42)  # F8 -> status
        tap_key(0x78, 0x43)  # F9 -> getpos (observer/pre-takeover)
        time.sleep(0.8)

        # Trigger Client bot takeover (left click) + WASD movement + 3x primary fire
        print("[win-mp] Injecting Client bot takeover click + W movement (2.5s) + 3x primary fire...", flush=True)
        send_left_click(0.10)
        time.sleep(1.5)
        tap_key(0x78, 0x43)  # F9 -> getpos (post-takeover before W)
        time.sleep(0.4)
        send_key(0x57, 0x11, True)   # W down
        time.sleep(2.5)
        send_key(0x57, 0x11, False)  # W up
        time.sleep(0.5)
        tap_key(0x78, 0x43)  # F9 -> getpos (post-movement)
        time.sleep(0.4)
        for _ in range(3):
            send_left_click(0.10)
            time.sleep(0.35)
        time.sleep(1.0)

        # Post-takeover status on BOTH Client and Host
        tap_key(0x77, 0x42)  # F8 -> status (Client)
        time.sleep(0.6)
        focus_window(host_hwnd)
        tap_key(0x77, 0x42)  # F8 -> status (Host)
        time.sleep(0.8)

        # Live 32-bit Toolhelp audit on BOTH processes during active multiplayer
        host_mods = enum_modules_32(host_proc.pid)
        client_mods = enum_modules_32(client_proc.pid)
        print(f"[win-mp] Alive: Host={host_proc.poll() is None} ({len(host_mods)} mods), Client={client_proc.poll() is None} ({len(client_mods)} mods)", flush=True)
    finally:
        for p in (client_proc, host_proc):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()

    ht = host_log.read_text(errors="replace") if host_log.is_file() else ""
    ct = client_log.read_text(errors="replace") if client_log.is_file() else ""

    h_blocks = parse_status_blocks(ht)
    c_blocks = parse_status_blocks(ct)
    print("\n=== HOST STATUS BLOCKS (PRE -> POST TAKEOVER) ===")
    for i, b in enumerate(h_blocks):
        print(f"  [Host status #{i}]")
        for ln in b:
            print(f"    {ln}")
    print("\n=== CLIENT STATUS BLOCKS (PRE -> POST TAKEOVER) ===")
    for i, b in enumerate(c_blocks):
        print(f"  [Client status #{i}]")
        for ln in b:
            print(f"    {ln}")

    c_poses = parse_setpos(ct)
    print("\n=== CLIENT POSITION PROGRESSION ===")
    for i, p in enumerate(c_poses):
        print(f"  client_pos[{i}]: ({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f}) yaw={p[4]:.2f}")
    if len(c_poses) >= 2:
        d = math.hypot(c_poses[-1][0] - c_poses[-2][0], c_poses[-1][1] - c_poses[-2][1])
        print(f"  Client W-hold displacement: {d:.2f} Hammer units")

    h_wfire = [ln for ln in ht.splitlines() if "weapon_fire" in ln]
    print("\n=== REPLICATION & REGRESSION SUMMARY ===")
    print(f"  Host weapon_fire events logged: {len(h_wfire)}")
    print(f"  Host VScript errors: {ht.count('AN ERROR HAS OCCURED')}, Failed to load sound: {ht.count('Failed to load sound')}")
    print(f"  Client VScript errors: {ct.count('AN ERROR HAS OCCURED')}, Failed to load sound: {ct.count('Failed to load sound')}")
    for ln in ht.splitlines():
        if any(k in ln for k in ("unpaused the game", "connected", "dropped", "kicked", "Steam", "Players:")):
            if "Server using" not in ln and "RememberIP" not in ln:
                print(f"  [Host] {ln}")

    # Live Toolhelp retail depot_551 check on BOTH PIDs
    depot_hashes = {}
    for ext in ("*.dll", "*.exe", "*.asi", "*.flt"):
        for f in DEPOT_551.rglob(ext):
            try:
                depot_hashes[sha256_file(f)] = str(f.relative_to(DEPOT_551))
            except OSError:
                pass

    print("\n=== LIVE TOOLHELP MODULE AUDIT (BOTH PIDS) ===")
    for label, mods in (("Host", host_mods), ("Client", client_mods)):
        non_os = [p for p in mods if not p.lower().startswith("c:\\windows\\")]
        hits = []
        for p in non_os:
            fp = Path(p)
            if fp.is_file():
                h = sha256_file(fp)
                if h in depot_hashes:
                    hits.append((p, depot_hashes[h]))
        print(f"  {label}: total={len(mods)}, non-OS={len(non_os)}, retail depot_551 hits={len(hits)}")
        for p, rel in hits:
            print(f"    RETAIL HIT: {p} ({rel})")


if __name__ == "__main__":
    main()
