#!/usr/bin/env python3
"""
Windows zero-retail campaign finale progression harness (c2m5_concert & c1m4_atrium).

Mirrors replacements/linux/validate_finale_progression_linux.py on the zero-retail
Windows scratch runtime (%TEMP%\\l4d2-win-scratch-rt), plus live 32-bit Toolhelp
zero-retail module audits while finale state is active:
  - c2m5_concert (Dark Carnival Concert Finale, type=2 FINALE_CUSTOM_SCRIPTED):
      Step 1 (F6): sv_cheats 1, god 1, display_game_events 1
      Step 2 (F7): setpos -1912 3300 -120, warp_all_survivors_here,
                   stage_lights_button Press, stage_escape_button Enable + ForceFinaleStart
      Step 3 (F8): query Director VScript state + stage_escape_button AdvanceFinaleState
      Step 4 (F9): query post-advance state + FinaleEscapeStarted +
                   FinaleEscapeVehicleReadyForSurvivors + live Toolhelp audit
  - c1m4_atrium (Dead Center Atrium Scavenge Finale, type=4 FINALE_SCAVENGE):
      Step 1 (F6): sv_cheats 1, god 1, display_game_events 1
      Step 2 (F7): button_elev_3rdfloor Press, setpos -4451 -3150 40,
                   warp_all_survivors_here, trigger_finale Enable + ForceFinaleStart
      Step 3 (F8): query GetScavengeItemsGoal/Remaining + Director state +
                   @director runscriptcode "DirectorScript.MapScript.LocalScript.GasCanPoured()"
      Step 4 (F9): query post-pour state + FinaleEscapeStarted + FinaleWon +
                   live Toolhelp audit

Distinction:
  - Uses sv_cheats 1 + god 1 + setpos + warp_all_survivors_here + ent_fire for
    cheat-assisted positioning and trigger dispatch.
  - All resulting CFinaleTrigger state machines, entity I/O chains, Director/
    Scavenge VScript callbacks, and fired game events execute real production code.
"""
import ctypes
from ctypes import wintypes
import json
import os
import re
import subprocess
import time
from pathlib import Path

SCRATCH_RT = Path(os.environ.get("SCRATCH_RT", os.path.expandvars(r"%TEMP%\l4d2-win-scratch-rt")))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", os.path.expandvars(r"%TEMP%\l4d2-win-finale")))
LOG_DIR = WORK_ROOT / "logs"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

ALLOWED_GAME_BINS = {
    "left4dead2.exe", "launcher.dll", "tier0.dll", "vstdlib.dll", "steam_api.dll",
    "filesystem_stdio.dll", "engine.dll", "inputsystem.dll", "materialsystem.dll",
    "datacache.dll", "studiorender.dll", "vphysics.dll", "vguimatsurface.dll",
    "vgui2.dll", "shaderapidx9.dll", "shaderapiempty.dll", "stdshader_dx9.dll",
    "stdshader_dbg.dll", "soundemittersystem.dll", "scenefilecache.dll", "localize.dll",
    "gameui.dll", "vscript.dll", "matchmaking.dll", "valve_avi.dll", "unicode.dll",
    "vaudio_miles.dll", "vaudio_speex.dll", "server.dll", "client.dll",
    "rdynamic.dll", "video_services.dll",
}
RETAIL_FORBIDDEN = {
    "mss32.dll", "mssmp3.asi", "mssvoice.asi", "mssdolby.flt", "mssds3d.flt",
    "mssdsp.flt", "msseax.flt", "msssrs.flt",
    "chromehtml.dll", "libcef.dll", "icudt.dll", "icudt42.dll",
    "binkw32.dll", "steamclient.dll", "tier0_s.dll", "vstdlib_s.dll",
}

TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

VK_F6, VK_F7, VK_F8, VK_F9 = 0x75, 0x76, 0x77, 0x78


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * 256),
        ("szExePath", wintypes.WCHAR * 260),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


def audit_modules_win32(pid: int) -> dict:
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap in (0, -1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return {"total": 0, "game": 0, "retail": ["snapshot_failed"]}
    mods = []
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        if k32.Module32FirstW(snap, ctypes.byref(me)):
            while True:
                mods.append((me.szModule.lower(), me.szExePath))
                if not k32.Module32NextW(snap, ctypes.byref(me)):
                    break
    finally:
        k32.CloseHandle(snap)

    rt_prefix = str(SCRATCH_RT).lower()
    game_mods = []
    retail_hits = []
    for name, path in mods:
        pl = path.lower()
        if name in RETAIL_FORBIDDEN:
            retail_hits.append(path)
        elif pl.startswith(rt_prefix):
            game_mods.append(name)
            if name not in ALLOWED_GAME_BINS:
                retail_hits.append(path)
    return {"total": len(mods), "game": len(game_mods), "retail": retail_hits}


def find_hwnd_for_pid(pid: int) -> int:
    user32 = ctypes.windll.user32
    found = [0]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        wpid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid:
            found[0] = hwnd
            return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0]


