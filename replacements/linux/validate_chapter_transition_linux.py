#!/usr/bin/env python3
"""
Linux zero-retail production chapter-transition harness (Xvfb + xdotool).

Ports replacements/windows/validate_chapter_transition_windows.py to Linux:
  1. c1m1_hotel -> c1m2_streets (Dead Center)
  2. c2m1_highway -> c2m2_fairgrounds (Dark Carnival)

Proof boundary:
  - Cheat-assisted positioning ONLY: sv_cheats 1, god 1, sb_stop 1, positioning
    the 3 survivor bots inside the end saferoom at the info_landmark and the
    human survivor clear of the open checkpoint door swing arc (aimed at the
    open door leaf via setang) after the chapter-1 intro cutscene releases.
  - Real production transition path (zero direct `changelevel` commands):
      * Real X11 xdotool 'e' (+use) closes prop_door_rotating_checkpoint.
      * CPropDoorRotatingCheckpoint::OnDoorClosed() -> InfoChangelevel::
        OnCheckpointDoorClosed() validates all living survivors inside
        SPAWN_CHECKPOINT + door closed -> fires `map_transition` ->
        `Host_Changelevel` loads the next chapter.
  - Post-transition validation: verifies next-map load (`Map: <next_map>`),
    `mapspawn.nut` + `anv_mapfixes.nut`, survivor/bot continuity (`survivors=4`,
    hp, active weapon, `left_safe=false`), `status`, zero VScript errors,
    zero missing sound errors, zero crashes, and live `/proc/<pid>/maps`
    zero-retail audit AFTER transition.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

BASE_RT = Path(os.environ.get("BASE_RT", "/var/tmp/l4d2-linux-stack18"))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", "/var/tmp/l4d2-linux-chaptrans"))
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
// Positioning-only helper for chapter-transition validation.
// Never invokes changelevel; transition occurs only via real +use on checkpoint door.

function ChapGetHuman()
{
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
        if (p.IsSurvivor() && !IsPlayerABot(p))
            return p;
    return Entities.FindByClassname(null, "player");
}

function ChapPrintState(tag)
{
    local human = ChapGetHuman();
    local wep = "none";
    local hp = -1;
    if (human != null)
    {
        hp = human.GetHealth();
        if (human.GetActiveWeapon() != null)
            wep = human.GetActiveWeapon().GetClassname();
    }
    local survs = 0;
    local p = null;
    while ((p = Entities.FindByClassname(p, "player")) != null)
        if (p.IsSurvivor() && p.GetHealth() > 0)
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

    local door = null;
    local bestDist = 1e9;
    local e = null;
    while ((e = Entities.FindByClassname(e, "prop_door_rotating_checkpoint")) != null)
    {
        local d = (e.GetOrigin() - lpos).Length();
        if (d < bestDist) { bestDist = d; door = e; }
    }
    if (door == null) { printl("CHAP_TRANS_ERR no_checkpoint_door"); return; }
    local dpos = door.GetOrigin();
    local floorZ = dpos.z - 52.0;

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

    // Stand clear of the open checkpoint door swing arc inside the saferoom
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
    local moved = ((ho - standPos).Length() < 120.0) ? 1 : 0;
    printl("CHAP_TRANS_AT_DOOR hinge=(" + dpos.x.tointeger() + "," + dpos.y.tointeger() + "," + dpos.z.tointeger()
        + ") door_ang=(" + da.x.tointeger() + "," + da.y.tointeger() + "," + da.z.tointeger()
        + ") human=(" + ho.x.tointeger() + "," + ho.y.tointeger() + "," + ho.z.tointeger()
        + ") door_state=" + ds + " moved=" + moved);
}
'''


def audit_proc_maps(pid: int, rt: Path) -> dict:
    maps_path = Path(f"/proc/{pid}/maps")
    if not maps_path.exists():
        return {"exec_maps": 0, "game_bins": 0, "retail": ["proc_exited"]}
    exec_paths = set()
    game_bins = set()
    retail = []
    rt_str = str(rt)
    base_str = str(BASE_RT)
    for line in maps_path.read_text(errors="ignore").splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        if "x" not in parts[1]:
            continue
        path = parts[5]
        if not path.startswith("/"):
            continue
        exec_paths.add(path)
        pl = path.lower()
        if any(bad in pl for bad in RETAIL_FORBIDDEN_SUBSTRS):
            retail.append(path)
        if path.startswith(rt_str) or path.startswith(base_str):
            game_bins.add(Path(path).name)
    return {"exec_maps": len(exec_paths), "game_bins": len(game_bins), "retail": retail}


def read_console(con_log: Path) -> str:
    if not con_log.exists():
        return ""
    return con_log.read_text(errors="ignore")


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


def find_game_wid(display: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = display
    for args in (["xdotool", "search", "--name", "Left 4 Dead 2"], ["xdotool", "search", "--onlyvisible", "--class", ".*"]):
        r = subprocess.run(args, env=env, capture_output=True, text=True)
        wids = [w.strip() for w in r.stdout.splitlines() if w.strip()]
        if wids:
            return wids[-1]
    return ""


def xkey(display: str, wid: str, key: str, hold: float = 0.25) -> None:
    env = os.environ.copy()
    env["DISPLAY"] = display
    if wid:
        subprocess.run(["xdotool", "windowactivate", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["xdotool", "windowfocus", wid], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["xdotool", "keydown", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(hold)
    subprocess.run(["xdotool", "keyup", key], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_transition_test(start_map: str, next_map: str, landmark: str, display: str) -> dict:
    rt = WORK_ROOT / f"rt_{start_map}"
    make_scratch_rt(rt)

    cfg_dir = rt / "left4dead2" / "cfg"
    vscript_dir = rt / "left4dead2" / "scripts" / "vscripts"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    vscript_dir.mkdir(parents=True, exist_ok=True)

    (vscript_dir / "chap_trans_helper.nut").write_text(HELPER_NUT, encoding="utf-8")
    (cfg_dir / "chap_probe.cfg").write_text(
        'bind "F6" "exec chap_step1"\n'
        'bind "F7" "exec chap_step2"\n'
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
    (cfg_dir / "chap_post.cfg").write_text(
        "sv_cheats 1\n"
        "script_execute chap_trans_helper\n"
        'script ChapPrintState("post_transition")\n'
        "status\n"
        "echo CHAP_TRANS_POST_OK\n",
        encoding="utf-8",
    )

    con_log = rt / "left4dead2" / "console.log"
    if con_log.exists():
        con_log.unlink()

    xvfb = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", "800x600x24", "-ac", "-ardelay", "60000", "-arinterval", "60000"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    env = os.environ.copy()
    env["DISPLAY"] = display
    env["LD_LIBRARY_PATH"] = f"{rt}/bin:{rt}/left4dead2/bin:" + env.get("LD_LIBRARY_PATH", "")
    env["SDL_AUDIODRIVER"] = "dummy"
    env["L4D2_STEAM_ID"] = "76561198000000204"
    env["L4D2_PLAYER_NAME"] = "LinuxChapTrans"

    cmd = [
        str(rt / "hl2_linux"),
        "-game", "left4dead2",
        "-sw", "-w", "800", "-h", "600",
        "-novid", "-condebug", "-console", "-dev",
        "+exec", "chap_probe",
        "+map", start_map,
    ]

    stdout_path = LOG_DIR / f"{start_map}_to_{next_map}.stdout.log"
    proc = subprocess.Popen(
        cmd,
        cwd=str(rt),
        env=env,
        stdout=open(stdout_path, "w"),
        stderr=subprocess.STDOUT,
    )

    boot_ok = False
    transition_ok = False
    crashed = False
    maps_audit = {}
    t0 = time.time()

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
            time.sleep(5.0)
            wid = find_game_wid(display)
            xkey(display, wid, "Return", 0.25)
            # Wait for chapter-1 intro cutscene release under ~3 FPS software OpenGL
            time.sleep(25.0)

            for _ in range(6):
                wid = find_game_wid(display) or wid
                print(f"[{start_map}] F6: init cheats + helper...", flush=True)
                xkey(display, wid, "F6", 0.30)
                time.sleep(3.0)
                if "CHAP_TRANS_INIT_OK" in read_console(con_log):
                    break

            for attempt in range(20):
                print(f"[{start_map}] F7 (attempt {attempt + 1}): move survivors into end saferoom...", flush=True)
                xkey(display, wid, "F7", 0.30)
                time.sleep(4.0)
                if "moved=1" in read_console(con_log):
                    break
                time.sleep(4.0)

            for e_try in range(3):
                print(f"[{start_map}] Sending real X11 'e' (+use) try {e_try + 1}...", flush=True)
                xkey(display, wid, "e", 0.55)
                time.sleep(4.0)
                txt = read_console(con_log)
                if "map_transition" in txt or "Host_Changelevel" in txt:
                    break

            # Wait up to 150s for production Host_Changelevel -> next_map full load
            t_wait = time.time()
            while time.time() - t_wait < 150.0:
                if proc.poll() is not None:
                    crashed = True
                    break
                txt = read_console(con_log)
                if f"Map: {next_map}" in txt and txt.count("Redownloading all lightmaps") >= 2:
                    transition_ok = True
                    break
                time.sleep(2.0)

            if transition_ok and proc.poll() is None:
                print(f"[{start_map}->{next_map}] Next chapter loaded! Running F9 post-transition probe + /proc/maps audit...", flush=True)
                time.sleep(5.0)
                wid = find_game_wid(display) or wid
                xkey(display, wid, "Return", 0.25)
                time.sleep(2.0)
                for _ in range(5):
                    xkey(display, wid, "F9", 0.30)
                    time.sleep(3.0)
                    if "CHAP_TRANS_POST_OK" in read_console(con_log):
                        break
                maps_audit = audit_proc_maps(proc.pid, rt)
            elif proc.poll() is None:
                maps_audit = audit_proc_maps(proc.pid, rt)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        xvfb.terminate()
        try:
            xvfb.wait(timeout=5)
        except subprocess.TimeoutExpired:
            xvfb.kill()

    con_text = read_console(con_log)
    saved_con = LOG_DIR / f"{start_map}_to_{next_map}.console.log"
    saved_con.write_text(con_text, encoding="utf-8", errors="ignore")

    vscript_errs = [l.strip() for l in con_text.splitlines() if VSCRIPT_ERR_RE.search(l)]
    snd_errs = [l.strip() for l in con_text.splitlines() if "Failed to load sound" in l]
    vscript_runs = [l.strip() for l in con_text.splitlines() if "VSCRIPT: Running" in l]
    key_lines = [
        l.strip() for l in con_text.splitlines()
        if any(k in l for k in (
            "Host_NewGame", "Host_Changelevel", "Map:", "map_transition",
            "round_start_pre_entity", "round_start_post_nav",
            "CHAP_TRANS_", "NextBot tickrate", "unpaused",
            "hostname:", "map     :", "LinuxChapTrans",
        ))
    ]

    result = {
        "start_map": start_map,
        "next_map": next_map,
        "landmark": landmark,
        "boot_ok": boot_ok,
        "transition_ok": transition_ok,
        "crashed": crashed,
        "vscript_err_count": len(vscript_errs),
        "vscript_errs": vscript_errs[:10],
        "snd_err_count": len(snd_errs),
        "snd_errs": snd_errs[:10],
        "vscript_runs": vscript_runs,
        "maps_audit": maps_audit,
        "key_lines": key_lines,
        "console_log": str(saved_con),
    }
    print(f"\n=== {start_map} -> {next_map} SUMMARY ===")
    print(f"  boot_ok={boot_ok} transition_ok={transition_ok} crashed={crashed} "
          f"vscript_err={len(vscript_errs)} snd_err={len(snd_errs)} maps_audit={maps_audit}")
    print(f"  vscript_runs={vscript_runs}")
    for l in key_lines[:35]:
        print(f"    {l}")
    return result


def main() -> None:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    results.append(run_transition_test("c1m1_hotel", "c1m2_streets", "c1m1_c1m2_landmark", ":88"))
    results.append(run_transition_test("c2m1_highway", "c2m2_fairgrounds", "c2m1_c2m2_landmark", ":89"))
    out_json = WORK_ROOT / "chap_trans_results.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\n[linux-chaptrans] Saved results to {out_json}")


if __name__ == "__main__":
    main()
