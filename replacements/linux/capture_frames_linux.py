#!/usr/bin/env python3
"""Capture rendered Xvfb framebuffer frames from the Linux L4D2 20-binary stack.

Uses Xvfb -fbdir (XWD v7 memory-mapped framebuffer) + Pillow so no extra X11
screenshot utilities are required. Saves PNGs to OUT_DIR (outside the git repo)
and prints per-frame pixel statistics + console.log progression.
"""

import os
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image, ImageStat


def read_xwd_to_rgb(xwd_path: Path) -> Image.Image:
    data = xwd_path.read_bytes()
    header_size, file_version = struct.unpack(">II", data[:8])
    if file_version != 7:
        raise RuntimeError(f"Unsupported XWD version {file_version}")
    fields = struct.unpack(">25I", data[:100])
    width = fields[4]
    height = fields[5]
    byte_order = fields[7]  # 0 = LSBFirst, 1 = MSBFirst
    bpp = fields[11]
    bpl = fields[12]
    ncolors = fields[19]
    pixel_offset = header_size + ncolors * 12

    if bpp == 32:
        raw = data[pixel_offset : pixel_offset + height * bpl]
        mode = "BGRX" if byte_order == 0 else "XRGB"
        return Image.frombytes("RGB", (width, height), raw, "raw", mode, bpl, 1)
    if bpp == 24:
        raw = data[pixel_offset : pixel_offset + height * bpl]
        mode = "BGR" if byte_order == 0 else "RGB"
        return Image.frombytes("RGB", (width, height), raw, "raw", mode, bpl, 1)
    raise RuntimeError(f"Unsupported XWD bpp={bpp}")


def frame_stats(img: Image.Image, prev_img: Image.Image | None) -> dict:
    stat = ImageStat.Stat(img)
    pixels = list(img.getdata())
    total = len(pixels)
    nonblack = sum(1 for (r, g, b) in pixels if (r | g | b) != 0)
    uniq = len(set(pixels))
    diff_pct = 0.0
    if prev_img is not None:
        prev_px = list(prev_img.getdata())
        changed = sum(1 for a, b in zip(pixels, prev_px) if a != b)
        diff_pct = 100.0 * changed / total
    return {
        "mean_rgb": tuple(round(x, 1) for x in stat.mean),
        "std_rgb": tuple(round(x, 1) for x in stat.stddev),
        "nonblack_pct": round(100.0 * nonblack / total, 2),
        "unique_colors": uniq,
        "diff_from_prev_pct": round(diff_pct, 2),
    }


def main() -> int:
    scratch = Path(os.environ.get("SCRATCH", "/var/tmp/l4d2-linux-stack18"))
    out_dir = Path(os.environ.get("OUT_DIR", "/var/tmp/l4d2-linux-frames"))
    fb_dir = Path(os.environ.get("FB_DIR", "/var/tmp/l4d2-linux-fb"))
    display = os.environ.get("XVFB_DISPLAY", ":97")
    timestamps = [int(x) for x in os.environ.get("CAPTURE_TIMES", "15,40,65,85,105,120").split(",")]
    extra_args = os.environ.get("EXTRA_ARGS", "+map c1m1_hotel").split()

    out_dir.mkdir(parents=True, exist_ok=True)
    fb_dir.mkdir(parents=True, exist_ok=True)
    console_log = scratch / "left4dead2" / "console.log"
    if console_log.exists():
        console_log.unlink()

    subprocess.run(["pkill", "-9", "hl2_linux"], stderr=subprocess.DEVNULL)
    for lock in Path("/tmp").glob("source_engine_*.lock"):
        try:
            lock.unlink()
        except OSError:
            pass

    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "640x480x24", "-fbdir", str(fb_dir), "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    env = os.environ.copy()
    env.update(
        {
            "DISPLAY": display,
            "LC_ALL": "en_US.UTF-8",
            "LANG": "en_US.UTF-8",
            "LD_LIBRARY_PATH": str(scratch / "bin"),
            "LIBGL_ALWAYS_SOFTWARE": "1",
        }
    )

    cmd = [
        str(scratch / "hl2_linux"),
        "-game",
        "left4dead2",
        "-novid",
        "-window",
        "-w",
        "640",
        "-h",
        "480",
        "-nosound",
        "-insecure",
        "-console",
        "-condebug",
        *extra_args,
    ]
    log_path = out_dir / "hl2_stdout.log"
    log_f = log_path.open("wb")
    proc = subprocess.Popen(cmd, cwd=str(scratch), env=env, stdout=log_f, stderr=subprocess.STDOUT)

    t0 = time.monotonic()
    prev_img = None
    xwd_path = fb_dir / "Xvfb_screen0"

    try:
        for target_t in timestamps:
            wait = target_t - (time.monotonic() - t0)
            if wait > 0:
                time.sleep(wait)
            alive = proc.poll() is None
            con_lines = len(console_log.read_text(errors="replace").splitlines()) if console_log.exists() else 0
            last_con = ""
            if console_log.exists():
                lines = [ln.strip() for ln in console_log.read_text(errors="replace").splitlines() if ln.strip()]
                if lines:
                    last_con = lines[-1][:100]
            if xwd_path.exists():
                img = read_xwd_to_rgb(xwd_path)
                png_path = out_dir / f"frame_t{target_t:03d}s.png"
                img.save(png_path)
                st = frame_stats(img, prev_img)
                prev_img = img
                print(
                    f"t={target_t:3d}s alive={alive} con_lines={con_lines:4d} "
                    f"nonblack={st['nonblack_pct']:6.2f}% uniq={st['unique_colors']:6d} "
                    f"mean={st['mean_rgb']} std={st['std_rgb']} diff={st['diff_from_prev_pct']:6.2f}% "
                    f"png={png_path} | last_con={last_con}",
                    flush=True,
                )
            else:
                print(f"t={target_t:3d}s alive={alive} NO_XWD", flush=True)
            if not alive:
                print(f"Process exited early with code {proc.returncode}", flush=True)
                break
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGKILL)
            proc.wait()
        xvfb.terminate()
        xvfb.wait()
        log_f.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
