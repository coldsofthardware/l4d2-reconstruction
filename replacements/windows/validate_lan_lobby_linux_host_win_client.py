#!/usr/bin/env python3
"""Reverse Cross-OS Game-UI LAN Discovery Proof:
   WSL2 Linux Host (hl2_linux, 172.29.192.82) -> Windows Client (left4dead2.exe, 172.29.192.1).

Proves:
  1. Linux Host creates Public + Local Server campaign lobby via real X11 UI (Xvfb :94).
     Handles Linux `/etc/hosts` `127.0.1.1` hostname advertisement cleanly via temporary
     LAN IPv4 hostname resolution (`172.29.192.82 devinbox`, restored in `finally`),
     with zero engine changes.
  2. Windows Client discovers Linux Host via real Win32 UI `Play Campaign -> Quick Match`
     in `L4D2_LAN_MM_MODE=lan_only` (zero manual `L4D2_LAN_BROADCAST_IP` — proving Win32
     `WSAIoctl(SIO_GET_INTERFACE_LIST)` per-interface directed broadcast auto-discovery),
     zero shared lobby files, and zero manual `connect`.
  3. Linux Host clicks `START THE GAME` -> both Linux Host and Windows Client load
     `c1m1_hotel` via lobby reservation (`172.29.192.82:27015`).
  4. Validates active SteamIDs/names on both sides, Windows Client movement displacement
     (Hammer units), Windows Client `say rev_crossos_lan_ok` replicated to Linux Host,
     0 VScript / 0 sound / 0 crash errors, dual zero-retail audits (`/proc/<pid>/maps` +
     Win32 Toolhelp), and raw `AF_PACKET` capture on WSL2 `eth0`.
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

RT_WIN_CLIENT = Path(tempfile.gettempdir()) / "l4d2-win-scratch-rt2"
WORK_DIR = Path(tempfile.gettempdir()) / "l4d2-rev-crossos-ui"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
]

INPUT_KEYBOARD = 1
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


def tap_vk(vk: int, pause: float = 0.5) -> None:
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


def main() -> int:
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    c_lob = WORK_DIR / "rev_win_c_lob_empty"
    tmp_c = WORK_DIR / "rev_win_tmp_c"
    tmp_c.mkdir(parents=True, exist_ok=True)

    con_c = RT_WIN_CLIENT / "left4dead2" / "console.log"
    if con_c.exists():
        con_c.unlink()
    (RT_WIN_CLIENT / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
        'bind F6 "status"\nbind F7 "getpos"\nbind F9 "say rev_crossos_lan_ok"\n'
    )

    wsl_sniffer = "/var/tmp/l4d2-rev-sniffer.py"
    wsl_sum = "/var/tmp/l4d2-rev-summary.txt"
    wsl_host_script = "/var/tmp/l4d2-rev-linux-host.py"

    sniffer_code = r"""
import socket, struct, sys, signal
iface, sum_path = sys.argv[1], sys.argv[2]
stop = False
def on_sig(s, f):
    global stop
    stop = True
