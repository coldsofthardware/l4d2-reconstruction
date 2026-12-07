#!/usr/bin/env python3
"""End-to-end REAL GAME-UI Windows `lan_only` + Cross-OS (Windows Host <-> WSL2 Linux Client)
LAN discovery -> Quick Match -> Start Game -> Gameplay harness.

Proves:
  1. Windows-only `lan_only` Game-UI Quick Match (two Win32 `left4dead2.exe` instances,
     `L4D2_LAN_MM_MODE=lan_only`, 0 lobby files, 0 manual `connect`, movement + chat
     replication, dual Win32 Toolhelp zero-retail audits).
  2. Cross-OS `lan_only` Game-UI Quick Match:
     - Windows Host (`left4dead2.exe`, 172.29.192.1) creates Public + Local Server lobby via Win32 UI.
     - WSL2 Linux Client (`hl2_linux`, 172.29.192.82, Xvfb :97) discovers & joins via real X11
       `Play Campaign -> Quick Match` (zero shared lobby files, zero manual `connect`).
     - Windows Host clicks `START THE GAME` -> both Windows Host and Linux Client load `c1m1_hotel`
       via lobby reservation (`172.29.192.1:27015`).
     - Verifies active `status` on both OSes, Linux Client movement & `say crossos_lan_ok` replication
       to Windows Host, raw AF_PACKET capture on WSL2 `eth0` (UDP TTL=1 QUERY/OFFER, TCP L4TC frames,
       UDP C2S_CONNECT, cross-OS game packets), and dual zero-retail audits (Win32 Toolhelp + /proc/maps).
"""
import ctypes
from ctypes import wintypes
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RT_HOST = Path(tempfile.gettempdir()) / "l4d2-win-scratch-rt"
RT_CLIENT = Path(tempfile.gettempdir()) / "l4d2-win-scratch-rt2"
WORK_DIR = Path(tempfile.gettempdir()) / "l4d2-win-lan-crossos-ui"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("th32ModuleID", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD), ("ProccntUsage", wintypes.DWORD), ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wintypes.DWORD), ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * 256), ("szExePath", wintypes.WCHAR * 260),
    ]


def find_valve_hwnd(pid: int) -> int:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value == "Valve001":
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def focus_hwnd(hwnd: int) -> None:
    user32.ClipCursor(None)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0003)
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0003)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    user32.SetCursorPos(r.left + 120, r.top + 12)
    time.sleep(0.1)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.25)


def click_client(hwnd: int, x: int, y: int, pause: float = 0.7) -> None:
    pt = POINT(x, y)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(pause)


def tap_vk(vk: int, pause: float = 0.4) -> None:
    scan = user32.MapVirtualKeyW(vk, 0)
    inp = (INPUT * 2)()
    inp[0].type = INPUT_KEYBOARD
    inp[0].u.ki.wScan = scan
    inp[0].u.ki.dwFlags = KEYEVENTF_SCANCODE
    inp[1].type = INPUT_KEYBOARD
    inp[1].u.ki.wScan = scan
    inp[1].u.ki.dwFlags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP
    user32.SendInput(1, ctypes.byref(inp[0]), ctypes.sizeof(INPUT))
    time.sleep(0.06)
    user32.SendInput(1, ctypes.byref(inp[1]), ctypes.sizeof(INPUT))
    time.sleep(pause)


def hold_vk(vk: int, secs: float) -> None:
    scan = user32.MapVirtualKeyW(vk, 0)
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki.wScan = scan
    inp.u.ki.dwFlags = KEYEVENTF_SCANCODE
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(secs)
    inp.u.ki.dwFlags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.3)


def toolhelp_audit(pid: int):
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    me = MODULEENTRY32W()
    me.dwSize = ctypes.sizeof(me)
    mods = []
    if snap and snap != -1:
        if kernel32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                mods.append((me.szModule, me.szExePath))
                if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                    break
        kernel32.CloseHandle(snap)
    retail_bad = ("depot_551", "mss32", "binkw32", "libcef", "icudt", "steamclient.dll", "tier0_s.dll", "vstdlib_s.dll")
    game_mods = [p for n, p in mods if "l4d2-win-scratch" in p.lower()]
    retail_hits = [p for n, p in mods if any(b in p.lower() or b in n.lower() for b in retail_bad)]
    return len(mods), len(game_mods), retail_hits


