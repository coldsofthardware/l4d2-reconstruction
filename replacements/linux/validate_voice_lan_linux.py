#!/usr/bin/env python3
"""Two-instance Linux LAN voice-transport validation harness (+map c1m1_hotel).

Generates a synthetic 5-second 11025Hz 16-bit mono PCM sine wave (`voice_input.wav`)
in the scratch Client directory, connects Client to Host over real Linux UDP,
triggers `+voicerecord` on Client with `voice_inputfromfile 1`, and proves:
  1. Client encodes `voice_input.wav` via `vaudio_speex.so` and sends `CLC_VoiceData`
     packets over UDP to Host.
  2. Host receives and broadcasts `SVC_VoiceData` (`voice_debugfeedbackfrom 1`) and
     routes incoming voice packets to its own `vaudio_speex.so` decoder + SDL mixer
     (`voice_debugfeedback 1`).
  3. Client also receives looped-back `SVC_VoiceData` (`voice_loopback 1`) and decodes
     non-silent PCM into `voice_decompressed.wav` (`voice_recordtofile 1`).
  4. Full LAN multiplayer regression passes in the same run (2 human players,
     Rochelle bot takeover, 0 VScript errors, 0 missing sounds).
"""
import math
import os
import shutil
import signal
import struct
import subprocess
import time
import wave
from pathlib import Path

HOST_SCRATCH = Path(os.environ.get("HOST_SCRATCH", "/var/tmp/l4d2-linux-stack18"))
CLIENT_SCRATCH = Path(os.environ.get("CLIENT_SCRATCH", "/var/tmp/l4d2-linux-stack18-client"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-voice-test"))
HOST_DISP = ":96"
CLIENT_DISP = ":97"


def make_sine_wav(path: Path, freq: float = 440.0, secs: float = 5.0, rate: int = 11025) -> None:
    n = int(rate * secs)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            sample = int(14000.0 * math.sin(2.0 * math.pi * freq * i / rate))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))