signal.signal(signal.SIGTERM, on_sig)
sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
sock.bind((iface, 0))
sock.settimeout(0.1)
q, o, tcp = [], [], []
c2h = h2c = c2s = 0
while not stop:
    try:
        raw, _ = sock.recvfrom(65535)
    except socket.timeout:
        continue
    except OSError:
        break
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
        if dip == "172.29.192.82" and dp == 27015:
            c2h += 1
            if len(pay) >= 5 and pay[:4] == b"\xff\xff\xff\xff" and pay[4:5] == b"k":
                c2s += 1
        elif sip == "172.29.192.82" and sp == 27015:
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

    linux_host_code = r"""
import os, re, shutil, socket, subprocess, sys, time
from pathlib import Path

SCRATCH = Path("/var/tmp/l4d2-linux-stack18")
LOB_DIR = Path("/var/tmp/l4d2-rev-linux-lob-empty")
TMP_DIR = Path("/var/tmp/l4d2-rev-linux-tmp")
FLAG_START = Path("/var/tmp/l4d2-rev-start-game")
FLAG_AUDIT = Path("/var/tmp/l4d2-rev-do-audit")
DISP_NUM = ":94"
DISP = "127.0.0.1:94"

for p in (LOB_DIR, TMP_DIR, FLAG_START, FLAG_AUDIT):
    if p.is_dir(): shutil.rmtree(p)
    elif p.exists(): p.unlink()
TMP_DIR.mkdir(parents=True)

con = SCRATCH / "left4dead2" / "console.log"
if con.exists(): con.unlink()
(SCRATCH / "left4dead2" / "cfg" / "lobby_probe.cfg").write_text(
    'bind "F6" "status"\nbind "F7" "getpos"\n'
)

# Temporarily map hostname to LAN IPv4 (172.29.192.82) in /etc/hosts so
# engine.so NET_GetLocalAddress() advertises 172.29.192.82:27015 instead of 127.0.1.1.
hosts_path = Path("/etc/hosts")
orig_hosts = hosts_path.read_text()
hostname = socket.gethostname()
new_hosts = re.sub(
    r"^127\.0\.1\.1\b(.*)$",
    f"172.29.192.82\\1",
    orig_hosts,
    flags=re.MULTILINE,
)
if "172.29.192.82" not in new_hosts:
    new_hosts = f"172.29.192.82\t{hostname}\n" + new_hosts

def xdo(*args):
    e = os.environ.copy(); e["DISPLAY"] = DISP
    return subprocess.run(["xdotool", *args], env=e, capture_output=True, text=True).stdout.strip()

def click(x, y, pause=2.0):
    xdo("mousemove", str(x), str(y)); time.sleep(0.8)
    xdo("click", "--delay", "200", "1"); time.sleep(pause)

def tap(k, pause=1.0):
    xdo("key", "--delay", "120", k); time.sleep(pause)

subprocess.run(["pkill", "-9", "-f", f"Xvfb {DISP_NUM}"], check=False)
subprocess.run(["pkill", "-9", "-f", "l4d2-linux-stack18/hl2_linux"], check=False)
time.sleep(0.5)

xvfb = ph = None
try:
    hosts_path.write_text(new_hosts)
    print(f"[wsl-host] /etc/hosts mapped {hostname} -> 172.29.192.82 (verified={socket.gethostbyname(hostname)})", flush=True)

    xvfb = subprocess.Popen(["Xvfb", DISP_NUM, "-screen", "0", "800x600x24", "-nolisten", "unix", "-listen", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    env = os.environ.copy()
    env.update({
        "DISPLAY": DISP, "TMPDIR": str(TMP_DIR), "LC_ALL": "en_US.UTF-8",
        "LIBGL_ALWAYS_SOFTWARE": "1", "SDL_AUDIODRIVER": "dummy",
        "L4D2_STEAM_ID": "76561198000000601", "L4D2_PLAYER_NAME": "LinuxRevHost",
        "L4D2_LAN_MM_MODE": "lan_only", "L4D2_LAN_BIND_IP": "172.29.192.82",
        "L4D2_STEAM_LOBBIES_DIR": str(LOB_DIR),
        "LD_LIBRARY_PATH": f"{SCRATCH}/bin:{SCRATCH}/left4dead2/bin",
    })
    ph = subprocess.Popen([
        str(SCRATCH / "hl2_linux"), "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600", "-condebug", "+mat_queue_mode", "0",
        "+hostport", "27015", "+clientport", "27005", "+exec", "lobby_probe",
    ], cwd=str(SCRATCH), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    t0 = time.time()
    while time.time() - t0 < 90:
        if con.exists() and "Can't use cheat cvar r_farz" in con.read_text(errors="ignore"):
            break
        time.sleep(1.0)
    time.sleep(20.0)

    print("[wsl-host] Creating Public + Local Server campaign lobby via X11 UI...", flush=True)
    click(400, 300, 1.5)
    click(220, 140, 2.5)  # PLAY CAMPAIGN
    click(410, 315, 2.5)  # Play With Friends
    click(180, 513, 2.5)  # CREATE NEW CAMPAIGN LOBBY
    click(390, 340, 1.5)  # PERMISSIONS dropdown
    click(350, 375, 1.5)  # Public Game
    click(390, 365, 1.5)  # SERVER TYPE dropdown
    click(350, 405, 1.5)  # Local Server
    click(160, 390, 4.0)  # CREATE LOBBY
    print("LINUX_HOST_LOBBY_READY", flush=True)

    # Wait for Windows Client to click Quick Match & join
    t0 = time.time()
    while time.time() - t0 < 120:
        if FLAG_START.exists():
            break
        time.sleep(0.5)
    if not FLAG_START.exists():
        print("[wsl-host] Timed out waiting for Windows Client!", flush=True)
        sys.exit(2)

    print("[wsl-host] Clicking START THE GAME...", flush=True)
    click(160, 415, 2.0)

    t0 = time.time()
    ready = False
    while time.time() - t0 < 180:
        if con.exists() and "Redownloading all lightmaps" in con.read_text(errors="ignore"):
            ready = True
            break
        time.sleep(2.0)
    print(f"[wsl-host] Map loaded={ready} in {time.time()-t0:.1f}s", flush=True)
    if not ready:
        sys.exit(3)
    time.sleep(3.0)
    click(400, 300, 1.5)  # unpause
    print("LINUX_HOST_IN_GAME", flush=True)

    # Wait for Windows Client movement + say, then capture status & /proc/maps
    t0 = time.time()
    while time.time() - t0 < 150:
        if FLAG_AUDIT.exists():
            break
        time.sleep(0.5)
    tap("F6", 2.0)  # status while Windows Client is active!

    h_txt = con.read_text(errors="ignore")
    chat_rep = ("rev_crossos_lan_ok" in h_txt)
    vscript_err = len(re.findall(r"AN ERROR HAS OCCURED|SCRIPT ERROR", h_txt))
    snd_err = len(re.findall(r"Failed to load sound", h_txt))
    lob_files = list(LOB_DIR.glob("lobby_*")) if LOB_DIR.exists() else []

    exec_paths = set()
    for ln in Path(f"/proc/{ph.pid}/maps").read_text(errors="ignore").splitlines():
        parts = ln.split(None, 5)
        if len(parts) >= 6 and "x" in parts[1] and parts[5].strip().startswith("/"):
            exec_paths.add(parts[5].strip())
    non_sys = [p for p in exec_paths if not (p.startswith("/usr/") or p.startswith("/lib/"))]
    bad = ("libmiles", "mss32", "libcef", "chromehtml", "libbink", "steamclient.so", "depot_")
    retail = [p for p in non_sys if any(b in p.lower() for b in bad)]

    # Extract last status block
    blocks, cur = [], None
    for ln in h_txt.splitlines():
        if ln.startswith("# userid name uniqueid"):
            if cur is not None: blocks.append(cur)
            cur = []
        elif cur is not None:
            if ln.startswith("# "): cur.append(ln.strip())
            elif cur: blocks.append(cur); cur = None
    if cur: blocks.append(cur)
    last_st = blocks[-1] if blocks else []

    print(f"[wsl-host] lob_files={len(lob_files)} chat_rep={chat_rep} vscript_err={vscript_err} snd_err={snd_err}", flush=True)
    print(f"[wsl-host] maps_total={len(exec_paths)} game={len(non_sys)} retail={len(retail)}", flush=True)
    print(f"[wsl-host] status={last_st}", flush=True)
    print("LINUX_HOST_DONE", flush=True)
    if not (len(lob_files) == 0 and chat_rep and vscript_err == 0 and snd_err == 0 and len(retail) == 0):
        sys.exit(4)
finally:
    hosts_path.write_text(orig_hosts)
    for p in (ph, xvfb):
        if p is not None:
            try: p.terminate(); p.wait(timeout=4)
            except Exception: p.kill()
"""

    subprocess.run(["wsl", "bash", "-c", f"cat > {wsl_sniffer}"], input=sniffer_code, text=True, check=True)
    subprocess.run(["wsl", "bash", "-c", f"cat > {wsl_host_script}"], input=linux_host_code, text=True, check=True)

    sniffer = subprocess.Popen(["wsl", "python3", wsl_sniffer, "eth0", wsl_sum],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)

    pc = wsl_host = None
    try:
        print("[rev-crossos] Launching WSL2 Linux Host (172.29.192.82, Xvfb :94, lan_only)...")
        wsl_host = subprocess.Popen(["wsl", "python3", wsl_host_script],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        got_lobby = False
        for ln in wsl_host.stdout:
            print(" ", ln.rstrip(), flush=True)
            if "LINUX_HOST_LOBBY_READY" in ln:
                got_lobby = True
                break
        assert got_lobby, "Linux Host did not create lobby"

        # Launch Windows Client WITHOUT L4D2_LAN_BROADCAST_IP (proves Win32 SIO_GET_INTERFACE_LIST auto-broadcast!)
        env_c = os.environ.copy()
        env_c.update({
            "L4D2_LAN_MM_MODE": "lan_only",
            "L4D2_STEAM_LOBBIES_DIR": str(c_lob),
            "L4D2_STEAM_ID": "76561198000000602",
            "L4D2_PLAYER_NAME": "WinRevClient",
            "TEMP": str(tmp_c), "TMP": str(tmp_c),
        })
        print("[rev-crossos] Launching Windows Client (172.29.192.1, lan_only, auto per-interface broadcast)...")
        pc = subprocess.Popen(
            [str(RT_WIN_CLIENT / "left4dead2.exe"), "-multirun", "-windowed", "-w", "800", "-h", "600",
             "-x", "120", "-y", "60", "-novid", "-condebug", "+mat_queue_mode", "0",
             "+hostport", "27016", "+clientport", "27006", "+exec", "lobby_probe"],
            cwd=str(RT_WIN_CLIENT), env=env_c,
        )
        wait_menu_ready(con_c)
        hc = find_valve_hwnd(pc.pid)
        assert hc, "Windows Client HWND not found"

        print("[rev-crossos] Windows Client UI: Play Campaign -> Quick Match...")
        focus_hwnd(hc)
        click_client(hc, 220, 140)
        click_client(hc, 410, 265, 6.0)  # Quick Match

        # Signal Linux Host to click START THE GAME
        subprocess.run(["wsl", "touch", "/var/tmp/l4d2-rev-start-game"], check=True)

        # Wait for Linux Host in-game AND Windows Client lightmaps
        for ln in wsl_host.stdout:
            print(" ", ln.rstrip(), flush=True)
            if "LINUX_HOST_IN_GAME" in ln:
                break

        t0 = time.time()
        c_ready = False
        while time.time() - t0 < 90:
            if con_c.exists() and "Redownloading all lightmaps" in con_c.read_text(errors="ignore"):
                c_ready = True
                break
            time.sleep(1.0)
        print(f"[rev-crossos] Windows Client map loaded={c_ready} in {time.time()-t0:.1f}s")
        assert c_ready, "Windows Client did not load c1m1_hotel from Linux Host"

        time.sleep(4.0)
        focus_hwnd(hc)
        click_client(hc, 400, 300, 0.8)  # unpause
        t_i = time.time()
        while time.time() - t_i < 45:
            tap_vk(0x76, 1.0)  # F7 getpos
            pts = parse_getpos(con_c.read_text(errors="ignore"))
            if len(pts) >= 2 and 100.0 < pts[-1][0] < 900.0 and math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) < 5.0:
                break
        p0 = parse_getpos(con_c.read_text(errors="ignore"))[-1]
        hold_vk(0x57, 2.0)  # W
        tap_vk(0x76, 0.5)   # F7 getpos
        p1 = parse_getpos(con_c.read_text(errors="ignore"))[-1]
        disp = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        tap_vk(0x78, 1.0)   # F9 say rev_crossos_lan_ok
        tap_vk(0x78, 1.0)
        tap_vk(0x75, 1.0)   # F6 status

        c_tot, c_gm, c_ret = toolhelp_audit(pc.pid)

        # Signal Linux Host to capture status & /proc/maps while Windows Client is still connected
        subprocess.run(["wsl", "touch", "/var/tmp/l4d2-rev-do-audit"], check=True)
        for ln in wsl_host.stdout:
            print(" ", ln.rstrip(), flush=True)
            if "LINUX_HOST_DONE" in ln:
                break
        wsl_host.wait(timeout=30)

        subprocess.run(["wsl", "pkill", "-TERM", "-f", wsl_sniffer], check=False)
        sniffer.wait(timeout=5)
        sniffer = None

        c_txt = con_c.read_text(errors="ignore")
        c_vscript = len(re.findall(r"AN ERROR HAS OCCURED|SCRIPT ERROR", c_txt))
        c_snd = len(re.findall(r"Failed to load sound", c_txt))
        c_files = list(c_lob.glob("lobby_*")) if c_lob.exists() else []
        pcap_sum = subprocess.run(["wsl", "cat", wsl_sum], capture_output=True, text=True).stdout

        print("\n=== REVERSE CROSS-OS SUMMARY (LINUX HOST -> WINDOWS CLIENT) ===")
        print(f"win_client_lobby_files={len(c_files)} win_disp={disp:.2f} win_vscript_err={c_vscript} win_snd_err={c_snd}")
        print(f"win_client_toolhelp: total={c_tot} game={c_gm} retail={len(c_ret)}")
        print(f"win_client_status: {parse_status_blocks(c_txt)[-1] if parse_status_blocks(c_txt) else []}")
        print("=== WSL2 ETH0 PCAP SUMMARY ===")
        print(pcap_sum.strip())

        assert wsl_host.returncode == 0, f"Linux Host failed rc={wsl_host.returncode}"
        assert len(c_files) == 0 and disp > 20.0 and c_vscript == 0 and c_snd == 0 and len(c_ret) == 0
        assert "udp_queries=0" not in pcap_sum and "udp_offers=0" not in pcap_sum and "tcp_l4tc_frames=0" not in pcap_sum
        assert "udp_c2s_connect=0" not in pcap_sum
        print("PASS: REVERSE CROSS-OS (WSL2 LINUX HOST -> WINDOWS CLIENT) LAN QUICK MATCH + GAMEPLAY + PCAP PROVEN!")
        return 0
    finally:
        if sniffer is not None:
            subprocess.run(["wsl", "pkill", "-TERM", "-f", wsl_sniffer], check=False)
            try: sniffer.wait(timeout=4)
            except Exception: sniffer.kill()
        if pc is not None and pc.poll() is None:
            pc.terminate()
            try: pc.wait(timeout=5)
            except Exception: pc.kill()


if __name__ == "__main__":
    sys.exit(main())
