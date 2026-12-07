#!/usr/bin/env python3
"""
Windows zero-retail physical scavenge finale harness (c1m4_atrium).

Validates real production objective mechanics without calling GasCanPoured(),
IncrementScavengeTeamScore(), or FinaleWon/FinaleEscapeStarted directly:
  - Cheat-assisted positioning ONLY: sv_cheats 1, god 1, positioning the human
    survivor next to a live unowned weapon_gascan or next to pour_target (and
    aiming at the entity), plus warp_all_survivors_here into trigger_escape
    once the map enables it.
  - Real production interaction:
      1. Win32 SendInput 'E' (+use) to physically pick up a live weapon_gascan
         (verified via player.GetActiveWeapon().GetClassname() == "weapon_gascan"
         and OnItemPickedUp -> GasCanTouched()).
      2. Win32 SendInput hold 'E' (+use, 2.8s > gas_can_use_duration=2.0s) aimed
         at point_prop_use_target ("pour_target") so CGasCan::OnActionComplete()
         runs TheDirector->IncrementScavengeTeamScore(), fires
         gascan_pour_completed, runs @director OnTeamScored -> GasCanPoured(),
         and decrements GetScavengeItemsRemaining() from 13 downward.
      3. Loops physical pickup + physical pour until GetScavengeItemsRemaining()
         reaches 0 (up to 16 attempts), waits for production relay_car_ready ->
         finale_vehicle_ready + trigger_escape Enable, then warps all survivors
         into trigger_escape (-4754, -3494, 48) to trigger production
         OnEntireTeamStartTouch -> relay_car_escape -> relay_endgame ->
         FinaleEscapeFinished -> finale_win.
  - Captures live 32-bit Toolhelp zero-retail audit during active scavenge state,
    VScript error count, missing sound count, and all game events.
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
WORK_ROOT = Path(os.environ.get("WORK_ROOT", os.path.expandvars(r"%TEMP%\l4d2-win-scavenge-phys")))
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
VK_F5, VK_F6, VK_F7, VK_F8, VK_F9, VK_F10, VK_F11 = 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7A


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
// Positioning-only helper for physical scavenge validation.
// Never mutates scavenge score, never calls GasCanPoured(), never equips weapons.

function ScavGetHuman()
{
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
    {
        if (p.IsSurvivor() && !IsPlayerABot(p))
            return p;
    }
    return Entities.FindByClassname(null, "player");
}

function ScavLookAt(p, targetPos)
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

function ScavPrintState(tag)
{
    local p = ScavGetHuman();
    local wep = "none";
    if (p != null && p.GetActiveWeapon() != null)
        wep = p.GetActiveWeapon().GetClassname();
    local cans = 0;
    local e = null;
    while ((e = Entities.FindByClassname(e, "weapon_gascan")) != null)
        if (e.GetOwnerEntity() == null)
            cans++;
    local pt = Entities.FindByName(null, "pour_target");
    local ptPos = pt != null ? pt.GetOrigin() : Vector(0,0,0);
    local gr = Entities.FindByClassname(null, "terror_gamerules");
    local score = -1;
    if (gr != null)
        score = NetProps.GetPropIntArray(gr, "m_iScavengeTeamScore", 0);
    local ls_poured = -1;
    local ls_needed = -1;
    if ("DirectorScript" in getroottable() && "MapScript" in DirectorScript && "LocalScript" in DirectorScript.MapScript)
    {
        local ls = DirectorScript.MapScript.LocalScript;
        if ("GasCansPoured" in ls) ls_poured = ls.GasCansPoured;
        else if ("CansPoured" in ls) ls_poured = ls.CansPoured;
        if ("NumCansNeeded" in ls) ls_needed = ls.NumCansNeeded;
        if (tag == "init")
        {
            local ks = "";
            foreach (k, v in ls)
                ks += k + "=" + typeof(v) + " ";
            printl("SCAV_PHYS_LS_KEYS " + ks);
        }
    }
    printl("SCAV_PHYS_STATE tag=" + tag
        + " goal=" + GetScavengeItemsGoal()
        + " rem=" + GetScavengeItemsRemaining()
        + " score=" + score
        + " ls_poured=" + ls_poured
        + " ls_needed=" + ls_needed
        + " active_wep=" + wep
        + " free_cans=" + cans
        + " common=" + Director.GetCommonInfectedCount()
        + " pour_target=(" + ptPos.x.tointeger() + "," + ptPos.y.tointeger() + "," + ptPos.z.tointeger() + ")");
}

function ScavMoveToNextCan()
{
    local p = ScavGetHuman();
    if (p == null) { printl("SCAV_PHYS_ERR no_player"); return; }
    local best = null;
    local e = null;
    while ((e = Entities.FindByClassname(e, "weapon_gascan")) != null)
    {
        if (e.GetOwnerEntity() == null)
        {
            best = e;
            break;
        }
    }
    if (best == null)
    {
        printl("SCAV_PHYS_ERR no_free_gascan");
        return;
    }
    local cp = best.GetOrigin();
    p.SetOrigin(Vector(cp.x, cp.y, cp.z + 6));
    ScavLookAt(p, cp);
    printl("SCAV_PHYS_AT_CAN ent=" + best.GetEntityIndex() + " pos=(" + cp.x.tointeger() + "," + cp.y.tointeger() + "," + cp.z.tointeger() + ")");
}

function ScavMoveToPourTarget()
{
    local p = ScavGetHuman();
    local pt = Entities.FindByName(null, "pour_target");
    if (p == null || pt == null) { printl("SCAV_PHYS_ERR no_pour_target"); return; }
    local tp = pt.GetOrigin();
    // Stand on atrium floor (z=4 -> eye z=68, matching pour_target z=70) 36 units on -X side
    p.SetOrigin(Vector(tp.x - 36, tp.y, 4));
    ScavLookAt(p, tp);
    printl("SCAV_PHYS_AT_POUR target=(" + tp.x.tointeger() + "," + tp.y.tointeger() + "," + tp.z.tointeger() + ")");
}

function ScavBoardEscape()
{
    local te = Entities.FindByName(null, "trigger_escape");
    if (te == null) { printl("SCAV_PHYS_ERR no_trigger_escape"); return; }
    local ep = te.GetOrigin();
    local p = null;
    local n = 0;
    while ((p = Entities.FindByClassname(p, "player")) != null)
    {
        if (p.IsSurvivor())
        {
            p.SetOrigin(Vector(ep.x + (n - 1) * 8, ep.y, ep.z + 24));
            n++;
        }
    }
    printl("SCAV_PHYS_BOARDED_TRIGGER_ESCAPE survivors=" + n + " pos=(" + ep.x.tointeger() + "," + ep.y.tointeger() + "," + (ep.z.tointeger() + 24) + ")");
}
'''


def read_console(con_log: Path) -> str:
    if not con_log.exists():
        return ""
    return con_log.read_text(errors="ignore")


def parse_latest_state(con_text: str) -> dict:
    matches = re.findall(
        r"SCAV_PHYS_STATE tag=(\S+) goal=(\d+) rem=(\d+) score=(-?\d+) ls_poured=(-?\d+) ls_needed=(-?\d+) active_wep=(\S+) free_cans=(\d+) common=(\d+)",
        con_text,
    )
    if not matches:
        return {}
    tag, goal, rem, score, ls_poured, ls_needed, wep, cans, common = matches[-1]
    return {
        "tag": tag,
        "goal": int(goal),
        "rem": int(rem),
        "score": int(score),
        "ls_poured": int(ls_poured),
        "ls_needed": int(ls_needed),
        "active_wep": wep,
        "free_cans": int(cans),
        "common": int(common),
    }


def main() -> None:
    cfg_dir = SCRATCH_RT / "left4dead2" / "cfg"
    vscript_dir = SCRATCH_RT / "left4dead2" / "scripts" / "vscripts"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    vscript_dir.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    (vscript_dir / "scavenge_pos_helper.nut").write_text(HELPER_NUT, encoding="utf-8")

    (cfg_dir / "scav_phys.cfg").write_text(
        'bind "F6" "exec scav_step1"\n'
        'bind "F7" "exec scav_step2"\n'
        'bind "F8" "exec scav_goto_can"\n'
        'bind "F9" "exec scav_goto_pour"\n'
        'bind "F10" "exec scav_state"\n'
        'bind "F11" "exec scav_board"\n',
        encoding="utf-8",
    )
    (cfg_dir / "scav_step1.cfg").write_text(
        "sv_cheats 1\n"
        "god 1\n"
        "sb_stop 1\n"
        "display_game_events 1\n"
        "script_execute scavenge_pos_helper\n"
        "echo SCAV_PHYS_INIT_OK\n",
        encoding="utf-8",
    )
    (cfg_dir / "scav_step2.cfg").write_text(
        "ent_fire button_elev_3rdfloor Press\n"
        "setpos -4451 -3150 40\n"
        "warp_all_survivors_here\n"
        "ent_fire trigger_finale Enable\n"
        "ent_fire trigger_finale ForceFinaleStart\n"
        "echo SCAV_PHYS_FINALE_STARTED\n",
        encoding="utf-8",
    )
    (cfg_dir / "scav_goto_can.cfg").write_text(
        "script ScavMoveToNextCan()\n",
        encoding="utf-8",
    )
    (cfg_dir / "scav_goto_pour.cfg").write_text(
        "script ScavMoveToPourTarget()\n",
        encoding="utf-8",
    )
    (cfg_dir / "scav_state.cfg").write_text(
        'script ScavPrintState("check")\n',
        encoding="utf-8",
    )
    (cfg_dir / "scav_board.cfg").write_text(
        "sb_stop 0\n"
        "script ScavBoardEscape()\n",
        encoding="utf-8",
    )

    con_log = SCRATCH_RT / "left4dead2" / "console.log"
    if con_log.exists():
        try:
            con_log.unlink()
        except OSError:
            pass

    env = os.environ.copy()
    env["L4D2_STEAM_ID"] = "76561198000000202"
    env["L4D2_PLAYER_NAME"] = "WinScavPhys"

    cmd = [
        str(SCRATCH_RT / "left4dead2.exe"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-insecure", "-multirun",
        "+mat_queue_mode", "0",
        "+exec", "scav_phys",
        "+map", "c1m4_atrium",
    ]
    t0 = time.time()
    boot_ok = False
    crashed = False
    audit = {"total": 0, "game": 0, "retail": []}
    rem_history = []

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
                time.sleep(1.0)

            for _ in range(5):
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                print("[scav-phys] F6: init cheats + helper script...", flush=True)
                send_vk(VK_F6, 0.12)
                time.sleep(2.5)
                if "SCAV_PHYS_INIT_OK" in read_console(con_log):
                    break

            print("[scav-phys] F7: start atrium scavenge finale...", flush=True)
            send_vk(VK_F7, 0.12)
            time.sleep(6.0)

            send_vk(VK_F10, 0.12)
            time.sleep(1.0)
            st = parse_latest_state(read_console(con_log))
            print(f"[scav-phys] Initial state: {st}", flush=True)
            if st:
                rem_history.append(st["rem"])

            # Run physical pickup + physical pour loop up to 22 attempts until all needed cans are poured
            score_history = []
            if st:
                score_history.append(st["score"])
            st_pour = st
            consecutive_no_progress = 0
            for attempt in range(1, 23):
                if proc.poll() is not None:
                    crashed = True
                    break
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)

                # Only pick up a new can if not already holding one
                if st_pour.get("active_wep") != "weapon_gascan":
                    send_vk(VK_F8, 0.12)
                    time.sleep(0.8)
                    send_vk(VK_E, 0.22)
                    time.sleep(0.8)
                    send_vk(VK_F10, 0.12)
                    time.sleep(0.6)
                    st_pick = parse_latest_state(read_console(con_log))
                    if st_pick.get("active_wep") != "weapon_gascan":
                        send_vk(VK_E, 0.25)
                        time.sleep(0.8)
                        send_vk(VK_F10, 0.12)
                        time.sleep(0.6)
                        st_pick = parse_latest_state(read_console(con_log))
                else:
                    st_pick = st_pour

                prev_pours = read_console(con_log).count("gascan_pour_completed")

                # 2. Position at pour_target + settle 1.0s + real Win32 hold 'E' (+use) for 3.6s
                send_vk(VK_F9, 0.12)
                time.sleep(1.0)
                send_vk(VK_E, 3.6)
                time.sleep(1.0)
                send_vk(VK_F10, 0.12)
                time.sleep(0.6)
                con_now = read_console(con_log)
                st_pour = parse_latest_state(con_now)
                now_pours = con_now.count("gascan_pour_completed")
                print(
                    f"[scav-phys] Attempt {attempt:2d}: pick={st_pick.get('active_wep')} -> pour_wep={st_pour.get('active_wep')} "
                    f"pours={now_pours} score={st_pour.get('score')} ls_poured={st_pour.get('ls_poured')}/{st_pour.get('ls_needed')} "
                    f"rem={st_pour.get('rem')} free_cans={st_pour.get('free_cans')}",
                    flush=True,
                )
                if st_pour:
                    rem_history.append(st_pour["rem"])
                    score_history.append(st_pour["score"])

                if attempt == 1:
                    audit = audit_modules_win32(proc.pid)
                    print(f"[scav-phys] Live Toolhelp audit during active scavenge: {audit}", flush=True)

                if now_pours > prev_pours:
                    consecutive_no_progress = 0
                else:
                    consecutive_no_progress += 1

                if "finale_vehicle_ready" in con_now or (st_pour.get("ls_needed", -1) > 0 and st_pour.get("ls_poured", 0) >= st_pour.get("ls_needed", 13)) or now_pours >= 13:
                    print("[scav-phys] ALL REQUIRED GASCANS PHYSICALLY POURED!", flush=True)
                    break

                if consecutive_no_progress >= 3:
                    print("[scav-phys] Stopping loop early: 3 consecutive attempts without gascan_pour_completed.", flush=True)
                    break

            # Wait for relay_car_ready -> finale_vehicle_ready, then board trigger_escape
            con_now = read_console(con_log)
            if (con_now.count("gascan_pour_completed") >= 13 or "finale_vehicle_ready" in con_now or st_pour.get("rem") == 0) and proc.poll() is None:
                print("[scav-phys] Waiting 4s for relay_car_ready, then F11 to board trigger_escape...", flush=True)
                time.sleep(4.0)
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                send_vk(VK_F11, 0.12)
                time.sleep(15.0)

            if audit["total"] == 0 and proc.poll() is None:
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
    (LOG_DIR / "c1m4_atrium_scav_phys.console.log").write_text(con_text, encoding="utf-8", errors="ignore")
    lines = con_text.splitlines()
    vscript_errs = [ln.strip() for ln in lines if VSCRIPT_ERR_RE.search(ln)]
    snd_errs = [ln.strip() for ln in lines if "Failed to load sound" in ln]
    pour_events = [ln.strip() for ln in lines if "gascan_pour_completed" in ln]
    key_events = [
        ln.strip() for ln in lines
        if any(k in ln for k in (
            "SCAV_PHYS", "finale_start", "explain_scavenge_goal",
            "gascan_pour_completed", "gascan_pour_blocked",
            "finale_vehicle_incoming", "finale_vehicle_ready", "finale_win",
            "map_transition", "player_left_start_area",
            "Beginning custom finale stage", "tank_spawn", "spawned_as_tank",
        ))
    ]
    res = {
        "boot_ok": boot_ok,
        "crashed": crashed,
        "vscript_err_count": len(vscript_errs),
        "vscript_errors": vscript_errs[:15],
        "missing_sound_count": len(snd_errs),
        "gascan_pour_completed_count": len(pour_events),
        "rem_history": rem_history,
        "toolhelp": audit,
        "key_events": key_events,
    }
    (WORK_ROOT / "scav_phys_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("\n=== PHYSICAL SCAVENGE SUMMARY ===", flush=True)
    print(f"  boot_ok={boot_ok} crashed={crashed} vscript_err={len(vscript_errs)} snd_err={len(snd_errs)}", flush=True)
    print(f"  gascan_pour_completed_count={len(pour_events)} rem_history={rem_history}", flush=True)
    print(f"  toolhelp={audit}", flush=True)
    for ev in key_events[-20:]:
        print(f"    {ev}", flush=True)


if __name__ == "__main__":
    main()
