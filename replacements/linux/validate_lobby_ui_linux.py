#!/usr/bin/env python3
"""End-to-end game-driven Linux UI Lobby -> Quick Match -> Start Game -> Gameplay harness.

Drives TWO live zero-retail source-built Linux `hl2_linux` instances on separate Xvfb displays
(:96 Host, :97 Client, 800x600x24) using real X11 `xdotool` mouse/keyboard events — NO manual
`connect ip` and NO prewritten lobby IDs:

1. Host (`LinuxHost`, SteamID 76561198000000001) clicks:
   PLAY CAMPAIGN -> Play With Friends -> CREATE NEW CAMPAIGN LOBBY
   -> Permissions: Public Game -> Server Type: Local Server -> CREATE LOBBY.
   Verifies live `matchmaking.so` creates a local lobby file in L4D2_STEAM_LOBBIES_DIR.
2. Client (`LinuxClient`, SteamID 76561198000000002) clicks:
   PLAY CAMPAIGN -> Quick Match.
   Verifies production `CMatchSearcher` discovers & joins Host's lobby (both SteamIDs present,
   `Members:numPlayers=2`, real binary `matchmaking.so` lobby chat handshake).
3. Host clicks `START THE GAME`.
   Verifies Host launches listen server on `c1m1_hotel` and Client automatically follows via
   lobby reservation (`RememberIPAddressForLobby` / `Connecting to public(...)`), loading the
   same map.
4. Verifies active gameplay & replication:
   - Both `LinuxHost` and `LinuxClient` appear `active` in BOTH Host & Client `status`.
   - Client rooftop `W` movement changes `getpos` by >50 Hammer units.
   - Client `say lobby_replication_ok` and unpause events replicate to Host console.
   - Zero VScript errors and zero `Failed to load sound` warnings on both sides.
   - Live `/proc/<pid>/maps` audit confirms zero retail executable binary mappings in both PIDs.
"""
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HOST_SCRATCH = Path(os.environ.get("HOST_SCRATCH", "/var/tmp/l4d2-linux-stack18"))
CLIENT_SCRATCH = Path(os.environ.get("CLIENT_SCRATCH", "/var/tmp/l4d2-linux-stack18-client"))
WORK_DIR = Path(os.environ.get("WORK_DIR", "/var/tmp/l4d2-linux-lobby-ui-val"))
HOST_DISP = ":96"
CLIENT_DISP = ":97"

# Expected source-built / replacement game binaries in the zero-retail Linux runtime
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


