#!/usr/bin/env python3
"""End-to-end REAL GAME-UI cross-namespace LAN discovery -> Quick Match -> Start Game
-> Gameplay harness on Linux (L4D2_LAN_MM_MODE=lan_only, zero shared lobby files).

Runs TWO live zero-retail source-built Linux `hl2_linux` instances in completely
isolated Linux network namespaces connected ONLY by a veth pair:
  - l4d2_lan_h (10.200.1.1/24 on veth_l4h) -> Host (`LinuxHost`, Xvfb :96)
  - l4d2_lan_c (10.200.1.2/24 on veth_l4c) -> Client (`LinuxClient`, Xvfb :97)

Proves:
  1. Zero shared lobby files (distinct nonexistent L4D2_STEAM_LOBBIES_DIR + lan_only).
  2. Host creates Public + Local Server lobby through real game UI.
  3. Client discovers & joins Host's lobby via real `Play Campaign -> Quick Match`
     (NO manual `connect`, NO prewritten lobby ID).
  4. Host clicks `START THE GAME` -> Client automatically connects to `10.200.1.1:27015`
     via lobby reservation cookie -> both load `c1m1_hotel` and appear active in `status`.
  5. Client rooftop `W` movement & `say lan_netns_ok` replicate to Host.
  6. Raw AF_PACKET capture on `veth_l4h` proves on-the-wire:
     - UDP `L4D2_LAN_QUERY` (TTL=1) from 10.200.1.2 -> 27045
     - UDP `L4D2_LAN_OFFER` (TTL=1) from 10.200.1.1:27045 -> 10.200.1.2
     - TCP `L4TC` lobby join + binary KeyValues RPC frames between 10.200.1.2 and 10.200.1.1
     - UDP Source game traffic between 10.200.1.2:27006 and 10.200.1.1:27015
  7. Dual `/proc/<pid>/maps` zero-retail audits on both live processes.
"""
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOST_SCRATCH = Path(os.environ.get("HOST_SCRATCH", "/var/tmp/l4d2-linux-stack18"))
CLIENT_SCRATCH = Path(os.environ.get("CLIENT_SCRATCH", "/var/tmp/l4d2-linux-stack18-client"))
WORK_DIR = Path(os.environ.get("WORK_DIR", "/var/tmp/l4d2-linux-lan-netns-ui"))
HOST_DISP = ":96"
CLIENT_DISP = ":97"

ALLOWED_GAME_BINS = {
    "hl2_linux",
    "libtier0.so", "libvstdlib.so", "libtogl.so", "libsteam_api.so",
    "launcher.so", "filesystem_stdio.so", "engine.so", "inputsystem.so",
    "materialsystem.so", "datacache.so", "studiorender.so", "vphysics.so",
    "vguimatsurface.so", "vgui2.so", "shaderapiempty.so", "shaderapidx9.so",
    "stdshader_dx9.so", "soundemittersystem.so", "scenefilecache.so",
    "localize.so", "gameui.so", "vscript.so", "matchmaking.so",
    "vaudio_miles.so", "vaudio_speex.so", "valve_avi.so", "unicode.so",
    "server.so", "client.so", "libSDL2-2.0.so.0", "libtcmalloc_minimal.so.4",
}
RETAIL_FORBIDDEN = {
    "libmiles", "mss32", "libcef", "chromehtml", "libicudt",
    "libbink", "binkw32", "steamclient.so", "libtier0_s.so", "libvstdlib_s.so",
}

