#!/usr/bin/env python3
"""Interactive Linux gameplay, X11 input, simulation, and dummy-audio validation harness.

Runs the 20-binary source-built Linux stack on +map c1m1_hotel under Xvfb + Mesa llvmpipe
with SDL_AUDIODRIVER=dummy (no -nosound), injects real X11 keyboard/mouse events via xdotool,
and captures before/after player state (origin, eye angles, velocity, health, weapon, clip ammo),
engine soundinfo, and framebuffer pixel deltas.
"""
import os
import re
import signal
import struct
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageChops

SCRATCH = Path(os.environ.get("SCRATCH", "/var/tmp/l4d2-linux-stack18"))
FBDIR = Path("/var/tmp/l4d2-linux-fb-gp")
OUTDIR = Path(os.environ.get("OUTDIR", "/var/tmp/l4d2-linux-gp"))
DISPLAY = os.environ.get("GP_DISPLAY", ":96")
MAP = os.environ.get("MAP", "c1m1_hotel")


def capture_xwd(out_png: Path) -> dict:
    xwd = FBDIR / "Xvfb_screen0"
    data = xwd.read_bytes()
    hdr_size, file_ver, pixmap_fmt, pixmap_depth, w, h = struct.unpack(">6I", data[:24])
    bpl = struct.unpack(">I", data[48:52])[0]
    bpp = struct.unpack(">I", data[44:48])[0]
    ncolors = struct.unpack(">I", data[76:80])[0]
    pix_off = hdr_size + ncolors * 12
    px = data[pix_off : pix_off + h * bpl]
    img = Image.frombytes("RGB", (w, h), px, "raw", "BGRX" if bpp == 32 else "BGR", bpl, 1)
    img.save(out_png)
    pixels = list(img.getdata())
    nonblack = sum(1 for r, g, b in pixels if (r | g | b) != 0)
    return {
        "path": str(out_png),
        "nonblack_pct": round(100.0 * nonblack / len(pixels), 2),
        "unique_colors": len(set(pixels)),
        "img": img,
    }


def frame_diff_pct(img_a: Image.Image, img_b: Image.Image) -> float:
    diff = ImageChops.difference(img_a, img_b)
    px = list(diff.getdata())
    changed = sum(1 for r, g, b in px if (r + g + b) > 12)
    return round(100.0 * changed / len(px), 2)