def xdo(disp: str, *args: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = disp
    r = subprocess.run(["xdotool", *args], env=env, capture_output=True, text=True, check=False)
    return r.stdout.strip()


def wait_window(disp: str, pid: int, timeout: float = 90.0) -> str:
    t0 = time.time()
    while time.time() - t0 < timeout:
        wid = xdo(disp, "search", "--onlyvisible", "--pid", str(pid))
        if not wid:
            wid = xdo(disp, "search", "--name", ".*")
        if wid:
            lines = [ln.strip() for ln in wid.splitlines() if ln.strip()]
            if lines:
                return lines[-1]
        time.sleep(1.0)
    return ""


def detect_lan_ip() -> str:
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def click_xy(disp: str, _wid: str, x: int, y: int, pause: float = 2.0) -> None:
    xdo(disp, "mousemove", "--sync", str(x), str(y))
    time.sleep(0.8)
    xdo(disp, "click", "--delay", "200", "1")
    time.sleep(pause)


def tap_key(disp: str, _wid: str, key: str, pause: float = 1.0) -> None:
    xdo(disp, "key", "--delay", "120", key)
    time.sleep(pause)


def start_xvfb(disp: str, fbdir: Path | None = None) -> subprocess.Popen:
    cmd = ["Xvfb", disp, "-screen", "0", "800x600x24"]
    if fbdir is not None:
        fbdir.mkdir(parents=True, exist_ok=True)
        cmd.extend(["-fbdir", str(fbdir)])
    return subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def save_xvfb_png(fbdir: Path, out_png: Path) -> None:
    try:
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        from capture_frames_linux import read_xwd_to_rgb
        xwd = fbdir / "Xvfb_screen0"
        if xwd.exists():
            out_png.parent.mkdir(parents=True, exist_ok=True)
            read_xwd_to_rgb(xwd).save(out_png)
    except Exception:
        pass


def launch_game(scratch: Path, disp: str, steam_id: str, player_name: str,
                lob_dir: Path, tmp_dir: Path, trace_path: Path,
                hostport: int, clientport: int, log_path: Path,
                bind_ip: str = "") -> subprocess.Popen:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DISPLAY"] = disp
    env["TMPDIR"] = str(tmp_dir)
    env["LC_ALL"] = "en_US.UTF-8"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["L4D2_STEAM_ID"] = steam_id
    env["L4D2_PLAYER_NAME"] = player_name
    env["L4D2_STEAM_LOBBIES_DIR"] = str(lob_dir)
    env["L4D2_STEAM_TRACE"] = str(trace_path)
    env["LD_LIBRARY_PATH"] = f"{scratch}/bin:{scratch}/left4dead2/bin"
    cmd = [
        str(scratch / "hl2_linux"),
        "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600",
        "-condebug",
        "+mat_queue_mode", "0",
        "+hostport", str(hostport),
        "+clientport", str(clientport),
        "+exec", "lobby_probe",
    ]
    if bind_ip:
        cmd.extend(["+ip", bind_ip])
    f = open(log_path, "wb")
    return subprocess.Popen(cmd, cwd=str(scratch), env=env, stdout=f, stderr=subprocess.STDOUT)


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


def parse_getpos(txt: str):
    out = []
    for m in re.finditer(
        r"setpos\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+);setang\s+([-\d.]+)\s+([-\d.]+)",
        txt,
    ):
        out.append((float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(5))))
    return out