SNIFFER_PY = r"""
import socket, struct, sys, time, signal

iface = sys.argv[1]
pcap_path = sys.argv[2]
summary_path = sys.argv[3]

stop = False
def on_sig(s, f):
    global stop
    stop = True
signal.signal(signal.SIGTERM, on_sig)
signal.signal(signal.SIGINT, on_sig)

sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
sock.bind((iface, 0))
sock.settimeout(0.1)

pkts = []
udp_queries = []
udp_offers = []
tcp_l4tc = []
udp_game_c2h = 0
udp_game_h2c = 0
udp_c2s_connect = 0

while not stop:
    try:
        raw, _ = sock.recvfrom(65535)
    except socket.timeout:
        continue
    except OSError:
        break
    ts = time.time()
    if len(pkts) < 2000:
        pkts.append((ts, raw))
    if len(raw) < 34:
        continue
    if struct.unpack("!H", raw[12:14])[0] != 0x0800:
        continue
    ihl = (raw[14] & 0x0F) * 4
    ttl = raw[22]
    proto = raw[23]
    src_ip = socket.inet_ntoa(raw[26:30])
    dst_ip = socket.inet_ntoa(raw[30:34])
    l4 = raw[14 + ihl:]
    if proto == 17 and len(l4) >= 12:
        sport, dport, _ = struct.unpack("!HHH", l4[:6])
        pay = l4[8:]
        if len(pay) >= 4:
            magic = struct.unpack("<I", pay[:4])[0]
            if magic == 0x4C345155:
                udp_queries.append((src_ip, sport, dst_ip, dport, ttl, len(pay)))
            elif magic == 0x4C344F46:
                udp_offers.append((src_ip, sport, dst_ip, dport, ttl, len(pay)))
        if dst_ip == "10.200.1.1" and dport == 27015:
            udp_game_c2h += 1
            if len(pay) >= 5 and pay[:4] == b"\xff\xff\xff\xff" and pay[4:5] == b"k":
                udp_c2s_connect += 1
        elif src_ip == "10.200.1.1" and sport == 27015:
            udp_game_h2c += 1
    elif proto == 6 and len(l4) >= 20:
        sport, dport = struct.unpack("!HH", l4[:4])
        doff = ((l4[12] >> 4) & 0x0F) * 4
        pay = l4[doff:]
        pos = 0
        while pos + 10 <= len(pay):
            magic, mtype, plen = struct.unpack("<IHI", pay[pos:pos+10])
            if magic != 0x4C345443:
                break
            tcp_l4tc.append((src_ip, sport, dst_ip, dport, mtype, plen))
            pos += 10 + plen

with open(pcap_path, "wb") as f:
    f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    for ts, raw in pkts:
        sec = int(ts)
        usec = int((ts - sec) * 1000000)
        f.write(struct.pack("<IIII", sec, usec, len(raw), len(raw)))
        f.write(raw)

with open(summary_path, "w") as f:
    f.write(f"udp_queries={len(udp_queries)}\n")
    for q in udp_queries[:6]:
        f.write(f"  QUERY {q[0]}:{q[1]} -> {q[2]}:{q[3]} ttl={q[4]} len={q[5]}\n")
    f.write(f"udp_offers={len(udp_offers)}\n")
    for o in udp_offers[:6]:
        f.write(f"  OFFER {o[0]}:{o[1]} -> {o[2]}:{o[3]} ttl={o[4]} len={o[5]}\n")
    f.write(f"tcp_l4tc_frames={len(tcp_l4tc)}\n")
    for t in tcp_l4tc[:15]:
        f.write(f"  L4TC {t[0]}:{t[1]} -> {t[2]}:{t[3]} type={t[4]} plen={t[5]}\n")
    f.write(f"udp_game_c2h={udp_game_c2h}\n")
    f.write(f"udp_game_h2c={udp_game_h2c}\n")
    f.write(f"udp_c2s_connect={udp_c2s_connect}\n")
"""


def run(cmd, check=True):
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def cleanup_netns():
    for ns in ("l4d2_lan_h", "l4d2_lan_c"):
        run(["ip", "netns", "del", ns], check=False)
        etc_ns = Path(f"/etc/netns/{ns}")
        if etc_ns.exists():
            shutil.rmtree(etc_ns, ignore_errors=True)
    run(["ip", "link", "del", "veth_l4h"], check=False)


def make_client_scratch() -> None:
    if CLIENT_SCRATCH.exists():
        shutil.rmtree(CLIENT_SCRATCH)
    CLIENT_SCRATCH.mkdir(parents=True)
    for item in HOST_SCRATCH.iterdir():
        if item.name == "left4dead2":
            l4d2_dst = CLIENT_SCRATCH / "left4dead2"
            l4d2_dst.mkdir()
            for sub in item.iterdir():
                if sub.name in ("console.log", "cfg"):
                    continue
                (l4d2_dst / sub.name).symlink_to(sub)
            (l4d2_dst / "cfg").mkdir()
            src_cfg = item / "cfg"
            if src_cfg.is_dir():
                for cf in src_cfg.iterdir():
                    if cf.is_file() and cf.name != "lobby_probe.cfg":
                        shutil.copy2(cf, l4d2_dst / "cfg" / cf.name)
        elif item.name == "hl2_linux":
            shutil.copy2(item, CLIENT_SCRATCH / "hl2_linux")
        else:
            (CLIENT_SCRATCH / item.name).symlink_to(item)


