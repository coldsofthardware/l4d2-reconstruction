#!/usr/bin/env python3
r"""Interactive Win32 gameplay validation harness for the zero-retail Windows L4D2 runtime.

Boots %TEMP%\l4d2-win-scratch-rt\left4dead2.exe on +map c1m1_hotel, waits for active gameplay
("Survivor unpaused the game"), injects real Win32 SendInput mouse-look, WASD movement,
and primary fire, measures exact before/after getpos origin/yaw, GDI frame pixel deltas,
soundinfo/audio state, simulation activity, and performs a live 32-bit Toolhelp module audit
confirming 0 retail depot_551 executable binaries mapped during gameplay.
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import math
import os
import re
import subprocess
import time
from pathlib import Path

REPO = Path(r"C:\Users\Administrator\repos\l4d2-reconstruction")
SCRATCH_RT = Path(os.environ.get("RUNTIME_DIR", str(Path(os.environ["TEMP"]) / "l4d2-win-scratch-rt")))
DEPOT_551 = REPO / "steamcmd" / "steamapps" / "content" / "app_550" / "depot_551"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

# SendInput structures (64-bit Python on Windows)
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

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
    # Use both VK and hardware scan code (without KEYEVENTF_SCANCODE) so Source's Win32 WM_KEYDOWN + DirectInput both see it
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    inp.union.ki.wScan = scan
    inp.union.ki.dwFlags = 0 if down else KEYEVENTF_KEYUP
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def focus_window(hwnd: int) -> None:
    if not hwnd:
        return
    # Properly type SetWindowPos for 64-bit Windows so HWND_TOPMOST (-1) is not truncated
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT
    ]
    user32.SetWindowPos.restype = wt.BOOL
    HWND_TOPMOST = wt.HWND(-1)
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
    time.sleep(0.2)
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    cx, cy = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
    user32.SetCursorPos(cx, cy)
    send_left_click(0.08)
    time.sleep(0.5)


def tap_key(vk: int, scan: int, hold: float = 0.08) -> None:
    send_key(vk, scan, True)
    time.sleep(hold)
    send_key(vk, scan, False)


def send_mouse_move(dx: int, dy: int) -> None:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = dx
    inp.union.mi.dy = dy
    inp.union.mi.dwFlags = MOUSEEVENTF_MOVE
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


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


def capture_window_rgb(hwnd: int) -> bytes:
    rect = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return b""
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))

    hdc_scr = user32.GetDC(0)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_scr)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_scr, w, h)
    gdi32.SelectObject(hdc_mem, hbmp)
    gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_scr, pt.x, pt.y, 0x00CC0020)  # SRCCOPY

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 24
    buf = (ctypes.c_ubyte * (w * h * 3))()
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_scr)
    return bytes(buf)


def frame_diff_pct(a: bytes, b: bytes) -> float:
    if not a or len(a) != len(b):
        return -1.0
    # Sample every 12th byte for fast exact percentage of changed channels
    step = 12
    total = len(a) // step
    changed = sum(1 for i in range(0, len(a) - step, step) if abs(a[i] - b[i]) > 6)
    return 100.0 * changed / max(total, 1)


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


def parse_setpos(txt: str) -> list[tuple[float, float, float, float, float]]:
    out = []
    for m in re.finditer(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang\s+([-\d.]+)\s+([-\d.]+)", txt):
        out.append(tuple(float(m.group(i)) for i in range(1, 6)))
    return out


def main() -> None:
    cfg = SCRATCH_RT / "left4dead2" / "cfg" / "win_probe.cfg"
    cfg.write_text('bind "F9" "getpos"\nbind "F10" "soundinfo"\nbind "F8" "status"\nbind "F11" "sv_cheats 1; display_game_events 1"\n')

    con_log = SCRATCH_RT / "left4dead2" / "console.log"
    if con_log.exists():
        con_log.unlink()

    cmd = [
        str(SCRATCH_RT / "left4dead2.exe"),
        "-windowed", "-w", "1280", "-h", "720",
        "-novid", "-condebug",
        "+mat_queue_mode", "0",
        "+exec", "win_probe", "+map", "c1m1_hotel",
    ]
    print(f"[win-gp] Launching: {' '.join(cmd)}", flush=True)
    proc = subprocess.Popen(cmd, cwd=str(SCRATCH_RT))
    t0 = time.time()
    loaded_mods = []
    frames = {}
    try:
        ready = False
        while time.time() - t0 < 75.0:
            if proc.poll() is not None:
                print(f"[win-gp] Exited early: {proc.returncode}", flush=True)
                return
            if con_log.is_file() and "Survivor unpaused the game" in con_log.read_text(errors="replace"):
                ready = True
                print(f"[win-gp] Active gameplay reached ('Survivor unpaused the game') at t={time.time() - t0:.1f}s", flush=True)
                break
            time.sleep(1.0)
        if not ready:
            print("[win-gp] Timed out waiting for Survivor unpaused the game", flush=True)
            return

        time.sleep(2.0)
        hwnd = find_game_hwnd(proc.pid)
        print(f"[win-gp] Game HWND={hex(hwnd)}", flush=True)
        if hwnd:
            focus_window(hwnd)
            time.sleep(0.5)
            print(f"[win-gp] Foreground HWND after focus={hex(user32.GetForegroundWindow())} (match={user32.GetForegroundWindow() == hwnd})", flush=True)

        # Wait for the c1m1_hotel helicopter intro camera to finish and player to be stationary on rooftop
        print("[win-gp] Waiting for helicopter intro to finish (stationary player on rooftop)...", flush=True)
        settled = False
        for _ in range(30):
            tap_key(0x78, 0x43)  # F9 -> getpos
            time.sleep(1.2)
            cur_poses = parse_setpos(con_log.read_text(errors="replace")) if con_log.is_file() else []
            if len(cur_poses) >= 2:
                p_prev, p_cur = cur_poses[-2], cur_poses[-1]
                d = math.hypot(p_cur[0] - p_prev[0], p_cur[1] - p_prev[1])
                if d < 1.0 and abs(p_cur[2] - p_prev[2]) < 1.0:
                    settled = True
                    print(f"[win-gp] Player stationary on rooftop at ({p_cur[0]:.2f}, {p_cur[1]:.2f}, {p_cur[2]:.2f}) yaw={p_cur[4]:.2f} (drift={d:.2f})", flush=True)
                    break
        if not settled:
            print("[win-gp] Warning: player did not settle within timeout", flush=True)

        # Record exact probe index before interactive tests
        pre_txt = con_log.read_text(errors="replace") if con_log.is_file() else ""
        base_idx = len(parse_setpos(pre_txt))

        # Baseline getpos + soundinfo + status + frame
        tap_key(0x78, 0x43)  # F9 -> getpos (probe[base+0])
        tap_key(0x79, 0x44)  # F10 -> soundinfo
        tap_key(0x77, 0x42)  # F8 -> status
        time.sleep(0.8)
        frames["baseline"] = capture_window_rgb(hwnd)

        # 1. Mouse-look: 12 relative right moves
        print("[win-gp] Injecting mouse-look (12x dx=+30)...", flush=True)
        for _ in range(12):
            send_mouse_move(30, 0)
            time.sleep(0.06)
        time.sleep(0.8)
        tap_key(0x78, 0x43)  # F9 -> getpos (probe[base+1])
        time.sleep(0.6)
        frames["after_look"] = capture_window_rgb(hwnd)

        # 2. WASD movement: hold W (VK 0x57, scan 0x11) for 2.5s
        print("[win-gp] Injecting WASD forward movement (W held 2.5s)...", flush=True)
        send_key(0x57, 0x11, True)
        time.sleep(2.5)
        send_key(0x57, 0x11, False)
        time.sleep(0.8)
        tap_key(0x78, 0x43)  # F9 -> getpos (probe[base+2])
        time.sleep(0.6)
        frames["after_move"] = capture_window_rgb(hwnd)

        # 3. Primary fire: enable post-map event logging (F11) and inject 3 left clicks
        tap_key(0x7A, 0x57)  # F11 -> sv_cheats 1; net_showevents 2
        time.sleep(0.3)
        print("[win-gp] Injecting 3x primary fire clicks...", flush=True)
        for _ in range(3):
            send_left_click(0.10)
            time.sleep(0.35)
        time.sleep(0.8)
        tap_key(0x79, 0x44)  # F10 -> soundinfo
        time.sleep(0.8)
        frames["after_fire"] = capture_window_rgb(hwnd)

        # 4. Live 32-bit Toolhelp audit during active gameplay
        loaded_mods = enum_modules_32(proc.pid)
        print(f"[win-gp] Alive={proc.poll() is None}, live modules={len(loaded_mods)}", flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    txt = con_log.read_text(errors="replace") if con_log.is_file() else ""
    all_poses = parse_setpos(txt)
    poses = all_poses[base_idx:]
    print("\n=== POSITION & YAW PROGRESSION (POST-INTRO ROOFTOP) ===")
    labels = ["baseline", "after_look", "after_move"]
    for i, p in enumerate(poses):
        lbl = labels[i] if i < len(labels) else f"probe[{i}]"
        print(f"  {lbl}: pos=({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f}) pitch={p[3]:.2f} yaw={p[4]:.2f}")
    if len(poses) >= 2:
        dyaw = poses[1][4] - poses[0][4]
        print(f"  Mouse-look yaw delta: {dyaw:+.2f} deg")
    if len(poses) >= 3:
        dx = poses[2][0] - poses[1][0]
        dy = poses[2][1] - poses[1][1]
        dist = math.hypot(dx, dy)
        print(f"  WASD horizontal displacement: {dist:.2f} Hammer units")

    print("\n=== GDI FRAME DELTAS ===")
    print(f"  baseline -> after_look: {frame_diff_pct(frames.get('baseline', b''), frames.get('after_look', b'')):.2f}%")
    print(f"  after_look -> after_move: {frame_diff_pct(frames.get('after_look', b''), frames.get('after_move', b'')):.2f}%")
    print(f"  after_move -> after_fire: {frame_diff_pct(frames.get('after_move', b''), frames.get('after_fire', b'')):.2f}%")

    wfire = [ln for ln in txt.splitlines() if "weapon_fire" in ln]
    print(f"\n=== WEAPON FIRE & AUDIO & SIMULATION ===")
    print(f"  weapon_fire events: {len(wfire)}")
    for ln in wfire[:10]:
        print(f"    {ln}")
    print(f"  Failed to load sound: {txt.count('Failed to load sound')}")
    for line in txt.splitlines():
        if any(k in line for k in ("Sound Device:", "Sound system", "DirectSound", "total_channels:", "NextBot", "Reserved Wanderers", "unpaused the game", "players :", "STEAM_", "BOT active")):
            print(f"  {line}")

    # Live Toolhelp retail depot_551 check
    depot_hashes = {}
    for ext in ("*.dll", "*.exe", "*.asi", "*.flt"):
        for f in DEPOT_551.rglob(ext):
            try:
                depot_hashes[sha256_file(f)] = str(f.relative_to(DEPOT_551))
            except OSError:
                pass
    non_os = [p for p in loaded_mods if not p.lower().startswith("c:\\windows\\")]
    retail_hits = []
    for p in non_os:
        fp = Path(p)
        if fp.is_file():
            h = sha256_file(fp)
            if h in depot_hashes:
                retail_hits.append((p, depot_hashes[h]))
    print(f"\n=== LIVE TOOLHELP MODULE AUDIT ===")
    print(f"  Total loaded: {len(loaded_mods)}, non-OS: {len(non_os)}, retail depot_551 hits: {len(retail_hits)}")
    for p, rel in retail_hits:
        print(f"  RETAIL HIT: {p} ({rel})")


if __name__ == "__main__":
    main()