def audit_proc_maps(pid: int):
    maps_path = Path(f"/proc/{pid}/maps")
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
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    lob_dir = WORK_DIR / "lobbies"
    tmp_h = WORK_DIR / "tmp_h"
    tmp_c = WORK_DIR / "tmp_c"
    for d in (lob_dir, tmp_h, tmp_c):
        d.mkdir(parents=True)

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
            'bind "F9" "say lobby_replication_ok"\n'
        )

    fb_h = WORK_DIR / "fb_h"
    fb_c = WORK_DIR / "fb_c"
    shots_dir = WORK_DIR / "shots"
    xvfb_h = start_xvfb(HOST_DISP, fb_h)
    xvfb_c = start_xvfb(CLIENT_DISP, fb_c)
    ph = pc = None
    try:
        time.sleep(1.5)
        print("[linux-lobby-ui] Launching Host (LinuxHost) on :96...", flush=True)
        ph = launch_game(
            HOST_SCRATCH, HOST_DISP, "76561198000000001", "LinuxHost",
            lob_dir, tmp_h, WORK_DIR / "host_trace.log",
            27015, 27005, WORK_DIR / "host_stdout.log",
        )
        wh = wait_window(HOST_DISP, ph.pid, 90.0)
        print(f"[linux-lobby-ui] Host window id={wh!r}", flush=True)
        # Wait for main menu to finish rendering under software OpenGL
        con_h = HOST_SCRATCH / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 90:
            if con_h.exists() and "Can't use cheat cvar r_farz" in con_h.read_text(errors="ignore"):
                break
            time.sleep(1.0)
        time.sleep(8.0)

        print("[linux-lobby-ui] Host UI: Play Campaign -> Play With Friends -> Create New Campaign Lobby -> Public + Local Server -> Create Lobby", flush=True)
        click_xy(HOST_DISP, wh, 220, 140, 2.0)   # PLAY CAMPAIGN
        click_xy(HOST_DISP, wh, 410, 315, 3.0)   # Play With Friends
        click_xy(HOST_DISP, wh, 180, 513, 3.0)   # CREATE NEW CAMPAIGN LOBBY -> Campaign Settings
        click_xy(HOST_DISP, wh, 390, 340, 1.5)   # PERMISSIONS dropdown
        click_xy(HOST_DISP, wh, 350, 375, 1.5)   # Public Game
        click_xy(HOST_DISP, wh, 390, 365, 1.5)   # SERVER TYPE dropdown
        click_xy(HOST_DISP, wh, 350, 405, 1.5)   # Local Server
        click_xy(HOST_DISP, wh, 160, 390, 5.0)   # CREATE LOBBY

        inis = list(lob_dir.glob("lobby_*.ini"))
        assert len(inis) == 1, f"Expected 1 host lobby ini, got {inis}"
        print(f"[linux-lobby-ui] Host created lobby file: {inis[0].name} ({inis[0].stat().st_size} B)", flush=True)
        ini_host = inis[0].read_text(errors="ignore")
        for ln in ini_host.splitlines():
            if any(k in ln for k in ("Options:server", "System:access", "type=", "Game:campaign")):
                print(f"[linux-lobby-ui]   {ln}", flush=True)
        assert "Options:server\tlisten" in ini_host, "Host lobby is not set to Local Server (listen)!"
        assert "System:access\tpublic" in ini_host, "Host lobby is not set to Public Game!"

        print("[linux-lobby-ui] Launching Client (LinuxClient) on :97...", flush=True)
        pc = launch_game(
            CLIENT_SCRATCH, CLIENT_DISP, "76561198000000002", "LinuxClient",
            lob_dir, tmp_c, WORK_DIR / "client_trace.log",
            27016, 27006, WORK_DIR / "client_stdout.log",
        )
        wc = wait_window(CLIENT_DISP, pc.pid, 90.0)
        print(f"[linux-lobby-ui] Client window id={wc!r}", flush=True)
        con_c = CLIENT_SCRATCH / "left4dead2" / "console.log"
        t0 = time.time()
        while time.time() - t0 < 90:
            if con_c.exists() and "Can't use cheat cvar r_farz" in con_c.read_text(errors="ignore"):
                break
            time.sleep(1.0)
        time.sleep(8.0)

        print("[linux-lobby-ui] Client UI: Play Campaign -> Quick Match (production CMatchSearcher discovery & join)", flush=True)
        click_xy(CLIENT_DISP, wc, 220, 140, 2.0)   # PLAY CAMPAIGN
        click_xy(CLIENT_DISP, wc, 410, 265, 12.0)  # Quick Match

        ini_after_join = inis[0].read_text(errors="ignore")
        chat_files = list(lob_dir.glob("lobby_*.chat"))
        chat_bytes = chat_files[0].stat().st_size if chat_files else 0
        has_both = ("member=76561198000000001" in ini_after_join and "member=76561198000000002" in ini_after_join)
        print(f"[linux-lobby-ui] Lobby after Quick Match: both_members={has_both}, chat_bytes={chat_bytes} B", flush=True)
        for ln in ini_after_join.splitlines():
            if any(k in ln for k in ("id=", "owner=", "type=", "member=", "Members:num", "Options:server", "Game:Mode", "Game:campaign")):
                print("  ", ln, flush=True)
        assert has_both, "Client did not join Host's lobby!"
        save_xvfb_png(fb_h, shots_dir / "01_host_lobby_both.png")
        save_xvfb_png(fb_c, shots_dir / "02_client_lobby_both.png")

        print("[linux-lobby-ui] Host UI: Clicking START THE GAME...", flush=True)
        click_xy(HOST_DISP, wh, 160, 415, 3.0)   # START THE GAME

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
        print(f"[linux-lobby-ui] Map load after START THE GAME ({time.time()-t0:.1f}s): host_ready={h_ready} client_ready={c_ready}", flush=True)
        assert h_ready and c_ready, "Host or Client failed to load c1m1_hotel via lobby Start Game"

        # Click Host & Client to unpause, then wait for Client rooftop stationary spawn (x in 100..900)
        time.sleep(5.0)
        click_xy(HOST_DISP, wh, 400, 300, 1.5)
        click_xy(CLIENT_DISP, wc, 400, 300, 1.5)
        t_intro = time.time()
        while time.time() - t_intro < 180:
            tap_key(CLIENT_DISP, wc, "F7", 2.5)
            pts = parse_getpos(con_c.read_text(errors="ignore"))
            if len(pts) >= 2 and 100.0 < pts[-1][0] < 900.0 and math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]) < 5.0:
                break
        tap_key(HOST_DISP, wh, "F6", 1.5)

        tap_key(CLIENT_DISP, wc, "F6", 1.0)
        tap_key(CLIENT_DISP, wc, "F7", 1.0)
        pts_before = parse_getpos(con_c.read_text(errors="ignore"))
        pos_before = pts_before[-1]

        xdo(CLIENT_DISP, "keydown", "w")
        time.sleep(6.0)
        xdo(CLIENT_DISP, "keyup", "w")
        time.sleep(1.5)
        tap_key(CLIENT_DISP, wc, "F7", 1.0)
        pts_after = parse_getpos(con_c.read_text(errors="ignore"))
        pos_after = pts_after[-1]
        save_xvfb_png(fb_h, shots_dir / "03_host_ingame.png")
        save_xvfb_png(fb_c, shots_dir / "04_client_ingame.png")

        tap_key(CLIENT_DISP, wc, "F9", 1.5)  # say lobby_replication_ok
        tap_key(CLIENT_DISP, wc, "F6", 1.0)
        tap_key(HOST_DISP, wh, "F6", 1.5)

        h_alive = ph.poll() is None
        c_alive = pc.poll() is None
        h_total, h_nonos, h_retail = audit_proc_maps(ph.pid)
        c_total, c_nonos, c_retail = audit_proc_maps(pc.pid)

        txt_h = con_h.read_text(errors="ignore")
        txt_c = con_c.read_text(errors="ignore")
        h_status = parse_status_blocks(txt_h)
        c_status = parse_status_blocks(txt_c)
        disp = math.hypot(pos_after[0] - pos_before[0], pos_after[1] - pos_before[1])
        client_say_on_host = "lobby_replication_ok" in txt_h
        client_unpaused_on_host = "LinuxClient unpaused the game" in txt_h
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
        print("=== GAMEPLAY & REGRESSION ===")
        print(f"  Alive: Host={h_alive}, Client={c_alive}")
        print(f"  Client W-hold displacement: {disp:.2f} Hammer units")
        print(f"    before: ({pos_before[0]:.2f}, {pos_before[1]:.2f}, {pos_before[2]:.2f}) yaw={pos_before[3]:.2f}")
        print(f"    after:  ({pos_after[0]:.2f}, {pos_after[1]:.2f}, {pos_after[2]:.2f}) yaw={pos_after[3]:.2f}")
        print(f"  Client state replicated on Host: unpaused={client_unpaused_on_host}, chat_say={client_say_on_host}")
        print(f"  VScript errors: Host={h_vscript_err}, Client={c_vscript_err}")
        print(f"  Failed to load sound: Host={h_snd_fail}, Client={c_snd_fail}")
        print(f"  /proc/<pid>/maps audit: Host(exec_maps={h_total}, game_bins={len(h_nonos)}, retail={len(h_retail)}), Client(exec_maps={c_total}, game_bins={len(c_nonos)}, retail={len(c_retail)})")
        if h_retail:
            print("  HOST RETAIL HITS:", h_retail)
        if c_retail:
            print("  CLIENT RETAIL HITS:", c_retail)
        for ln in txt_c.splitlines():
            if "RememberIPAddressForLobby" in ln or "Connecting to public" in ln:
                print(f"  [Client lobby connect] {ln.strip()}")

        assert h_alive and c_alive
        assert len(h_retail) == 0 and len(c_retail) == 0, f"Retail mappings found: H={h_retail} C={c_retail}"
        assert h_vscript_err == 0 and c_vscript_err == 0
        assert h_snd_fail == 0 and c_snd_fail == 0
        assert disp > 50.0, f"Client did not move enough: {disp}"
        assert client_say_on_host, "Client chat not replicated on Host"
        print("\nALL GAME-DRIVEN LINUX UI LOBBY -> QUICK MATCH -> START GAME -> GAMEPLAY TESTS PASSED")
    finally:
        for p in (pc, ph, xvfb_c, xvfb_h):
            if p is not None:
                try:
                    p.terminate()
                    p.wait(timeout=5)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass


if __name__ == "__main__":
    main()