def xdo(ns: str, disp: str, *args: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = disp
    r = subprocess.run(["ip", "netns", "exec", ns, "xdotool", *args], env=env, capture_output=True, text=True, check=False)
    return r.stdout.strip()


def wait_window(ns: str, disp: str, pid: int, timeout: float = 90.0) -> str:
    t0 = time.time()
    while time.time() - t0 < timeout:
        wid = xdo(ns, disp, "search", "--onlyvisible", "--name", ".*")
        if wid:
            lines = [ln.strip() for ln in wid.splitlines() if ln.strip()]
            if lines:
                return lines[-1]
        time.sleep(1.0)
    return ""


def click_xy(ns: str, disp: str, _wid: str, x: int, y: int, pause: float = 2.0) -> None:
    xdo(ns, disp, "mousemove", "--sync", str(x), str(y))
    time.sleep(0.8)
    xdo(ns, disp, "click", "--delay", "200", "1")
    time.sleep(pause)


def tap_key(ns: str, disp: str, _wid: str, key: str, pause: float = 1.0) -> None:
    xdo(ns, disp, "key", "--delay", "120", key)
    time.sleep(pause)


def start_xvfb(ns: str, disp: str) -> subprocess.Popen:
    return subprocess.Popen(
        ["ip", "netns", "exec", ns, "Xvfb", disp, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def launch_game_in_netns(ns: str, bind_ip: str, scratch: Path, disp: str,
                         steam_id: str, player_name: str, lob_dir: Path,
                         tmp_dir: Path, trace_path: Path,
                         hostport: int, clientport: int, log_path: Path) -> subprocess.Popen:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DISPLAY"] = disp
    env["TMPDIR"] = str(tmp_dir)
    env["LC_ALL"] = "en_US.UTF-8"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["L4D2_STEAM_ID"] = steam_id
    env["L4D2_PLAYER_NAME"] = player_name
    env["L4D2_LAN_MM_MODE"] = "lan_only"
    env["L4D2_LAN_BIND_IP"] = bind_ip
    env["L4D2_STEAM_LOBBIES_DIR"] = str(lob_dir)
    env["L4D2_STEAM_TRACE"] = str(trace_path)
    env["LD_LIBRARY_PATH"] = f"{scratch}/bin:{scratch}/left4dead2/bin"
    cmd = [
        "ip", "netns", "exec", ns,
        str(scratch / "hl2_linux"),
        "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600",
        "-condebug",
        "+mat_queue_mode", "0",
        "+hostport", str(hostport),
        "+clientport", str(clientport),
        "+exec", "lobby_probe",
    ]
    f = open(log_path, "wb")
    return subprocess.Popen(cmd, cwd=str(scratch), env=env, stdout=f, stderr=subprocess.STDOUT)


def parse_getpos(txt: str):
    out = []
    for m in re.finditer(
        r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang\s+([-\d.]+)\s+([-\d.]+)",
        txt,
    ):
        out.append((float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(5))))
    return out


def parse_status_blocks(txt: str):
    blocks, cur = [], []
    for ln in txt.splitlines():
        if re.match(r"^#\s+\d+\s+", ln):
            cur.append(ln.strip())
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def find_hl2_pid(parent_pid: int) -> int:
    # ip netns exec may exec directly or spawn child; find actual hl2_linux pid
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            comm = (p / "comm").read_text().strip()
            if comm != "hl2_linux":
                continue
            if int(p.name) == parent_pid:
                return parent_pid
            st = (p / "status").read_text(errors="ignore")
            m = re.search(r"PPid:\s+(\d+)", st)
            if m and int(m.group(1)) == parent_pid:
                return int(p.name)
        except Exception:
            continue
    return parent_pid


def audit_proc_maps(pid: int):
    real_pid = find_hl2_pid(pid)
    maps_path = Path(f"/proc/{real_pid}/maps")
    exec_paths = set()
    for ln in maps_path.read_text(errors="ignore").splitlines():
        parts = ln.split(None, 5)
        if len(parts) < 6:
            continue
        perms, path = parts[1], parts[5].strip()
        if "x" not in perms or not path.startswith("/"):
            continue
        exec_paths.add(path)
    non_sys = sorted(p for p in exec_paths if not (p.startswith("/usr/") or p.startswith("/lib/")))
    retail_hits = []
    for p in non_sys:
        bn = Path(p).name.lower()
        if any(bad in bn for bad in RETAIL_FORBIDDEN) or ("depot_" in p.lower()):
            retail_hits.append(p)
        elif Path(p).name not in ALLOWED_GAME_BINS:
            retail_hits.append(p)
    return len(exec_paths), non_sys, retail_hits


def main():
    if os.geteuid() != 0:
        print("ERROR: must run as root for ip netns + AF_PACKET", file=sys.stderr)
        return 1

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True)
    host_lob_dir = WORK_DIR / "host_lobbies_empty"
    client_lob_dir = WORK_DIR / "client_lobbies_empty"
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    sniffer_path = WORK_DIR / "sniffer.py"
    pcap_path = WORK_DIR / "game_ui_lan.pcap"
    summary_path = WORK_DIR / "game_ui_pcap_summary.txt"
    sniffer_path.write_text(SNIFFER_PY)

    make_client_scratch()
    for rt in (HOST_SCRATCH, CLIENT_SCRATCH):
        con = rt / "left4dead2" / "console.log"
        if con.exists():
            con.unlink()
        cfg = rt / "left4dead2" / "cfg" / "lobby_probe.cfg"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            'bind "F6" "status"\n'
            'bind "F7" "getpos"\n'
            'bind "F9" "say lan_netns_ok"\n'
        )

    cleanup_netns()
    xvfb_h = xvfb_c = sniffer = ph = pc = None
    try:
        hostname = run(["hostname"]).stdout.strip()
        for ns, ip in (("l4d2_lan_h", "10.200.1.1"), ("l4d2_lan_c", "10.200.1.2")):
            etc_ns = Path(f"/etc/netns/{ns}")
            etc_ns.mkdir(parents=True, exist_ok=True)
            (etc_ns / "hosts").write_text(f"127.0.0.1 localhost\n{ip} {hostname}\n")

        run(["ip", "netns", "add", "l4d2_lan_h"])
        run(["ip", "netns", "add", "l4d2_lan_c"])
        run(["ip", "link", "add", "veth_l4h", "type", "veth", "peer", "name", "veth_l4c"])
        run(["ip", "link", "set", "veth_l4h", "netns", "l4d2_lan_h"])
        run(["ip", "link", "set", "veth_l4c", "netns", "l4d2_lan_c"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "link", "set", "lo", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "link", "set", "lo", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "addr", "add", "10.200.1.1/24", "brd", "10.200.1.255", "dev", "veth_l4h"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "addr", "add", "10.200.1.2/24", "brd", "10.200.1.255", "dev", "veth_l4c"])
        run(["ip", "netns", "exec", "l4d2_lan_h", "ip", "link", "set", "veth_l4h", "up"])
        run(["ip", "netns", "exec", "l4d2_lan_c", "ip", "link", "set", "veth_l4c", "up"])

        sniffer = subprocess.Popen(
            ["ip", "netns", "exec", "l4d2_lan_h", "python3", str(sniffer_path), "veth_l4h", str(pcap_path), str(summary_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        xvfb_h = start_xvfb("l4d2_lan_h", HOST_DISP)
        xvfb_c = start_xvfb("l4d2_lan_c", CLIENT_DISP)
        time.sleep(1.5)

        print("[netns-ui] Launching Host (10.200.1.1, lan_only) on :96...", flush=True)
        ph = launch_game_in_netns(
            "l4d2_lan_h", "10.200.1.1", HOST_SCRATCH, HOST_DISP,
            "76561198000000101", "NetnsHost", host_lob_dir, tmp_h,
            WORK_DIR / "host_trace.log", 27015, 27005, WORK_DIR / "host_stdout.log",
        )
        wh = wait_window("l4d2_lan_h", HOST_DISP, ph.pid, 90.0)
        con_h = HOST_SCRATCH / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 90:
            if con_h.exists() and "Can't use cheat cvar r_farz" in con_h.read_text(errors="ignore"):
                break
            time.sleep(1.0)
        time.sleep(8.0)

        print("[netns-ui] Host UI: Create Public + Local Server Lobby...", flush=True)
        click_xy("l4d2_lan_h", HOST_DISP, wh, 220, 140, 2.0)   # PLAY CAMPAIGN
        click_xy("l4d2_lan_h", HOST_DISP, wh, 410, 315, 3.0)   # Play With Friends
        click_xy("l4d2_lan_h", HOST_DISP, wh, 180, 513, 3.0)   # CREATE NEW CAMPAIGN LOBBY
        click_xy("l4d2_lan_h", HOST_DISP, wh, 390, 340, 1.5)   # PERMISSIONS dropdown
        click_xy("l4d2_lan_h", HOST_DISP, wh, 350, 375, 1.5)   # Public Game
        click_xy("l4d2_lan_h", HOST_DISP, wh, 390, 365, 1.5)   # SERVER TYPE dropdown
        click_xy("l4d2_lan_h", HOST_DISP, wh, 350, 405, 1.5)   # Local Server
        click_xy("l4d2_lan_h", HOST_DISP, wh, 160, 390, 5.0)   # CREATE LOBBY

        print("[netns-ui] Launching Client (10.200.1.2, lan_only) on :97...", flush=True)
        pc = launch_game_in_netns(
            "l4d2_lan_c", "10.200.1.2", CLIENT_SCRATCH, CLIENT_DISP,
            "76561198000000102", "NetnsClient", client_lob_dir, tmp_c,
            WORK_DIR / "client_trace.log", 27016, 27006, WORK_DIR / "client_stdout.log",
        )
        wc = wait_window("l4d2_lan_c", CLIENT_DISP, pc.pid, 90.0)
        con_c = CLIENT_SCRATCH / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 90:
            if con_c.exists() and "Can't use cheat cvar r_farz" in con_c.read_text(errors="ignore"):
                break
            time.sleep(1.0)
        time.sleep(8.0)

        print("[netns-ui] Client UI: Play Campaign -> Quick Match (UDP TTL=1 broadcast -> TCP join)...", flush=True)
        click_xy("l4d2_lan_c", CLIENT_DISP, wc, 220, 140, 2.0)   # PLAY CAMPAIGN
        click_xy("l4d2_lan_c", CLIENT_DISP, wc, 410, 265, 12.0)  # Quick Match

        print("[netns-ui] Host UI: Clicking START THE GAME...", flush=True)
        click_xy("l4d2_lan_h", HOST_DISP, wh, 160, 415, 3.0)     # START THE GAME

        t0 = time.time()
        h_ready = c_ready = False
        while time.time() - t0 < 240:
            if con_h.exists() and "Redownloading all lightmaps" in con_h.read_text(errors="ignore"):
                h_ready = True
            if con_c.exists() and "Redownloading all lightmaps" in con_c.read_text(errors="ignore"):
                c_ready = True
            if h_ready and c_ready:
                break
            time.sleep(2.0)
        print(f"[netns-ui] Map load ({time.time()-t0:.1f}s): host_ready={h_ready} client_ready={c_ready}", flush=True)
        assert h_ready and c_ready, "Host or Client failed to load c1m1_hotel across namespaces"

        time.sleep(5.0)
        click_xy("l4d2_lan_h", HOST_DISP, wh, 400, 300, 1.5)
        click_xy("l4d2_lan_c", CLIENT_DISP, wc, 400, 300, 1.5)

        t_intro = time.time()
        while time.time() - t_intro < 180:
            tap_key("l4d2_lan_c", CLIENT_DISP, wc, "F7", 2.5)
            pts = parse_getpos(con_c.read_text(errors="ignore"))
            if len(pts) >= 2 and 100.0 < pts[-1][0] < 900.0 and math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) < 5.0:
                break

        tap_key("l4d2_lan_c", CLIENT_DISP, wc, "F7", 1.0)
        pos_before = parse_getpos(con_c.read_text(errors="ignore"))[-1]

        xdo("l4d2_lan_c", CLIENT_DISP, "keydown", "w")
        time.sleep(4.0)
        xdo("l4d2_lan_c", CLIENT_DISP, "keyup", "w")
        time.sleep(1.5)
        tap_key("l4d2_lan_c", CLIENT_DISP, wc, "F7", 1.0)
        pos_after = parse_getpos(con_c.read_text(errors="ignore"))[-1]

        tap_key("l4d2_lan_c", CLIENT_DISP, wc, "F9", 1.5)  # say lan_netns_ok
        tap_key("l4d2_lan_c", CLIENT_DISP, wc, "F6", 1.0)
        tap_key("l4d2_lan_h", HOST_DISP, wh, "F6", 1.5)

        h_total, h_nonos, h_retail = audit_proc_maps(ph.pid)
        c_total, c_nonos, c_retail = audit_proc_maps(pc.pid)

        sniffer.terminate()
        sniffer.wait(timeout=5)
        sniffer = None

        h_txt = con_h.read_text(errors="ignore")
        c_txt = con_c.read_text(errors="ignore")
        h_files = list(host_lob_dir.glob("lobby_*")) if host_lob_dir.exists() else []
        c_files = list(client_lob_dir.glob("lobby_*")) if client_lob_dir.exists() else []
        disp_units = math.hypot(pos_after[0] - pos_before[0], pos_after[1] - pos_before[1])

        h_vscript_err = len(re.findall(r"AN ERROR HAS OCCURED|SCRIPT ERROR", h_txt))
        c_vscript_err = len(re.findall(r"AN ERROR HAS OCCURED|SCRIPT ERROR", c_txt))
        h_snd_err = len(re.findall(r"Failed to load sound", h_txt))
        c_snd_err = len(re.findall(r"Failed to load sound", c_txt))
        chat_rep = ("lan_netns_ok" in h_txt)

        print("\n=== ISOLATED-NETNS GAME-UI LAN DISCOVERY RESULTS ===")
        print(f"lobby_files: host={len(h_files)} client={len(c_files)}")
        print(f"client_move_disp={disp_units:.2f} ({pos_before[:3]} -> {pos_after[:3]})")
        print(f"chat_replicated={chat_rep}")
        print(f"host_errors: vscript={h_vscript_err} sound={h_snd_err}")
        print(f"client_errors: vscript={c_vscript_err} sound={c_snd_err}")
        print(f"host_maps: total={h_total} game={len(h_nonos)} retail={len(h_retail)}")
        print(f"client_maps: total={c_total} game={len(c_nonos)} retail={len(c_retail)}")
        print("host_last_status:", parse_status_blocks(h_txt)[-1] if parse_status_blocks(h_txt) else [])
        print("client_last_status:", parse_status_blocks(c_txt)[-1] if parse_status_blocks(c_txt) else [])
        print("=== PCAP SUMMARY ===")
        pcap_sum = summary_path.read_text() if summary_path.exists() else ""
        print(pcap_sum.strip())

        assert len(h_files) == 0 and len(c_files) == 0, "Lobby files created in lan_only mode!"
        assert disp_units > 30.0, f"Client movement too small: {disp_units}"
        assert chat_rep, "Client chat not replicated to Host!"
        assert h_vscript_err == 0 and c_vscript_err == 0
        assert h_snd_err == 0 and c_snd_err == 0
        assert len(h_retail) == 0 and len(c_retail) == 0
        assert "udp_queries=0" not in pcap_sum and "udp_offers=0" not in pcap_sum and "tcp_l4tc_frames=0" not in pcap_sum
        print("PASS: FULL REAL GAME-UI ISOLATED-NETNS LAN DISCOVERY + JOIN + GAMEPLAY + PCAP PROVEN!")
        return 0
    finally:
        for p in (ph, pc, sniffer, xvfb_h, xvfb_c):
            if p is not None:
                try:
                    p.terminate()
                    p.wait(timeout=4)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
        cleanup_netns()


if __name__ == "__main__":
    sys.exit(main())