def xdo(env: dict, *args: str) -> str:
    r = subprocess.run(["xdotool", *args], env=env, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


def wait_for_console_marker(log_path: Path, marker: str, timeout_s: float) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if log_path.exists():
            txt = log_path.read_text(encoding="latin-1", errors="ignore")
            if marker in txt:
                return True
        time.sleep(1.0)
    return False


def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    FBDIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pkill", "-9", "hl2_linux"], stderr=subprocess.DEVNULL)
    for p in Path("/tmp").glob("source_engine_*.lock"):
        p.unlink(missing_ok=True)

    # Write temporary local probe cfg + VScript inside scratch runtime only (never in repo)
    cfg_dir = SCRATCH / "left4dead2/cfg"
    vscript_dir = SCRATCH / "left4dead2/scripts/vscripts"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    vscript_dir.mkdir(parents=True, exist_ok=True)

    (vscript_dir / "gp_probe.nut").write_text(
        'local p = GetListenServerHost();\n'
        'if (p == null) { printl("GP_PROBE NO_PLAYER t=" + Time()); return; }\n'
        'local o = p.GetOrigin();\n'
        'local a = p.EyeAngles();\n'
        'local v = p.GetVelocity();\n'
        'local w = p.GetActiveWeapon();\n'
        'local wn = w ? w.GetClassname() : "none";\n'
        'local clip = w ? NetProps.GetPropInt(w, "m_iClip1") : -1;\n'
        'local flags = NetProps.GetPropInt(p, "m_fFlags");\n'
        'printl("GP_PROBE t=" + format("%.2f", Time())'
        ' + " frame=" + GetFrameCount()'
        ' + " pos=" + format("%.1f,%.1f,%.1f", o.x, o.y, o.z)'
        ' + " eye=" + format("%.1f,%.1f,%.1f", a.x, a.y, a.z)'
        ' + " vel=" + format("%.1f,%.1f,%.1f", v.x, v.y, v.z)'
        ' + " hp=" + p.GetHealth()'
        ' + " flags=" + flags'
        ' + " wep=" + wn'
        ' + " clip=" + clip'
        ' + " intro=" + Director.IsPlayingIntro()'
        ' + " leftsafe=" + Director.HasAnySurvivorLeftSafeArea());\n',
        encoding="ascii",
    )
    (cfg_dir / "gp_probe.cfg").write_text(
        'hideconsole\n'
        'bind F9 "getpos; script_execute gp_probe"\n'
        'bind F10 "soundinfo"\n',
        encoding="ascii",
    )

    console_log = SCRATCH / "left4dead2/console.log"
    console_log.unlink(missing_ok=True)

    xvfb = subprocess.Popen(
        ["Xvfb", DISPLAY, "-screen", "0", "640x480x24", "-fbdir", str(FBDIR), "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.0)

    env = os.environ.copy()
    env.update(
        {
            "DISPLAY": DISPLAY,
            "LC_ALL": "en_US.UTF-8",
            "LANG": "en_US.UTF-8",
            "LD_LIBRARY_PATH": str(SCRATCH / "bin"),
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "SDL_AUDIODRIVER": "dummy",
        }
    )

    stdout_log = OUTDIR / "hl2_stdout.log"
    f_out = open(stdout_log, "wb")
    proc = subprocess.Popen(
        [
            "./hl2_linux",
            "-game", "left4dead2",
            "-novid",
            "-window", "-w", "640", "-h", "480",
            "-insecure",
            "-console",
            "-condebug",
            "+exec", "gp_probe",
            "+map", MAP,
        ],
        cwd=str(SCRATCH),
        env=env,
        stdout=f_out,
        stderr=subprocess.STDOUT,
    )

    t0 = time.time()
    try:
        print(f"[gp] Launched hl2_linux (pid={proc.pid}) on {DISPLAY} with +map {MAP} and SDL_AUDIODRIVER=dummy")
        ok = wait_for_console_marker(console_log, "Survivor unpaused the game", 130.0)
        print(f"[gp] 'Survivor unpaused the game' reached={ok} at t={time.time()-t0:.1f}s")
        if not ok:
            return

        # Wait for the rooftop intro cutscene to complete under software llvmpipe
        print("[gp] Waiting 65s for rooftop intro cutscene to finish...")
        time.sleep(65.0)

        wids = xdo(env, "search", "--onlyvisible", "--name", "Left 4 Dead 2").splitlines()
        print(f"[gp] Visible X11 windows matching 'Left 4 Dead 2': {wids}")
        if wids:
            wid = wids[0].strip()
            xdo(env, "windowactivate", "--sync", wid)
            xdo(env, "windowfocus", "--sync", wid)
            time.sleep(1.5)
        else:
            xdo(env, "mousemove", "320", "240")
            xdo(env, "click", "1")
            time.sleep(1.5)

        # 1. Baseline probe + soundinfo + frame
        print(f"[gp] Step 1: Baseline probe (t={time.time()-t0:.1f}s)")
        xdo(env, "key", "F9")
        time.sleep(2.0)
        xdo(env, "key", "F10")
        time.sleep(2.5)
        f1 = capture_xwd(OUTDIR / "gp_01_baseline.png")
        print(f"[gp]   frame1: nonblack={f1['nonblack_pct']}% unique={f1['unique_colors']}")

        # 2. Mouse-look right (relative motion)
        print(f"[gp] Step 2: Injecting mouse-look right (t={time.time()-t0:.1f}s)")
        for _ in range(12):
            xdo(env, "mousemove_relative", "--", "25", "0")
            time.sleep(0.35)
        time.sleep(2.0)
        xdo(env, "key", "F9")
        time.sleep(2.5)
        f2 = capture_xwd(OUTDIR / "gp_02_after_mouselook.png")
        print(f"[gp]   frame2: nonblack={f2['nonblack_pct']}% unique={f2['unique_colors']} diff_vs_f1={frame_diff_pct(f1['img'], f2['img'])}%")

        # 3. Keyboard movement (hold W for 8s)
        print(f"[gp] Step 3: Injecting keyboard movement W (t={time.time()-t0:.1f}s)")
        xdo(env, "keydown", "w")
        time.sleep(8.0)
        xdo(env, "keyup", "w")
        time.sleep(2.0)
        xdo(env, "key", "F9")
        time.sleep(2.5)
        f3 = capture_xwd(OUTDIR / "gp_03_after_move.png")
        print(f"[gp]   frame3: nonblack={f3['nonblack_pct']}% unique={f3['unique_colors']} diff_vs_f2={frame_diff_pct(f2['img'], f3['img'])}%")

        # 4. Mouse click primary fire (button 1)
        print(f"[gp] Step 4: Injecting primary fire click (t={time.time()-t0:.1f}s)")
        for _ in range(3):
            xdo(env, "mousedown", "1")
            time.sleep(0.8)
            xdo(env, "mouseup", "1")
            time.sleep(0.8)
        time.sleep(2.0)
        xdo(env, "key", "F9")
        time.sleep(2.0)
        xdo(env, "key", "F10")
        time.sleep(2.5)
        f4 = capture_xwd(OUTDIR / "gp_04_after_fire.png")
        print(f"[gp]   frame4: nonblack={f4['nonblack_pct']}% unique={f4['unique_colors']} diff_vs_f3={frame_diff_pct(f3['img'], f4['img'])}%")
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        xvfb.terminate()
        f_out.close()

    print("\n================ CONSOLE PROBE RESULTS ================")
    if console_log.exists():
        txt = console_log.read_text(encoding="latin-1", errors="ignore")
        for line in txt.splitlines():
            if any(k in line for k in ("GP_PROBE", "setpos ", "Sound", "SDL", "ALSA", "channels", "rate", "AN ERROR", "Survivor unpaused", "Anniversary")):
                print(" ", line)
    print("\n================ STDOUT AUDIO/SDL LINES ================")
    stxt = stdout_log.read_text(encoding="latin-1", errors="ignore")
    for line in stxt.splitlines():
        if any(k in line for k in ("SDL", "ALSA", "sound", "Sound", "audio", "Audio", "Joystick", "joystick")):
            print(" ", line)


if __name__ == "__main__":
    main()