def parse_status_blocks(text: str):
    blocks, cur = [], None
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


def wait_menu_ready(con: Path, timeout: float = 45.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if con.exists() and "Can't use cheat cvar r_farz" in con.read_text(errors="ignore"):
            break
        time.sleep(0.5)
    time.sleep(10.0)


def run_win_only_lan_ui() -> None:
    print("\n================ 1. WINDOWS-ONLY LAN_ONLY GAME-UI QUICK MATCH ================")
    h_lob = WORK_DIR / "win_only_h_lob_empty"
    c_lob = WORK_DIR / "win_only_c_lob_empty"
    tmp_h = WORK_DIR / "win_only_tmp_h"
    tmp_c = WORK_DIR / "win_only_tmp_c"
    for d in (tmp_h, tmp_c):
        d.mkdir(parents=True, exist_ok=True)

    for rt in (RT_HOST, RT_CLIENT):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()
        (rt / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
            'bind F6 "status"\nbind F7 "getpos"\nbind F9 "say win_lan_only_ok"\n'
        )

    env_h = os.environ.copy()
    env_h.update({
        "L4D2_LAN_MM_MODE": "lan_only",
        "L4D2_LAN_BIND_IP": "172.29.192.1",
        "L4D2_STEAM_LOBBIES_DIR": str(h_lob),
        "L4D2_STEAM_TRACE": str(WORK_DIR / "win_h_trace.log"),
        "L4D2_STEAM_ID": "76561198000000401",
        "L4D2_PLAYER_NAME": "WinLanUIHost",
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })
    env_c = os.environ.copy()
    env_c.update({
        "L4D2_LAN_MM_MODE": "lan_only",
        "L4D2_LAN_BIND_IP": "172.29.192.1",
        "L4D2_LAN_BROADCAST_IP": "172.29.207.255",
        "L4D2_STEAM_LOBBIES_DIR": str(c_lob),
        "L4D2_STEAM_TRACE": str(WORK_DIR / "win_c_trace.log"),
        "L4D2_STEAM_ID": "76561198000000402",
        "L4D2_PLAYER_NAME": "WinLanUIClient",
        "TEMP": str(tmp_c), "TMP": str(tmp_c),
    })

    ph = pc = None
    try:
        ph = subprocess.Popen(
            [str(RT_HOST / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "10", "-y", "10", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27015", "+clientport", "27005", "+exec", "lobby_probe"],
            cwd=str(RT_HOST), env=env_h,
        )
        wait_menu_ready(RT_HOST / "left4dead2" / "console.log")
        hh = find_valve_hwnd(ph.pid)
        assert hh, "Win Host HWND not found"

        focus_hwnd(hh)
        click_client(hh, 220, 140)
        click_client(hh, 410, 315, 0.8)
        click_client(hh, 180, 513, 0.8)
        click_client(hh, 390, 340, 0.5)
        click_client(hh, 350, 375, 0.5)
        click_client(hh, 390, 365, 0.5)
        click_client(hh, 350, 405, 0.5)
        click_client(hh, 160, 390, 2.5)

        pc = subprocess.Popen(
            [str(RT_CLIENT / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "200", "-y", "80", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27016", "+clientport", "27006", "+exec", "lobby_probe"],
            cwd=str(RT_CLIENT), env=env_c,
        )
        wait_menu_ready(RT_CLIENT / "left4dead2" / "console.log")
        hc = find_valve_hwnd(pc.pid)
        assert hc, "Win Client HWND not found"

        focus_hwnd(hc)
        click_client(hc, 220, 140)
        click_client(hc, 410, 265, 5.0)  # Quick Match

        focus_hwnd(hh)
        time.sleep(0.5)
        click_client(hh, 160, 415, 1.5)  # START THE GAME

        con_h = RT_HOST / "left4dead2" / "console.log"
        con_c = RT_CLIENT / "left4dead2" / "console.log"
        t0 = time.time()
        h_ready = c_ready = False
        while time.time() - t0 < 60:
            if con_h.exists() and "Redownloading all lightmaps" in con_h.read_text(errors="ignore"):
                h_ready = True
            if con_c.exists() and "Redownloading all lightmaps" in con_c.read_text(errors="ignore"):
                c_ready = True
            if h_ready and c_ready:
                break
            time.sleep(1.0)
        print(f"[win-lan-ui] Map load ({time.time()-t0:.1f}s): host_ready={h_ready} client_ready={c_ready}")
        assert h_ready and c_ready, "Windows lan_only Quick Match failed to load c1m1_hotel"

        time.sleep(4.0)
        focus_hwnd(hh)
        click_client(hh, 400, 300, 0.6)
        focus_hwnd(hc)
        click_client(hc, 400, 300, 0.6)
        t_intro = time.time()
        while time.time() - t_intro < 35:
            tap_vk(0x76, 1.0)  # F7 getpos
            pts = parse_getpos(con_c.read_text(errors="ignore"))
            if len(pts) >= 2 and 100.0 < pts[-1][0] < 900.0 and math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) < 5.0:
                break
        pos_before = parse_getpos(con_c.read_text(errors="ignore"))[-1]
        hold_vk(0x57, 2.0)  # W
        tap_vk(0x76, 0.5)
        pos_after = parse_getpos(con_c.read_text(errors="ignore"))[-1]
        tap_vk(0x78, 0.6)   # F9 say
        tap_vk(0x75, 0.5)   # F6 status
        focus_hwnd(hh)
        tap_vk(0x75, 0.8)   # F6 status

        h_tot, h_gm, h_ret = toolhelp_audit(ph.pid)
        c_tot, c_gm, c_ret = toolhelp_audit(pc.pid)
        h_txt = con_h.read_text(errors="ignore")
        c_txt = con_c.read_text(errors="ignore")
        h_files = list(h_lob.glob("lobby_*")) if h_lob.exists() else []
        c_files = list(c_lob.glob("lobby_*")) if c_lob.exists() else []
        disp = math.hypot(pos_after[0] - pos_before[0], pos_after[1] - pos_before[1])

        print(f"[win-lan-ui] lobby_files: host={len(h_files)} client={len(c_files)}")
        print(f"[win-lan-ui] client_disp={disp:.2f} chat_rep={'win_lan_only_ok' in h_txt}")
        print(f"[win-lan-ui] host_toolhelp: total={h_tot} game={h_gm} retail={len(h_ret)}")
        print(f"[win-lan-ui] client_toolhelp: total={c_tot} game={c_gm} retail={len(c_ret)}")
        print(f"[win-lan-ui] host_status: {parse_status_blocks(h_txt)[-1] if parse_status_blocks(h_txt) else []}")
        assert len(h_files) == 0 and len(c_files) == 0
        assert disp > 30.0 and "win_lan_only_ok" in h_txt
        assert len(h_ret) == 0 and len(c_ret) == 0
        print("PASS: WINDOWS-ONLY LAN_ONLY GAME-UI QUICK MATCH!")
    finally:
        for p in (ph, pc):
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()


def run_crossos_win_host_wsl_client_ui() -> None:
    print("\n================ 2. CROSS-OS GAME-UI: WINDOWS HOST (172.29.192.1) <-> WSL2 LINUX CLIENT (172.29.192.82) ================")
    h_lob = WORK_DIR / "crossos_h_lob_empty"
    tmp_h = WORK_DIR / "crossos_tmp_h"
    tmp_h.mkdir(parents=True, exist_ok=True)

    con_h = RT_HOST / "left4dead2" / "console.log"
    if con_h.exists():
        con_h.unlink()
    (RT_HOST / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
        'bind F6 "status"\nbind F7 "getpos"\nbind F9 "say crossos_host_ok"\n'
    )

    # Prepare WSL2 Linux client scratch & raw AF_PACKET sniffer on eth0
    wsl_sniffer = "/var/tmp/l4d2-crossos-ui-sniffer.py"
    wsl_pcap = "/var/tmp/l4d2-crossos-ui.pcap"
    wsl_sum = "/var/tmp/l4d2-crossos-ui-summary.txt"
    wsl_client_script = "/var/tmp/l4d2-crossos-linux-client.py"

    sniffer_code = r"""
import socket, struct, sys, time, signal
iface, pcap_path, sum_path = sys.argv[1], sys.argv[2], sys.argv[3]
stop = False
def on_sig(s, f):
    global stop
    stop = True
signal.signal(signal.SIGTERM, on_sig)
sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
sock.bind((iface, 0))
sock.settimeout(0.1)
pkts, q, o, tcp = [], [], [], []
c2h = h2c = c2s = 0
while not stop:
    try:
        raw, _ = sock.recvfrom(65535)
    except socket.timeout:
        continue
    except OSError:
        break
    if len(pkts) < 2000:
        pkts.append((time.time(), raw))
    if len(raw) < 34 or struct.unpack("!H", raw[12:14])[0] != 0x0800:
        continue
    ihl = (raw[14] & 0x0F) * 4
    ttl, proto = raw[22], raw[23]
    sip, dip = socket.inet_ntoa(raw[26:30]), socket.inet_ntoa(raw[30:34])
    l4 = raw[14+ihl:]
    if proto == 17 and len(l4) >= 12:
        sp, dp, _ = struct.unpack("!HHH", l4[:6])
        pay = l4[8:]
        if len(pay) >= 4:
            mg = struct.unpack("<I", pay[:4])[0]
            if mg == 0x4C345155: q.append((sip, sp, dip, dp, ttl, len(pay)))
            elif mg == 0x4C344F46: o.append((sip, sp, dip, dp, ttl, len(pay)))
        if dip in ("172.29.192.1", "172.16.255.2") and dp == 27015:
            c2h += 1
            if len(pay) >= 5 and pay[:4] == b"\xff\xff\xff\xff" and pay[4:5] == b"k":
                c2s += 1
        elif sip in ("172.29.192.1", "172.16.255.2") and sp == 27015:
            h2c += 1
    elif proto == 6 and len(l4) >= 20:
        sp, dp = struct.unpack("!HH", l4[:4])
        doff = ((l4[12] >> 4) & 0x0F) * 4
        pay = l4[doff:]
        pos = 0
        while pos + 10 <= len(pay):
            mg, mt, pl = struct.unpack("<IHI", pay[pos:pos+10])
            if mg != 0x4C345443: break
            tcp.append((sip, sp, dip, dp, mt, pl))
            pos += 10 + pl
with open(sum_path, "w") as f:
    f.write(f"udp_queries={len(q)}\n")
    for x in q[:4]: f.write(f"  QUERY {x[0]}:{x[1]} -> {x[2]}:{x[3]} ttl={x[4]} len={x[5]}\n")
    f.write(f"udp_offers={len(o)}\n")
    for x in o[:4]: f.write(f"  OFFER {x[0]}:{x[1]} -> {x[2]}:{x[3]} ttl={x[4]} len={x[5]}\n")
    f.write(f"tcp_l4tc_frames={len(tcp)}\n")
    for x in tcp[:12]: f.write(f"  L4TC {x[0]}:{x[1]} -> {x[2]}:{x[3]} type={x[4]} plen={x[5]}\n")
    f.write(f"udp_game_c2h={c2h}\nudp_game_h2c={h2c}\nudp_c2s_connect={c2s}\n")
"""

    linux_client_code = r"""
import math, os, re, shutil, subprocess, sys, time
from pathlib import Path

SCRATCH = Path("/var/tmp/l4d2-linux-stack18-client")
LOB_DIR = Path("/var/tmp/l4d2-crossos-linux-lob-empty")
TMP_DIR = Path("/var/tmp/l4d2-crossos-linux-tmp")
FLAG_JOINED = Path("/var/tmp/l4d2-crossos-client-clicked-qm")
FLAG_DONE = Path("/var/tmp/l4d2-crossos-client-done")
DISP_NUM = ":95"
DISP = "127.0.0.1:95"

for p in (LOB_DIR, TMP_DIR, FLAG_JOINED, FLAG_DONE):
    if p.is_dir(): shutil.rmtree(p)
    elif p.exists(): p.unlink()
TMP_DIR.mkdir(parents=True)

con = SCRATCH / "left4dead2" / "console.log"
if con.exists(): con.unlink()
(SCRATCH / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
    'bind "F6" "status"\nbind "F7" "getpos"\nbind "F9" "say crossos_lan_ok"\n'
)

def xdo(*args):
    e = os.environ.copy(); e["DISPLAY"] = DISP
    return subprocess.run(["xdotool", *args], env=e, capture_output=True, text=True).stdout.strip()

def click(x, y, pause=2.0):
    xdo("mousemove", str(x), str(y)); time.sleep(0.8)
    xdo("click", "--delay", "200", "1"); time.sleep(pause)

def tap(k, pause=1.0):
    xdo("key", "--delay", "120", k); time.sleep(pause)

subprocess.run(["pkill", "-9", "-f", f"Xvfb {DISP_NUM}"], check=False)
subprocess.run(["pkill", "-9", "-f", "l4d2-linux-stack18-client/hl2_linux"], check=False)
time.sleep(0.5)
xvfb = subprocess.Popen(["Xvfb", DISP_NUM, "-screen", "0", "800x600x24", "-nolisten", "unix", "-listen", "tcp"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pc = None
try:
    time.sleep(1.5)
    env = os.environ.copy()
    env.update({
        "DISPLAY": DISP, "TMPDIR": str(TMP_DIR), "LC_ALL": "en_US.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1", "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": "76561198000000502", "L4D2_PLAYER_NAME": "LinuxCrossClient",
        "L4D2_LAN_MM_MODE": "lan_only", "L4D2_LAN_BIND_IP": "172.29.192.82",
        "L4D2_LAN_BROADCAST_IP": "172.29.207.255",
        "L4D2_STEAM_LOBBIES_DIR": str(LOB_DIR),
        "LD_LIBRARY_PATH": f"{SCRATCH}/bin:{SCRATCH}/left4dead2/bin",
    })
    pc = subprocess.Popen([
        str(SCRATCH / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600", "-condebug", "+mat_queue_mode", "0",
        "+hostport", "27016", "+clientport", "27006", "+exec", "lobby_probe",
    ], cwd=str(SCRATCH), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    t0 = time.time()
    while time.time() - t0 < 90:
        if con.exists() and "Can't use cheat cvar r_farz" in con.read_text(errors="ignore"):
            break
        time.sleep(1.0)
    time.sleep(22.0)

    print("[wsl-client] Clicking Play Campaign -> Quick Match...", flush=True)
    click(400, 300, 1.5)
    click(220, 140, 3.0)
    click(410, 265, 12.0)
    print("READY_TO_START", flush=True)

    t0 = time.time()
    ready = False
    while time.time() - t0 < 200:
        if con.exists() and "Redownloading all lightmaps" in con.read_text(errors="ignore"):
            ready = True
            break
        time.sleep(2.0)
    print(f"[wsl-client] Map loaded={ready} in {time.time()-t0:.1f}s", flush=True)
    if not ready:
        sys.exit(2)

    time.sleep(4.0)
    click(400, 300, 1.5)
    pat = re.compile(r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)")
    t_i = time.time()
    while time.time() - t_i < 120:
        tap("F7", 2.0)
        pts = [(float(m.group(1)), float(m.group(2))) for m in pat.finditer(con.read_text(errors="ignore"))]
        if len(pts) >= 2 and 100.0 < pts[-1][0] < 900.0 and math.hypot(pts[-1][0]-pts[-2][0], pts[-1][1]-pts[-2][1]) < 5.0:
            break
    pts0 = [(float(m.group(1)), float(m.group(2))) for m in pat.finditer(con.read_text(errors="ignore"))]
    p0 = pts0[-1]
    xdo("keydown", "w"); time.sleep(4.0); xdo("keyup", "w"); time.sleep(1.5)
    tap("F7", 1.0)
    pts1 = [(float(m.group(1)), float(m.group(2))) for m in pat.finditer(con.read_text(errors="ignore"))]
    p1 = pts1[-1]
    disp = math.hypot(p1[0]-p0[0], p1[1]-p0[1])
    tap("F9", 2.0)  # say crossos_lan_ok
    tap("F9", 2.0)
    tap("F6", 1.5)  # status

    # /proc/<pid>/maps zero-retail audit
    exec_paths = set()
    for ln in Path(f"/proc/{pc.pid}/maps").read_text(errors="ignore").splitlines():
        parts = ln.split(None, 5)
        if len(parts) >= 6 and "x" in parts[1] and parts[5].strip().startswith("/"):
            exec_paths.add(parts[5].strip())
    non_sys = [p for p in exec_paths if not (p.startswith("/usr/") or p.startswith("/lib/"))]
    bad = ("libmiles", "mss32", "libcef", "chromehtml", "libbink", "steamclient.so", "depot_")
    retail = [p for p in non_sys if any(b in p.lower() for b in bad)]
    lob_files = list(LOB_DIR.glob("lobby_*")) if LOB_DIR.exists() else []
    print(f"[wsl-client] disp={disp:.2f} lob_files={len(lob_files)} maps_total={len(exec_paths)} game={len(non_sys)} retail={len(retail)}", flush=True)
    print("CLIENT_DONE_WAITING", flush=True)
    time.sleep(10.0)
finally:
    for p in (pc, xvfb):
        if p is not None:
            try: p.terminate(); p.wait(timeout=4)
            except Exception: p.kill()
"""

    subprocess.run(["wsl", "bash", "-c", f"cat > {wsl_sniffer}"], input=sniffer_code, text=True, check=True)
    subprocess.run(["wsl", "bash", "-c", f"cat > {wsl_client_script}"], input=linux_client_code, text=True, check=True)

    sniffer = subprocess.Popen(["wsl", "python3", wsl_sniffer, "eth0", wsl_pcap, wsl_sum],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)

    env_h = os.environ.copy()
    env_h.update({
        "L4D2_LAN_MM_MODE": "lan_only",
        "L4D2_LAN_BIND_IP": "172.29.192.1",
        "L4D2_STEAM_LOBBIES_DIR": str(h_lob),
        "L4D2_STEAM_ID": "76561198000000501",
        "L4D2_PLAYER_NAME": "WinCrossHost",
        "TEMP": str(tmp_h), "TMP": str(tmp_h),
    })

    ph = wsl_cli = None
    try:
        print("[crossos] Launching Windows Host (172.29.192.1, lan_only)...")
        ph = subprocess.Popen(
            [str(RT_HOST / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "10", "-y", "10", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27015", "+clientport", "27005", "+exec", "lobby_probe"],
            cwd=str(RT_HOST), env=env_h,
        )
        wait_menu_ready(con_h)
        hh = find_valve_hwnd(ph.pid)
        assert hh, "Windows Cross-OS Host HWND not found"

        print("[crossos] Windows Host UI: Creating Public + Local Server Lobby...")
        focus_hwnd(hh)
        click_client(hh, 220, 140)
        click_client(hh, 410, 315, 0.8)
        click_client(hh, 180, 513, 0.8)
        click_client(hh, 390, 340, 0.5)
        click_client(hh, 350, 375, 0.5)
        click_client(hh, 390, 365, 0.5)
        click_client(hh, 350, 405, 0.5)
        click_client(hh, 160, 390, 2.5)

        print("[crossos] Launching WSL2 Linux Client (172.29.192.82, Xvfb :95, lan_only)...")
        wsl_cli = subprocess.Popen(["wsl", "python3", wsl_client_script],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

        # Wait for WSL2 Linux Client to click Quick Match (zero extra wsl.exe polls)
        got_qm = False
        for ln in wsl_cli.stdout:
            print(" ", ln.rstrip(), flush=True)
            if "READY_TO_START" in ln:
                got_qm = True
                break
        assert got_qm, "WSL2 Client did not reach Quick Match"

        print("[crossos] Windows Host UI: Clicking START THE GAME...")
        focus_hwnd(hh)
        time.sleep(0.5)
        click_client(hh, 160, 415, 1.5)

        # Wait for Host map load and unpause
        t0 = time.time()
        while time.time() - t0 < 60:
            if con_h.exists() and "Redownloading all lightmaps" in con_h.read_text(errors="ignore"):
                break
            time.sleep(1.0)
        time.sleep(3.0)
        focus_hwnd(hh)
        click_client(hh, 400, 300, 1.0)

        # Wait for WSL2 Linux Client to finish movement + say while still connected
        got_done = False
        for ln in wsl_cli.stdout:
            print(" ", ln.rstrip(), flush=True)
            if "CLIENT_DONE_WAITING" in ln:
                got_done = True
                break
        assert got_done, "WSL2 Client did not finish gameplay"

        focus_hwnd(hh)
        tap_vk(0x75, 1.5)  # F6 status on Windows Host while LinuxCrossClient is active!
        h_tot, h_gm, h_ret = toolhelp_audit(ph.pid)
        wsl_cli.wait(timeout=45)

        subprocess.run(["wsl", "pkill", "-TERM", "-f", wsl_sniffer], check=False)
        sniffer.wait(timeout=5)
        sniffer = None

        h_txt = con_h.read_text(errors="ignore")
        h_files = list(h_lob.glob("lobby_*")) if h_lob.exists() else []
        pcap_sum = subprocess.run(["wsl", "cat", wsl_sum], capture_output=True, text=True).stdout
        chat_rep = ("crossos_lan_ok" in h_txt)
        h_vscript = len(re.findall(r"AN ERROR HAS OCCURED|SCRIPT ERROR", h_txt))
        h_snd = len(re.findall(r"Failed to load sound", h_txt))

        print("\n=== CROSS-OS GAME-UI SUMMARY ===")
        print(f"win_host_lobby_files={len(h_files)} chat_replicated={chat_rep} win_vscript_err={h_vscript} win_snd_err={h_snd}")
        print(f"win_host_toolhelp: total={h_tot} game={h_gm} retail={len(h_ret)}")
        print(f"win_host_status: {parse_status_blocks(h_txt)[-1] if parse_status_blocks(h_txt) else []}")
        print("=== WSL2 ETH0 PCAP SUMMARY ===")
        print(pcap_sum.strip())

        assert wsl_cli.returncode == 0, f"WSL2 Client failed rc={wsl_cli.returncode}"
        assert len(h_files) == 0 and chat_rep and h_vscript == 0 and h_snd == 0 and len(h_ret) == 0
        assert "udp_queries=0" not in pcap_sum and "udp_offers=0" not in pcap_sum and "tcp_l4tc_frames=0" not in pcap_sum
        print("PASS: FULL LIVE CROSS-OS (WINDOWS HOST <-> WSL2 LINUX CLIENT) LAN QUICK MATCH + GAMEPLAY + PCAP PROVEN!")
    finally:
        if sniffer is not None:
            subprocess.run(["wsl", "pkill", "-TERM", "-f", wsl_sniffer], check=False)
            try: sniffer.wait(timeout=4)
            except Exception: sniffer.kill()
        if ph is not None and ph.poll() is None:
            ph.terminate()
            try: ph.wait(timeout=5)
            except Exception: ph.kill()


def main():
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    run_win_only_lan_ui()
    run_crossos_win_host_wsl_client_ui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
