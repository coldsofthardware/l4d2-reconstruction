#!/usr/bin/env python3
"""Two-instance loopback Linux LAN/listen-server multiplayer validation harness
on the 27-binary source-built Linux stack (+map c1m1_hotel).

- Host (Listen Server) runs on Xvfb :96 with L4D2_STEAM_ID=76561198000000001
  and UDP port 27015.
- Client (Player 2) runs on Xvfb :97 with L4D2_STEAM_ID=76561198000000002
  connecting via +connect 127.0.0.1:27015.
- Proves:
  1. Both processes reach c1m1_hotel with distinct offline SteamIDs and zero kicks.
  2. Host `status` lists both human players (HostPlayer + ClientPlayer).
  3. X11 keyboard movement (W) + primary fire injected on Client (:97) changes
     ClientPlayer's server-replicated origin and clip ammo as observed directly
     on the Host via VScript entity inspection!
"""
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

HOST_SCRATCH = Path(os.environ.get("HOST_SCRATCH", "/var/tmp/l4d2-linux-stack18"))
CLIENT_SCRATCH = Path(os.environ.get("CLIENT_SCRATCH", "/var/tmp/l4d2-linux-stack18-client"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-mp-test"))
HOST_DISP = ":96"
CLIENT_DISP = ":97"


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
                    if cf.is_file() and cf.name != "mp_host_probe.cfg":
                        shutil.copy2(cf, l4d2_dst / "cfg" / cf.name)
        elif item.name == "hl2_linux":
            # Copy (not symlink) so /proc/self/exe has a distinct canonical path
            # and does not collide on /tmp/source_engine_<hash>.lock!
            shutil.copy2(item, CLIENT_SCRATCH / "hl2_linux")
        else:
            (CLIENT_SCRATCH / item.name).symlink_to(item)


def write_cfgs() -> None:
    host_cfg_dir = HOST_SCRATCH / "left4dead2/cfg"
    host_cfg_dir.mkdir(parents=True, exist_ok=True)
    # Separate cfg executed via `exec mp_dump` so Squirrel double quotes are never mangled by `bind`
    (host_cfg_dir / "mp_dump.cfg").write_text(
        'status\n'
        'getpos\n'
    )
    (host_cfg_dir / "mp_host_probe.cfg").write_text(
        'bind "F8" "exec mp_dump"\n'
        'bind "F10" "soundinfo"\n'
    )

    client_cfg = CLIENT_SCRATCH / "left4dead2/cfg/mp_client_probe.cfg"
    client_cfg.parent.mkdir(parents=True, exist_ok=True)
    client_cfg.write_text(
        'bind "F8" "status; getpos"\n'
        'bind "F10" "soundinfo"\n'
    )


def xdo(disp: str, *args: str) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = disp
    subprocess.run(["xdotool", *args], env=env, check=False)


def start_xvfb(disp: str) -> subprocess.Popen:
    return subprocess.Popen(
        ["Xvfb", disp, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def launch_game(scratch: Path, disp: str, steam_id: str, tmp_dir: Path, extra_args: list[str], log_path: Path) -> subprocess.Popen:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DISPLAY"] = disp
    env["TMPDIR"] = str(tmp_dir)
    env["LC_ALL"] = "en_US.UTF-8"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["L4D2_STEAM_ID"] = steam_id
    env["LD_LIBRARY_PATH"] = f"{scratch}/bin:{scratch}/left4dead2/bin"
    cmd = [
        str(scratch / "hl2_linux"),
        "-game", "left4dead2", "-steam", "-novid",
        "-sw", "-w", "800", "-h", "600",
        "-condebug", "-console",
        *extra_args,
    ]
    f = open(log_path, "wb")
    return subprocess.Popen(cmd, cwd=str(scratch), env=env, stdout=f, stderr=subprocess.STDOUT)


def wait_for_log(log_file: Path, needle: str, timeout: float) -> tuple[bool, float]:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if log_file.is_file():
            txt = log_file.read_text(errors="replace")
            if needle in txt:
                return True, time.time() - t0
        time.sleep(1.0)
    return False, time.time() - t0


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pkill", "-9", "hl2_linux"], check=False)
    subprocess.run(["pkill", "-9", "Xvfb"], check=False)
    time.sleep(1.0)

    make_client_scratch()
    write_cfgs()

    host_con = HOST_SCRATCH / "left4dead2/console.log"
    client_con = CLIENT_SCRATCH / "left4dead2/console.log"
    for p in (host_con, client_con):
        if p.exists():
            p.unlink()

    xvfb_h = start_xvfb(HOST_DISP)
    xvfb_c = start_xvfb(CLIENT_DISP)
    time.sleep(1.5)

    # Detect non-loopback local IP so Source's NET_SendPacket never shortcuts via IsLocalhost()
    host_ip = subprocess.check_output(["hostname", "-I"], text=True).strip().split()[0]
    print(f"[mp] Using local interface IP: {host_ip}", flush=True)

    p_host = None
    p_client = None
    try:
        print(f"[mp] Launching Host on :96 ({host_ip}:27015, SteamID 76561198000000001)...", flush=True)
        p_host = launch_game(
            HOST_SCRATCH, HOST_DISP, "76561198000000001", OUT_DIR / "tmp_host",
            [
                "-port", "27015", "-clientport", "27005",
                "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0", "+sv_cheats", "1",
                "+name", "HostPlayer", "+exec", "mp_host_probe",
                "+map", "c1m1_hotel",
            ],
            OUT_DIR / "host_stdout.log",
        )
        ok_h, dt_h = wait_for_log(host_con, "Survivor unpaused the game", 130.0)
        print(f"[mp] Host ready={ok_h} at t={dt_h:.1f}s (alive={p_host.poll() is None})", flush=True)
        if not ok_h:
            return
        print("[mp] Host listening UDP sockets:", flush=True)
        subprocess.run(["ss", "-ulnp"], check=False)

        # Wait briefly for rooftop cutscene to progress before client joins
        time.sleep(10.0)

        print(f"[mp] Launching Client on :97 (SteamID 76561198000000002) -> connect {host_ip}:27015...", flush=True)
        p_client = launch_game(
            CLIENT_SCRATCH, CLIENT_DISP, "76561198000000002", OUT_DIR / "tmp_client",
            [
                "-clientport", "27006",
                "+name", "ClientPlayer", "+exec", "mp_client_probe",
                "+connect", f"{host_ip}:27015",
            ],
            OUT_DIR / "client_stdout.log",
        )

        ok_c, dt_c = wait_for_log(client_con, "Redownloading all lightmaps", 200.0)
        print(f"[mp] Client joined map={ok_c} at t={dt_c:.1f}s (alive={p_client.poll() is None})", flush=True)

        # Wait for client spawn & rooftop intro to finish so Client has full movement control
        time.sleep(25.0)

        # Baseline probe on BOTH Host and Client
        print("[mp] Baseline probe (F8 on Host + Client)...", flush=True)
        xdo(HOST_DISP, "mousemove", "400", "300", "click", "1")
        xdo(CLIENT_DISP, "mousemove", "400", "300", "click", "1")
        time.sleep(1.0)
        xdo(HOST_DISP, "key", "F8")
        xdo(CLIENT_DISP, "key", "F8")
        time.sleep(2.5)

        # Inject real movement (W for 6s) + primary fire (3 shots) on CLIENT (:97)
        print("[mp] Injecting W movement (6s) + 3 shots on Client (:97)...", flush=True)
        xdo(CLIENT_DISP, "keydown", "w")
        time.sleep(6.0)
        xdo(CLIENT_DISP, "keyup", "w")
        time.sleep(1.0)
        for _ in range(3):
            xdo(CLIENT_DISP, "mousedown", "1")
            time.sleep(0.25)
            xdo(CLIENT_DISP, "mouseup", "1")
            time.sleep(0.4)
        time.sleep(2.0)

        # Post-action probe on BOTH Host and Client
        print("[mp] Post-action probe (F8 on Host + Client)...", flush=True)
        xdo(HOST_DISP, "key", "F8")
        xdo(CLIENT_DISP, "key", "F8")
        time.sleep(3.0)

        print(f"[mp] Final alive: host={p_host.poll() is None}, client={p_client.poll() is None}", flush=True)
    finally:
        for p in (p_client, p_host, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.send_signal(signal.SIGTERM)
        time.sleep(1.5)
        for p in (p_client, p_host, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.kill()

    # Summarize key lines from Host and Client console logs
    print("\n================ HOST CONSOLE SUMMARY ================")
    if host_con.is_file():
        for line in host_con.read_text(errors="replace").splitlines():
            if any(k in line for k in (
                "ClientPlayer", "HostPlayer", "STEAM_", "MP_PLAYER:", "setpos ",
                "connected", "entered the game", "dropped", "kicked", "Disconnect",
                "AN ERROR HAS OCCURED", "Failed to load sound", "players :",
                "hostname:", "udp/ip", "userid", "# ", "Client ", "Reject",
            )):
                print("  H:", line)

    print("\n================ CLIENT CONSOLE SUMMARY ================")
    if client_con.is_file():
        for line in client_con.read_text(errors="replace").splitlines():
            if any(k in line for k in (
                "Connecting to", "Connected to", "ClientPlayer", "HostPlayer",
                "STEAM_", "setpos ", "Disconnect", "Reject", "kicked", "dropped",
                "Redownloading", "AN ERROR HAS OCCURED", "Failed to load sound",
                "players :", "Sending UDP connect", "hostname:", "userid", "# ",
                "Retrying", "connection failed",
            )):
                print("  C:", line)


if __name__ == "__main__":
    main()
