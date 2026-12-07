#!/usr/bin/env python3
"""
Windows zero-retail production chapter-transition validation harness.

Tests two real campaign chapter transitions through production end-saferoom
checkpoint mechanics (never calling changelevel directly):
  1. Dead Center:   c1m1_hotel   -> c1m2_streets
  2. Dark Carnival: c2m1_highway -> c2m2_fairgrounds

Flow per chapter:
  - Cheat-assisted positioning ONLY: sv_cheats 1, god 1, place all 4 living
    survivors inside the end saferoom at info_landmark, then place the human
    survivor 44 units inside the saferoom facing the open end-saferoom
    prop_door_rotating_checkpoint door.
  - Real production gameplay interaction: Win32 SendInput 'E' (+use) physically
    closes the checkpoint door -> CPropDoorRotatingCheckpoint notifies
    InfoChangelevel::OnCheckpointDoorClosed() -> UpdateChangelevel() verifies
    all living survivors are inside -> locks door -> fires map_transition ->
    production engine->ChangeLevel(next_map, landmark) loads the next chapter.
  - Post-transition verification on the new chapter:
      * map_transition event fired + Host_NewGame / status confirms next map
      * human survivor + 3 bots coherent, active weapon & health recorded
      * mapspawn.nut + anv_mapfixes.nut + NextBot active on next chapter
      * 0 VScript errors, 0 missing sound errors, 0 crashes
      * live 32-bit Toolhelp zero-retail audit AFTER transition completes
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
WORK_ROOT = Path(os.environ.get("WORK_ROOT", os.path.expandvars(r"%TEMP%\l4d2-win-chaptrans")))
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

VK_RETURN = 0x0D
VK_E = 0x45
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


def send_vk(vk: int, hold_s: float = 0.12) -> None:
    user32 = ctypes.windll.user32
    scan = user32.MapVirtualKeyW(vk, 0)
    down = INPUT(type=INPUT_KEYBOARD)
    down.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=KEYEVENTF_SCANCODE, time=0, dwExtraInfo=None)
    up = INPUT(type=INPUT_KEYBOARD)
    up.u.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
    user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(hold_s)
    user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))


HELPER_NUT = r'''
// Positioning-only helper for production chapter-transition validation.
// Never invokes changelevel or closes doors programmatically.

function ChapGetHuman()
{
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
        if (p.IsSurvivor() && !IsPlayerABot(p))
            return p;
    return Entities.FindByClassname(null, "player");
}

function ChapLookAt(p, targetPos)
{
    local eye = p.EyePosition();
    local dx = targetPos.x - eye.x;
    local dy = targetPos.y - eye.y;
    local dz = targetPos.z - eye.z;
    local horiz = sqrt(dx * dx + dy * dy);
    local pitch = -atan2(dz, horiz) * 180.0 / 3.14159265;
    local yaw = atan2(dy, dx) * 180.0 / 3.14159265;
    SendToConsole("setang " + pitch + " " + yaw + " 0");
}

function ChapPrintState(tag)
{
    local p = ChapGetHuman();
    local wep = "none";
    local hp = -1;
    if (p != null)
    {
        hp = p.GetHealth();
        if (p.GetActiveWeapon() != null)
            wep = p.GetActiveWeapon().GetClassname();
    }
    local survs = 0;
    local e = null;
    while ((e = Entities.FindByClassname(e, "player")) != null)
        if (e.IsSurvivor())
            survs++;
    printl("CHAP_TRANS_STATE tag=" + tag
        + " map=" + Director.GetMapName()
        + " survivors=" + survs
        + " hp=" + hp
        + " active_wep=" + wep
        + " left_safe=" + Director.HasAnySurvivorLeftSafeArea());
}

function ChapEnterEndSaferoom(landmarkName)
{
    local lm = Entities.FindByName(null, landmarkName);
    if (lm == null) { printl("CHAP_TRANS_ERR no_landmark " + landmarkName); return; }
    local lpos = lm.GetOrigin();

    // Find the closest prop_door_rotating_checkpoint to the end-saferoom landmark
    local door = null;
    local bestDist = 1e9;
    local e = null;
    while ((e = Entities.FindByClassname(e, "prop_door_rotating_checkpoint")) != null)
    {
        local d = (e.GetOrigin() - lpos).Length();
        if (d < bestDist)
        {
            bestDist = d;
            door = e;
        }
    }
    if (door == null) { printl("CHAP_TRANS_ERR no_checkpoint_door"); return; }
    local dpos = door.GetOrigin();
    // Standard L4D2 checkpoint door hinge origin is ~52 units above saferoom floor
    local floorZ = dpos.z - 52.0;

    // Place all bots at landmark inside the end saferoom
    local human = ChapGetHuman();
    local p = null;
    local idx = 0;
    while ((p = Entities.FindByClassname(p, "player")) != null)
    {
        if (p.IsSurvivor() && p != human)
        {
            p.SetOrigin(Vector(lpos.x + (idx - 1) * 18, lpos.y, floorZ + 4));
            idx++;
        }
    }

    // Stand clear of the door swing arc inside the saferoom and aim at the open door leaf center
    local standPos = Vector(dpos.x + 56.0, dpos.y - 44.0, floorZ + 4);
    human.SetOrigin(standPos);
    SendToConsole("setpos " + standPos.x + " " + standPos.y + " " + standPos.z);
    local eye = Vector(standPos.x, standPos.y, standPos.z + 62.0);
    local tgt = Vector(dpos.x + 26.0, dpos.y, dpos.z);
    local dx = tgt.x - eye.x;
    local dy = tgt.y - eye.y;
    local dz = tgt.z - eye.z;
    local horiz = sqrt(dx * dx + dy * dy);
    local pitch = -atan2(dz, horiz) * 180.0 / 3.14159265;
    local yaw = atan2(dy, dx) * 180.0 / 3.14159265;
    SendToConsole("setang " + pitch + " " + yaw + " 0");
    local ds = NetProps.GetPropInt(door, "m_eDoorState");
    local ho = human.GetOrigin();
    local da = door.GetAngles();
    printl("CHAP_TRANS_AT_DOOR hinge=(" + dpos.x.tointeger() + "," + dpos.y.tointeger() + "," + dpos.z.tointeger()
        + ") door_ang=(" + da.x.tointeger() + "," + da.y.tointeger() + "," + da.z.tointeger()
        + ") human=(" + ho.x.tointeger() + "," + ho.y.tointeger() + "," + ho.z.tointeger()
        + ") door_state=" + ds);
}

function ChapAimDoorOffset(landmarkName, ox, oy)
{
    local lm = Entities.FindByName(null, landmarkName);
    local human = ChapGetHuman();
    if (lm == null || human == null) return;
    local lpos = lm.GetOrigin();
    local door = null;
    local bestDist = 1e9;
    local e = null;
    while ((e = Entities.FindByClassname(e, "prop_door_rotating_checkpoint")) != null)
    {
        local d = (e.GetOrigin() - lpos).Length();
        if (d < bestDist) { bestDist = d; door = e; }
    }
    if (door == null) return;
    local dpos = door.GetOrigin();
    ChapLookAt(human, Vector(dpos.x + ox, dpos.y + oy, dpos.z));
    printl("CHAP_TRANS_AIM off=(" + ox + "," + oy + ") door_state=" + NetProps.GetPropInt(door, "m_eDoorState"));
}
'''


def read_console(con_log: Path) -> str:
    if not con_log.exists():
        return ""
    return con_log.read_text(errors="ignore")


def run_transition_test(start_map: str, next_map: str, landmark: str) -> dict:
    cfg_dir = SCRATCH_RT / "left4dead2" / "cfg"
    vscript_dir = SCRATCH_RT / "left4dead2" / "scripts" / "vscripts"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    vscript_dir.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    (vscript_dir / "chap_trans_helper.nut").write_text(HELPER_NUT, encoding="utf-8")
    (cfg_dir / "chap_probe.cfg").write_text(
        'bind "F6" "exec chap_step1"\n'
        'bind "F7" "exec chap_step2"\n'
        'bind "F8" "exec chap_aim_left"\n'
        'bind "F10" "exec chap_aim_right"\n'
        'bind "F9" "exec chap_post"\n',
        encoding="utf-8",
    )
    (cfg_dir / "chap_step1.cfg").write_text(
        "sv_cheats 1\n"
        "god 1\n"
        "sb_stop 1\n"
        "display_game_events 1\n"
        "script_execute chap_trans_helper\n"
        'script ChapPrintState("pre_move")\n'
        "echo CHAP_TRANS_INIT_OK\n",
        encoding="utf-8",
    )
    (cfg_dir / "chap_step2.cfg").write_text(
        f'script ChapEnterEndSaferoom("{landmark}")\n'
        'script ChapPrintState("in_saferoom")\n',
        encoding="utf-8",
    )
    (cfg_dir / "chap_aim_left.cfg").write_text(
        f'script ChapAimDoorOffset("{landmark}", 0.0, -26.0)\n',
        encoding="utf-8",
    )
    (cfg_dir / "chap_aim_right.cfg").write_text(
        f'script ChapAimDoorOffset("{landmark}", 0.0, 26.0)\n',
        encoding="utf-8",
    )
    (cfg_dir / "chap_post.cfg").write_text(
        "sv_cheats 1\n"
        "script_execute chap_trans_helper\n"
        'script ChapPrintState("post_transition")\n'
        "status\n"
        "echo CHAP_TRANS_POST_OK\n",
        encoding="utf-8",
    )

    con_log = SCRATCH_RT / "left4dead2" / "console.log"
    if con_log.exists():
        try:
            con_log.unlink()
        except OSError:
            pass

    env = os.environ.copy()
    env["L4D2_STEAM_ID"] = "76561198000000203"
    env["L4D2_PLAYER_NAME"] = "WinChapTrans"

    cmd = [
        str(SCRATCH_RT / "left4dead2.exe"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-insecure", "-multirun",
        "+mat_queue_mode", "0",
        "+exec", "chap_probe",
        "+map", start_map,
    ]
    t0 = time.time()
    boot_ok = False
    transition_ok = False
    crashed = False
    audit = {"total": 0, "game": 0, "retail": []}

    proc = subprocess.Popen(cmd, cwd=str(SCRATCH_RT), env=env)
    try:
        while time.time() - t0 < 90.0:
            if proc.poll() is not None:
                crashed = True
                break
            if "Redownloading all lightmaps" in read_console(con_log):
                boot_ok = True
                break
            time.sleep(1.0)

        if boot_ok and proc.poll() is None:
            time.sleep(5.0)
            hwnd = find_hwnd_for_pid(proc.pid)
            if hwnd:
                ctypes.windll.user32.SetForegroundWindow(hwnd)
                time.sleep(0.5)
                send_vk(VK_RETURN, 0.1)
                # Wait for campaign chapter-1 intro cutscene camera to release player movement/input
                time.sleep(13.0)

            for _ in range(5):
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                print(f"[{start_map}] F6: init cheats + helper...", flush=True)
                send_vk(VK_F6, 0.12)
                time.sleep(2.0)
                if "CHAP_TRANS_INIT_OK" in read_console(con_log):
                    break

            print(f"[{start_map}] F7: move all 4 survivors into end saferoom ({landmark})...", flush=True)
            send_vk(VK_F7, 0.12)
            time.sleep(2.5)

            # Real Win32 'E' (+use) to physically close the end-saferoom checkpoint door
            print(f"[{start_map}] Sending real 'E' (+use) at center aim...", flush=True)
            send_vk(VK_E, 0.25)
            time.sleep(2.5)

            if "map_transition" not in read_console(con_log) and "door_close" not in read_console(con_log):
                print(f"[{start_map}] Sweeping aim -32 deg (F8) + real 'E' (+use)...", flush=True)
                send_vk(VK_F8, 0.12)
                time.sleep(0.8)
                send_vk(VK_E, 0.25)
                time.sleep(2.5)

            if "map_transition" not in read_console(con_log) and "door_close" not in read_console(con_log):
                print(f"[{start_map}] Sweeping aim +32 deg (F10) + real 'E' (+use)...", flush=True)
                send_vk(0x79, 0.12)  # VK_F10
                time.sleep(0.8)
                send_vk(VK_E, 0.25)
                time.sleep(2.5)

            # Wait up to 45s for production map_transition -> next_map load
            t_wait = time.time()
            while time.time() - t_wait < 45.0:
                if proc.poll() is not None:
                    crashed = True
                    break
                con_now = read_console(con_log)
                if f"Map: {next_map}" in con_now or f"Host_NewGame on map {next_map}" in con_now or f"---- Host_Changelevel ----" in con_now and next_map in con_now:
                    # Wait for next map to finish loading lightmaps
                    if con_now.count("Redownloading all lightmaps") >= 2:
                        transition_ok = True
                        break
                time.sleep(1.0)

            if transition_ok and proc.poll() is None:
                print(f"[{start_map}->{next_map}] Next chapter loaded! Running F9 post-transition probe + Toolhelp audit...", flush=True)
                time.sleep(4.0)
                hwnd = find_hwnd_for_pid(proc.pid)
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                send_vk(VK_F9, 0.12)
                time.sleep(3.0)
                audit = audit_modules_win32(proc.pid)
            elif proc.poll() is None:
                audit = audit_modules_win32(proc.pid)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        time.sleep(1.0)

    con_text = read_console(con_log)
    (LOG_DIR / f"{start_map}_to_{next_map}.console.log").write_text(con_text, encoding="utf-8", errors="ignore")
    lines = con_text.splitlines()
    vscript_errs = [ln.strip() for ln in lines if VSCRIPT_ERR_RE.search(ln)]
    snd_errs = [ln.strip() for ln in lines if "Failed to load sound" in ln]
    vscript_runs = [ln.strip() for ln in lines if "VSCRIPT: Running" in ln]
    key_events = [
        ln.strip() for ln in lines
        if any(k in ln for k in (
            "CHAP_TRANS", "map_transition", "door_close", "player_entered_checkpoint",
            "Host_Changelevel", "Host_NewGame", f"Map: {start_map}", f"Map: {next_map}",
            "NextBot tickrate", "map     :", "WinChapTrans",
        ))
    ]
    res = {
        "start_map": start_map,
        "next_map": next_map,
        "boot_ok": boot_ok,
        "transition_ok": transition_ok,
        "crashed": crashed,
        "vscript_err_count": len(vscript_errs),
        "vscript_errors": vscript_errs[:15],
        "missing_sound_count": len(snd_errs),
        "vscript_runs": vscript_runs,
        "toolhelp": audit,
        "key_events": key_events,
    }
    print(f"\n=== {start_map} -> {next_map} SUMMARY ===", flush=True)
    print(
        f"  boot_ok={boot_ok} transition_ok={transition_ok} crashed={crashed} "
        f"vscript_err={len(vscript_errs)} snd_err={len(snd_errs)} toolhelp={audit}",
        flush=True,
    )
    print(f"  vscript_runs={vscript_runs}", flush=True)
    for ev in key_events:
        print(f"    {ev}", flush=True)
    return res


def main() -> None:
    results = [
        run_transition_test("c1m1_hotel", "c1m2_streets", "c1m1_c1m2_landmark"),
        run_transition_test("c2m1_highway", "c2m2_fairgrounds", "c2m1_c2m2_landmark"),
    ]
    out_json = WORK_ROOT / "chap_trans_results.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\n[win-chaptrans] Saved results to {out_json}", flush=True)


if __name__ == "__main__":
    main()