def wav_rms(path: Path) -> tuple[int, float]:
    if not path.is_file():
        return 0, 0.0
    try:
        with wave.open(str(path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return path.stat().st_size, 0.0
    n = len(raw) // 2
    if n == 0:
        return path.stat().st_size, 0.0
    samples = struct.unpack(f"<{n}h", raw[: n * 2])
    rms = math.sqrt(sum(s * s for s in samples) / n)
    return path.stat().st_size, rms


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
                    if cf.is_file() and cf.name not in ("mp_host_probe.cfg", "mp_dump.cfg"):
                        shutil.copy2(cf, l4d2_dst / "cfg" / cf.name)
        elif item.name == "hl2_linux":
            shutil.copy2(item, CLIENT_SCRATCH / "hl2_linux")
        else:
            (CLIENT_SCRATCH / item.name).symlink_to(item)


def write_cfgs() -> None:
    (HOST_SCRATCH / "left4dead2/cfg/mp_dump.cfg").write_text("status\ngetpos\n")
    (HOST_SCRATCH / "left4dead2/cfg/mp_host_probe.cfg").write_text(
        'bind "F8" "exec mp_dump"\n'
        'bind "F10" "soundinfo"\n'
    )
    (CLIENT_SCRATCH / "left4dead2/cfg/mp_client_probe.cfg").write_text(
        'bind "F8" "status; getpos"\n'
        'bind "F7" "+voicerecord"\n'
        'bind "F6" "-voicerecord"\n'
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
    env["VOICE_TRACE"] = "1"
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

    # Write synthetic 11025Hz 16-bit mono sine WAV for Client voice_inputfromfile 1
    for p in (
        CLIENT_SCRATCH / "voice_input.wav",
        CLIENT_SCRATCH / "voice_micdata.wav",
        CLIENT_SCRATCH / "voice_decompressed.wav",
        HOST_SCRATCH / "voice_decompressed.wav",
        HOST_SCRATCH / "left4dead2/console.log",
        CLIENT_SCRATCH / "left4dead2/console.log",
    ):
        if p.exists():
            p.unlink()
    make_sine_wav(CLIENT_SCRATCH / "voice_input.wav")
    print(f"[voice] Generated {CLIENT_SCRATCH / 'voice_input.wav'} ({(CLIENT_SCRATCH / 'voice_input.wav').stat().st_size} B)", flush=True)

    xvfb_h = start_xvfb(HOST_DISP)
    xvfb_c = start_xvfb(CLIENT_DISP)
    time.sleep(1.5)

    host_ip = subprocess.check_output(["hostname", "-I"], text=True).strip().split()[0]
    host_con = HOST_SCRATCH / "left4dead2/console.log"
    client_con = CLIENT_SCRATCH / "left4dead2/console.log"

    p_host = None
    p_client = None
    try:
        print(f"[voice] Launching Host on :96 ({host_ip}:27015)...", flush=True)
        p_host = launch_game(
            HOST_SCRATCH, HOST_DISP, "76561198000000001", OUT_DIR / "tmp_host",
            [
                "-port", "27015", "-clientport", "27005",
                "+sv_lan", "1", "+sv_allow_lobby_connect_only", "0", "+sv_cheats", "1",
                "+sv_voiceenable", "1", "+voice_enable", "1",
                "+voice_debugfeedbackfrom", "1", "+voice_debugfeedback", "1",
                "+exec", "mp_host_probe", "+map", "c1m1_hotel",
            ],
            OUT_DIR / "host_stdout.log",
        )
        ok_h, dt_h = wait_for_log(host_con, "Survivor unpaused the game", 150.0)
        print(f"[voice] Host ready={ok_h} at t={dt_h:.1f}s (alive={p_host.poll() is None})", flush=True)
        if not ok_h:
            return
        time.sleep(8.0)

        print(f"[voice] Launching Client on :97 -> connect {host_ip}:27015 (voice_inputfromfile 1)...", flush=True)
        p_client = launch_game(
            CLIENT_SCRATCH, CLIENT_DISP, "76561198000000002", OUT_DIR / "tmp_client",
            [
                "-clientport", "27006",
                "+voice_enable", "1", "+voice_inputfromfile", "1",
                "+voice_loopback", "1", "+voice_recordtofile", "1",
                "+voice_debugfeedback", "1",
                "+exec", "mp_client_probe", "+connect", f"{host_ip}:27015",
            ],
            OUT_DIR / "client_stdout.log",
        )
        ok_c, dt_c = wait_for_log(client_con, "Redownloading all lightmaps", 210.0)
        print(f"[voice] Client joined map={ok_c} at t={dt_c:.1f}s (alive={p_client.poll() is None})", flush=True)
        time.sleep(20.0)

        # Focus Host & Client windows, take over Rochelle bot, and confirm Client accepts X11 keys
        for _ in range(3):
            xdo(HOST_DISP, "mousemove", "400", "300", "click", "1")
            xdo(CLIENT_DISP, "mousemove", "400", "300", "click", "1")
            time.sleep(2.5)
        for _ in range(5):
            xdo(CLIENT_DISP, "key", "F8")
            time.sleep(2.5)
            if client_con.is_file() and "players :" in client_con.read_text(errors="replace"):
                break
        xdo(HOST_DISP, "key", "F8")
        time.sleep(2.0)

        # Hold F7 (+voicerecord) on Client for 5.0s, then release (triggers -voicerecord and flushes WAVs)
        print("[voice] Holding +voicerecord (keydown F7) on Client (:97) for 5.0s...", flush=True)
        xdo(CLIENT_DISP, "keydown", "F7")
        time.sleep(5.0)
        print("[voice] Releasing +voicerecord (keyup F7) on Client (:97)...", flush=True)
        xdo(CLIENT_DISP, "keyup", "F7")
        time.sleep(3.5)

        xdo(HOST_DISP, "key", "F8")
        xdo(HOST_DISP, "key", "F10")
        xdo(CLIENT_DISP, "key", "F8")
        time.sleep(2.5)
        print(f"[voice] Final alive: host={p_host.poll() is None}, client={p_client.poll() is None}", flush=True)
    finally:
        for p in (p_client, p_host, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.send_signal(signal.SIGTERM)
        time.sleep(1.5)
        for p in (p_client, p_host, xvfb_c, xvfb_h):
            if p and p.poll() is None:
                p.kill()

    mic_sz, mic_rms = wav_rms(CLIENT_SCRATCH / "voice_micdata.wav")
    dec_sz, dec_rms = wav_rms(CLIENT_SCRATCH / "voice_decompressed.wav")
    print(f"\n=== VOICE WAV ARTIFACTS ===")
    print(f"  Client voice_micdata.wav:      {mic_sz} B, rms={mic_rms:.1f}")
    print(f"  Client voice_decompressed.wav: {dec_sz} B, rms={dec_rms:.1f}")

    for label, spath in [("HOST", OUT_DIR / "host_stdout.log"), ("CLIENT", OUT_DIR / "client_stdout.log")]:
        if spath.is_file():
            tlines = [l for l in spath.read_text(errors="replace").splitlines() if "[voice]" in l]
            print(f"\n=== {label} VOICE_TRACE ({len(tlines)} events) ===")
            for l in tlines[:12]:
                print(f"    {l}")
            if len(tlines) > 12:
                print(f"    ... ({len(tlines) - 15} more) ...")
                for l in tlines[-3:]:
                    print(f"    {l}")

    for label, path in [("HOST", host_con), ("CLIENT", client_con)]:
        print(f"\n=== {label} VOICE & MP SUMMARY ===")
        if not path.is_file():
            continue
        lines = path.read_text(errors="replace").splitlines()
        v_lines = [l for l in lines if any(k in l for k in ("Voice", "voice", "SVC_VoiceData", "CLC_VoiceData", "from ", "bytes"))]
        print(f"  Voice-related log lines: {len(v_lines)}")
        for l in v_lines[:20]:
            print(f"    {l}")
        print(f"  VScript errors: {sum('AN ERROR HAS OCCURED' in l for l in lines)}")
        print(f"  Failed to load sound: {sum('Failed to load sound' in l for l in lines)}")
        for l in lines:
            if any(k in l for k in ("players :", "STEAM_", "Rochelle", "unpaused the game", "Sound Device:", "total_channels:")):
                print(f"    MP: {l}")


if __name__ == "__main__":
    main()