def send_vk(vk: int) -> None:
    user32 = ctypes.windll.user32
    scan = user32.MapVirtualKeyW(vk, 0)
    down = INPUT(type=INPUT_KEYBOARD)
    down.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=KEYEVENTF_SCANCODE, time=0, dwExtraInfo=None)
    up = INPUT(type=INPUT_KEYBOARD)
    up.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
    user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(0.12)
    user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))


def run_finale_test(tag: str, map_name: str, cfg_files: dict[str, str], steps: list[tuple[int, str, float]]) -> dict:
    cfg_dir = SCRATCH_RT / "left4dead2" / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    for fname, body in cfg_files.items():
        (cfg_dir / fname).write_text(body, encoding="utf-8")

    con_log = SCRATCH_RT / "left4dead2" / "console.log"
    if con_log.exists():
        try:
            con_log.unlink()
        except OSError:
            pass

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["L4D2_STEAM_ID"] = "76561198000000201"
    env["L4D2_PLAYER_NAME"] = f"WinFinale{tag}"

    cmd = [
        str(SCRATCH_RT / "left4dead2.exe"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-insecure", "-multirun",
        "+mat_queue_mode", "0",
        "+exec", "finale_probe",
        "+map", map_name,
    ]
    t0 = time.time()
    boot_ok = False
    crashed = False
    exit_code = None
    audit = {"total": 0, "game": 0, "retail": []}

    proc = subprocess.Popen(cmd, cwd=str(SCRATCH_RT), env=env)
    try:
        while time.time() - t0 < 90.0:
            if proc.poll() is not None:
                crashed = True
                exit_code = proc.returncode
                break
            if con_log.exists():
                if "Redownloading all lightmaps" in con_log.read_text(errors="ignore"):
                    boot_ok = True
                    break
            time.sleep(1.0)

        if boot_ok and proc.poll() is None:
            time.sleep(6.0)
            hwnd = find_hwnd_for_pid(proc.pid)
            if hwnd:
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                time.sleep(0.5)
                # Tap Enter to dismiss any initial pause/load state before F6
                send_vk(0x0D)
                time.sleep(1.5)
            for vk, label, wait_s in steps:
                if proc.poll() is not None:
                    crashed = True
                    exit_code = proc.returncode
                    break
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                print(f"[{tag}] Sending {label} (wait {wait_s}s)...", flush=True)
                send_vk(vk)
                time.sleep(wait_s)

            if proc.poll() is None:
                audit = audit_modules_win32(proc.pid)
            else:
                crashed = True
                exit_code = proc.returncode
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        time.sleep(1.0)

    con_text = con_log.read_text(errors="ignore") if con_log.exists() else ""
    (LOG_DIR / f"{tag}.console.log").write_text(con_text, encoding="utf-8", errors="ignore")

    lines = con_text.splitlines()
    vscript_errs = []
    for i, ln in enumerate(lines):
        if VSCRIPT_ERR_RE.search(ln):
            ctx = ln.strip()
            if "AN ERROR HAS OCCURED" in ln and i + 1 < len(lines):
                ctx += " | " + lines[i + 1].strip()
            vscript_errs.append(ctx)

    snd_errs = [ln.strip() for ln in lines if "Failed to load sound" in ln]
    vscript_runs = [ln.strip() for ln in lines if "VSCRIPT: Running" in ln]
    key_events = [
        ln.strip() for ln in lines
        if any(k in ln for k in (
            "player_left_checkpoint", "player_left_start_area", "finale_start",
            "finale_radio_start", "finale_vehicle_incoming", "finale_vehicle_ready",
            "finale_win", "tank_spawn", "create_panic_event",
            "explain_scavenge_goal", "FINALE_PROBE",
        ))
    ]

    result = {
        "tag": tag,
        "map": map_name,
        "boot_ok": boot_ok,
        "crashed": crashed,
        "exit_code": exit_code,
        "vscript_runs": vscript_runs,
        "vscript_err_count": len(vscript_errs),
        "vscript_errors": vscript_errs[:15],
        "missing_sound_count": len(snd_errs),
        "key_events": key_events,
        "toolhelp_total": audit["total"],
        "toolhelp_game": audit["game"],
        "toolhelp_retail": audit["retail"],
    }
    print(f"\n=== {tag} ({map_name}) SUMMARY ===", flush=True)
    print(
        f"  boot_ok={boot_ok} crashed={crashed} vscript_err={len(vscript_errs)} "
        f"snd_err={len(snd_errs)} mods={audit['total']}(game={audit['game']},retail={len(audit['retail'])})",
        flush=True,
    )
    print(f"  vscript_runs={vscript_runs}", flush=True)
    print(f"  key_events ({len(key_events)}):", flush=True)
    for ev in key_events[:35]:
        print(f"    {ev}", flush=True)
    if vscript_errs:
        print(f"  VSCRIPT ERRORS ({len(vscript_errs)}):", flush=True)
        for e in vscript_errs[:10]:
            print(f"    {e}", flush=True)
    if audit["retail"]:
        print(f"  RETAIL_HITS: {audit['retail']}", flush=True)
    return result


def main() -> None:
    bind_cfg = (
        'bind "F6" "exec step1"\n'
        'bind "F7" "exec step2"\n'
        'bind "F8" "exec step3"\n'
        'bind "F9" "exec step4"\n'
    )

    c2m5_cfgs = {
        "finale_probe.cfg": bind_cfg,
        "step1.cfg": (
            "sv_cheats 1\n"
            "god 1\n"
            "display_game_events 1\n"
            "echo FINALE_PROBE_STEP1_CHEATS_ON\n"
        ),
        "step2.cfg": (
            "setpos -1912 3300 -120\n"
            "warp_all_survivors_here\n"
            "ent_fire stage_lights_button Press\n"
            "ent_fire stage_escape_button Enable\n"
            "ent_fire stage_escape_button ForceFinaleStart\n"
            "echo FINALE_PROBE_STEP2_FINALE_START\n"
        ),
        "step3.cfg": (
            'script printl("FINALE_PROBE_BEFORE_ADV common=" + Director.GetCommonInfectedCount() + " tank=" + Director.IsTankInPlay() + " left_safe=" + Director.HasAnySurvivorLeftSafeArea())\n'
            "ent_fire stage_escape_button AdvanceFinaleState\n"
            "echo FINALE_PROBE_STEP3_ADVANCE_STAGE\n"
        ),
        "step4.cfg": (
            'script printl("FINALE_PROBE_AFTER_ADV common=" + Director.GetCommonInfectedCount() + " tank=" + Director.IsTankInPlay())\n'
            "ent_fire stage_escape_button FinaleEscapeStarted\n"
            "ent_fire stage_escape_button FinaleEscapeVehicleReadyForSurvivors\n"
            "echo FINALE_PROBE_STEP4_ESCAPE_READY\n"
        ),
    }

    c1m4_cfgs = {
        "finale_probe.cfg": bind_cfg,
        "step1.cfg": (
            "sv_cheats 1\n"
            "god 1\n"
            "display_game_events 1\n"
            "echo FINALE_PROBE_STEP1_CHEATS_ON\n"
        ),
        "step2.cfg": (
            "ent_fire button_elev_3rdfloor Press\n"
            "setpos -4451 -3150 40\n"
            "warp_all_survivors_here\n"
            "ent_fire trigger_finale Enable\n"
            "ent_fire trigger_finale ForceFinaleStart\n"
            "echo FINALE_PROBE_STEP2_SCAVENGE_START\n"
        ),
        "step3.cfg": (
            'script printl("FINALE_PROBE_SCAV_BEFORE goal=" + GetScavengeItemsGoal() + " rem=" + GetScavengeItemsRemaining() + " common=" + Director.GetCommonInfectedCount() + " left_safe=" + Director.HasAnySurvivorLeftSafeArea())\n'
            'ent_fire @director runscriptcode "DirectorScript.MapScript.LocalScript.GasCanPoured()"\n'
            "echo FINALE_PROBE_STEP3_GASCAN_POURED\n"
        ),
        "step4.cfg": (
            'script printl("FINALE_PROBE_SCAV_AFTER goal=" + GetScavengeItemsGoal() + " rem=" + GetScavengeItemsRemaining() + " common=" + Director.GetCommonInfectedCount())\n'
            "ent_fire trigger_finale FinaleEscapeStarted\n"
            "ent_fire trigger_finale FinaleWon\n"
            "echo FINALE_PROBE_STEP4_ESCAPE_WON\n"
        ),
    }

    steps = [(VK_F6, "F6", 4.0), (VK_F7, "F7", 10.0), (VK_F8, "F8", 8.0), (VK_F9, "F9", 5.0)]
    r1 = run_finale_test("c2m5_concert", "c2m5_concert", c2m5_cfgs, steps)
    r2 = run_finale_test("c1m4_atrium", "c1m4_atrium", c1m4_cfgs, steps)

    out_json = WORK_ROOT / "finale_results.json"
    out_json.write_text(json.dumps([r1, r2], indent=2), encoding="utf-8")
    print(f"\n[win-finale] Saved results to {out_json}", flush=True)


if __name__ == "__main__":
    main()
