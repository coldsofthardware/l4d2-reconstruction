#!/usr/bin/env python3
"""
Linux zero-retail physical scavenge finale harness (c1m4_atrium).

Ports replacements/windows/validate_scavenge_physical_windows.py to Linux
using Xvfb + xdotool (+use pickup and hold-+use pour on point_prop_use_target)
and live /proc/<pid>/maps zero-retail binary audit during active scavenge state:
  - Cheat-assisted positioning ONLY: sv_cheats 1, god 1, sb_stop 1 during pours,
    positioning the human survivor next to a live unowned weapon_gascan or next
    to pour_target (aiming via setang), plus positioning all 4 survivors into
    trigger_escape once relay_car_ready enables it.
  - Real production gameplay interaction (zero direct GasCanPoured(),
    IncrementScavengeTeamScore(), or FinaleWon calls):
      1. xdotool keydown/keyup 'e' (+use) to physically pick up a live
         weapon_gascan (verified via active_wep == weapon_gascan and free_cans
         decrementing).
      2. xdotool keydown 'e' (held 5.0s to exceed gas_can_use_duration=2.0s
         under ~3 FPS software OpenGL) aimed at point_prop_use_target
         ("pour_target") so CGasCan::OnActionComplete() runs
         TheDirector->IncrementScavengeTeamScore(), fires gascan_pour_completed,
         and executes @director OnTeamScored -> GasCanPoured().
      3. Loops up to 20 attempts until all 13 cans are physically poured and
         production relay_car_ready fires finale_vehicle_ready, then places all
         4 survivors inside trigger_escape to trigger production
         OnEntireTeamStartTouch -> relay_car_escape -> relay_endgame ->
         FinaleEscapeFinished -> finale_win.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

BASE_RT = Path(os.environ.get("BASE_RT", "/var/tmp/l4d2-linux-stack18"))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", "/var/tmp/l4d2-linux-scavenge-phys"))
LOG_DIR = WORK_ROOT / "logs"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)

RETAIL_FORBIDDEN_SUBSTRS = (
    "depot_551", "l4d2-depot", "steamclient.so", "libcef.so", "chromehtml.so",
    "libmiles", "mss32", "bink", "tier0_s.so", "vstdlib_s.so",
)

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
    printl("SCAV_PHYS_STATE tag=" + tag
        + " goal=" + GetScavengeItemsGoal()
        + " rem=" + GetScavengeItemsRemaining()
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


def xdo(display: str, *args: str) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    subprocess.run(["xdotool", *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)


def hold_key(display: str, key: str, hold_s: float) -> None:
    xdo(display, "keydown", key)
    time.sleep(hold_s)
    xdo(display, "keyup", key)


def audit_proc_maps(pid: int, rt_root: Path) -> dict:
    maps_path = Path(f"/proc/{pid}/maps")
    if not maps_path.exists():
        return {"exec_maps": 0, "game_bins": 0, "retail": ["maps_missing"]}
    exec_paths = set()
    game_bins = set()
    retail = []
    rt_str = str(rt_root)
    for ln in maps_path.read_text(errors="ignore").splitlines():
        parts = ln.split()
        if len(parts) < 6:
            continue
        perms = parts[1]
        if "x" not in perms:
            continue
        path = parts[5]
        if not path.startswith("/"):
            continue
        exec_paths.add(path)
        pl = path.lower()
        if any(bad in pl for bad in RETAIL_FORBIDDEN_SUBSTRS):
            retail.append(path)
        if path.startswith(rt_str) or path.startswith(str(BASE_RT)):
            game_bins.add(Path(path).name)
    return {"exec_maps": len(exec_paths), "game_bins": len(game_bins), "retail": retail}


def read_console(con_log: Path) -> str:
    if not con_log.exists():
        return ""
    return con_log.read_text(errors="ignore")


def parse_latest_state(con_text: str) -> dict:
    matches = re.findall(
        r"SCAV_PHYS_STATE tag=(\S+) goal=(\d+) rem=(\d+) active_wep=(\S+) free_cans=(\d+) common=(\d+)",
        con_text,
    )
    if not matches:
        return {}
    tag, goal, rem, wep, cans, common = matches[-1]
    return {
        "tag": tag,
        "goal": int(goal),
        "rem": int(rem),
        "active_wep": wep,
        "free_cans": int(cans),
        "common": int(common),
    }


def make_scratch_rt(dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for item in BASE_RT.iterdir():
        target = dest / item.name
        if item.name == "left4dead2":
            target.mkdir()
            for sub in item.iterdir():
                if sub.name in ("cfg", "scripts"):
                    shutil.copytree(sub, target / sub.name, symlinks=True)
                elif sub.name == "console.log":
                    continue
                else:
                    os.symlink(sub, target / sub.name)
        else:
            os.symlink(item, target)


def main() -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    rt = WORK_ROOT / "rt_c1m4"
    make_scratch_rt(rt)

    cfg_dir = rt / "left4dead2" / "cfg"
    vscript_dir = rt / "left4dead2" / "scripts" / "vscripts"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    vscript_dir.mkdir(parents=True, exist_ok=True)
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
    (cfg_dir / "scav_goto_can.cfg").write_text("script ScavMoveToNextCan()\n", encoding="utf-8")
    (cfg_dir / "scav_goto_pour.cfg").write_text("script ScavMoveToPourTarget()\n", encoding="utf-8")
    (cfg_dir / "scav_state.cfg").write_text('script ScavPrintState("check")\n', encoding="utf-8")
    (cfg_dir / "scav_board.cfg").write_text("sb_stop 0\nscript ScavBoardEscape()\n", encoding="utf-8")

    display = ":87"
    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    env = os.environ.copy()
    env["DISPLAY"] = display
    env["LD_LIBRARY_PATH"] = f"{rt}/bin:{rt}"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["L4D2_STEAM_ID"] = "76561198000000302"
    env["L4D2_PLAYER_NAME"] = "LinuxScavPhys"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"

    con_log = rt / "left4dead2" / "console.log"
    cmd = [
        str(rt / "hl2_linux"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-insecure", "-nomouse",
        "-hostport", "27067", "-clientport", "27068",
        "+exec", "scav_phys",
        "+map", "c1m4_atrium",
    ]
    t0 = time.time()
    boot_ok = False
    crashed = False
    audit = {"exec_maps": 0, "game_bins": 0, "retail": []}
    free_history = []
    proc = subprocess.Popen(cmd, cwd=str(rt), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while time.time() - t0 < 180.0:
            if proc.poll() is not None:
                crashed = True
                break
            if "Redownloading all lightmaps" in read_console(con_log):
                boot_ok = True
                break
            time.sleep(1.5)

        if boot_ok and proc.poll() is None:
            time.sleep(6.0)
            xdo(display, "mousemove", "400", "300")
            xdo(display, "click", "1")
            time.sleep(2.0)

            for _ in range(5):
                print("[linux-scav-phys] F6: init cheats + helper script...", flush=True)
                hold_key(display, "F6", 0.35)
                time.sleep(3.0)
                if "SCAV_PHYS_INIT_OK" in read_console(con_log):
                    break

            print("[linux-scav-phys] F7: start atrium scavenge finale...", flush=True)
            hold_key(display, "F7", 0.35)
            time.sleep(8.0)

            hold_key(display, "F10", 0.35)
            time.sleep(1.5)
            st = parse_latest_state(read_console(con_log))
            print(f"[linux-scav-phys] Initial state: {st}", flush=True)
            if st:
                free_history.append(st["free_cans"])

            st_pour = st
            consecutive_no_progress = 0
            for attempt in range(1, 21):
                if proc.poll() is not None:
                    crashed = True
                    break

                if st_pour.get("active_wep") != "weapon_gascan":
                    hold_key(display, "F8", 0.35)
                    time.sleep(1.5)
                    hold_key(display, "e", 0.55)
                    time.sleep(1.5)
                    hold_key(display, "F10", 0.35)
                    time.sleep(1.2)
                    st_pick = parse_latest_state(read_console(con_log))
                    if st_pick.get("active_wep") != "weapon_gascan":
                        hold_key(display, "e", 0.65)
                        time.sleep(1.5)
                        hold_key(display, "F10", 0.35)
                        time.sleep(1.2)
                        st_pick = parse_latest_state(read_console(con_log))
                else:
                    st_pick = st_pour

                prev_pours = read_console(con_log).count("gascan_pour_completed")

                hold_key(display, "F9", 0.35)
                time.sleep(1.5)
                # Hold +use ('e') until gascan_pour_completed fires (up to 18s under ~2.5 FPS Mesa)
                xdo(display, "keydown", "e")
                t_pour = time.time()
                while time.time() - t_pour < 18.0:
                    if read_console(con_log).count("gascan_pour_completed") > prev_pours:
                        break
                    time.sleep(0.5)
                xdo(display, "keyup", "e")
                time.sleep(1.2)
                hold_key(display, "F10", 0.35)
                time.sleep(1.2)
                con_now = read_console(con_log)
                st_pour = parse_latest_state(con_now)
                now_pours = con_now.count("gascan_pour_completed")
                print(
                    f"[linux-scav-phys] Attempt {attempt:2d}: pick={st_pick.get('active_wep')} -> pour_wep={st_pour.get('active_wep')} "
                    f"pours={now_pours} rem={st_pour.get('rem')} free_cans={st_pour.get('free_cans')} common={st_pour.get('common')}",
                    flush=True,
                )
                if st_pour:
                    free_history.append(st_pour["free_cans"])

                if attempt == 1:
                    audit = audit_proc_maps(proc.pid, rt)
                    print(f"[linux-scav-phys] Live /proc/{proc.pid}/maps audit: {audit}", flush=True)

                if now_pours > prev_pours:
                    consecutive_no_progress = 0
                else:
                    consecutive_no_progress += 1

                if "finale_vehicle_ready" in con_now or now_pours >= 13:
                    print("[linux-scav-phys] ALL 13 GASCANS PHYSICALLY POURED!", flush=True)
                    break

                if consecutive_no_progress >= 3:
                    print("[linux-scav-phys] Stopping early: 3 consecutive attempts without gascan_pour_completed.", flush=True)
                    break

            con_now = read_console(con_log)
            if (con_now.count("gascan_pour_completed") >= 13 or "finale_vehicle_ready" in con_now) and proc.poll() is None:
                print("[linux-scav-phys] Waiting 5s for relay_car_ready, then F11 to board trigger_escape...", flush=True)
                time.sleep(5.0)
                hold_key(display, "F11", 0.35)
                t_win = time.time()
                while time.time() - t_win < 60.0:
                    if "finale_win" in read_console(con_log):
                        print("[linux-scav-phys] finale_win FIRED!", flush=True)
                        time.sleep(2.0)
                        break
                    time.sleep(1.0)

            if audit["exec_maps"] == 0 and proc.poll() is None:
                audit = audit_proc_maps(proc.pid, rt)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        xvfb.terminate()
        try:
            xvfb.wait(timeout=3)
        except subprocess.TimeoutExpired:
            xvfb.kill()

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
            "finale_vehicle_incoming", "finale_vehicle_ready", "finale_vehicle_leaving", "finale_win",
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
        "free_cans_history": free_history,
        "proc_maps_audit": audit,
        "key_events": key_events,
    }
    (WORK_ROOT / "scav_phys_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("\n=== LINUX PHYSICAL SCAVENGE SUMMARY ===", flush=True)
    print(f"  boot_ok={boot_ok} crashed={crashed} vscript_err={len(vscript_errs)} snd_err={len(snd_errs)}", flush=True)
    print(f"  gascan_pour_completed_count={len(pour_events)} free_cans_history={free_history}", flush=True)
    print(f"  proc_maps_audit={audit}", flush=True)
    for ev in key_events[-25:]:
        print(f"    {ev}", flush=True)


if __name__ == "__main__":
    main()
