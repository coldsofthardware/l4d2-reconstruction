#!/usr/bin/env python3
"""
Linux zero-retail campaign finale progression harness (c2m5_concert & c1m4_atrium).

Exercises real CFinaleTrigger, info_director, and map finale VScripts on scratch
copies of the zero-retail Linux runtime under Xvfb:
  - c2m5_concert (Dark Carnival Concert Finale, type=2 FINALE_CUSTOM_SCRIPTED):
      Step 1 (F6): sv_cheats 1, god 1, display_game_events 1, leave safe area
                   onto the concert stage (setpos -1912 3300 -120), press
                   stage_lights_button.
      Step 2 (F7): trigger real stage_escape_button ForceFinaleStart (invokes
                   CFinaleTrigger -> TheDirector->OnFinaleStarted ->
                   c2m5_concert_finale.nut + panic/tank waves).
      Step 3 (F8): query Director VScript state (common infected count, tank in
                   play, finale stage) + AdvanceFinaleState.
      Step 4 (F9): trigger FinaleEscapeStarted + FinaleEscapeVehicleReadyForSurvivors
                   + query post-escape Director state.
  - c1m4_atrium (Dead Center Atrium Scavenge Finale, type=4 FINALE_SCAVENGE):
      Step 1 (F6): sv_cheats 1, god 1, display_game_events 1, press
                   button_elev_3rdfloor, move to atrium floor (setpos -4451 -3150 40).
      Step 2 (F7): trigger real trigger_finale ForceFinaleStart (invokes
                   CFinaleTrigger -> TheDirector->OnFinaleStarted(FINALE_SCAVENGE)
                   -> c1m4_atrium_finale.nut).
      Step 3 (F8): execute real @director GasCanPoured() callback (exact
                   OnTeamScored runscriptcode) and query GetScavengeItemsGoal/Remaining
                   + Director infected count.
      Step 4 (F9): trigger FinaleEscapeStarted + FinaleWon + query final state.

Distinction:
  - Uses sv_cheats 1 + setpos + ent_fire (cheat-assisted positioning & trigger
    dispatch instead of automated full-map navigation through live infected).
  - All resulting entity I/O chains, CFinaleTrigger state machines, Director
    scripted-event stages, finale VScripts, infected/tank spawns, and game
    events execute genuine production code.
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

BASE_RUNTIME = Path(os.environ.get("BASE_RUNTIME", "/var/tmp/l4d2-linux-stack18"))
WORK_ROOT = Path(os.environ.get("WORK_ROOT", "/var/tmp/l4d2-linux-finale"))
LOG_DIR = WORK_ROOT / "logs"

VSCRIPT_ERR_RE = re.compile(
    r"(AN ERROR HAS OCCURED|Squirrel.*error|the index '[^']+' does not exist|"
    r"SCRIPT ERROR|Error running script|COMPILE ERROR|runtime error)",
    re.IGNORECASE,
)


def prepare_scratch(tag: str, cfg_files: dict[str, str]) -> Path:
    wdir = WORK_ROOT / f"rt_{tag}"
    if wdir.exists():
        shutil.rmtree(wdir)
    wdir.mkdir(parents=True)
    for item in BASE_RUNTIME.iterdir():
        if item.name == "left4dead2":
            dst = wdir / "left4dead2"
            dst.mkdir()
            for sub in item.iterdir():
                if sub.name in ("console.log", "cfg"):
                    continue
                (dst / sub.name).symlink_to(sub)
            cfg_dst = dst / "cfg"
            if (item / "cfg").exists():
                shutil.copytree(item / "cfg", cfg_dst)
            else:
                cfg_dst.mkdir()
            for fname, body in cfg_files.items():
                (cfg_dst / fname).write_text(body)
        else:
            (wdir / item.name).symlink_to(item)
    return wdir


def xdo(disp: str, *args: str) -> str:
    env = os.environ.copy()
    env["DISPLAY"] = disp
    r = subprocess.run(["xdotool", *args], env=env, capture_output=True, text=True, timeout=10)
    return r.stdout.strip()


def run_finale_test(tag: str, map_name: str, disp: str, port_base: int,
                    cfg_files: dict[str, str], steps: list[tuple[str, float]]) -> dict:
    lock_file = Path(f"/tmp/.X{disp.lstrip(':')}-lock")
    if lock_file.exists():
        try:
            lock_file.unlink()
        except OSError:
            pass

    wdir = prepare_scratch(tag, cfg_files)
    con_log = wdir / "left4dead2" / "console.log"
    tmp_dir = WORK_ROOT / f"tmp_{tag}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    xvfb = subprocess.Popen(
        ["Xvfb", disp, "-screen", "0", "800x600x24"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    proc = None
    t0 = time.time()
    boot_ok = False
    crashed = False
    exit_code = None

    try:
        time.sleep(1.0)
        env = os.environ.copy()
        env.update({
            "DISPLAY": disp,
            "LD_LIBRARY_PATH": f"{wdir}/bin:{wdir}",
            "SDL_AUDIODRIVER": "dummy",
            "L4D2_STEAM_ID": str(76561198000000200 + port_base),
            "L4D2_PLAYER_NAME": f"Finale{tag}",
            "TMPDIR": str(tmp_dir),
            "TEMP": str(tmp_dir),
            "TMP": str(tmp_dir),
        })
        cmd = [
            str(wdir / "hl2_linux"),
            "-game", "left4dead2",
            "-sw", "-w", "800", "-h", "600",
            "-novid", "-condebug", "-insecure", "-nomouse",
            "-hostport", str(27215 + port_base),
            "-clientport", str(27205 + port_base),
            "+exec", "finale_probe",
            "+map", map_name,
        ]
        with open(LOG_DIR / f"{tag}.stdout.log", "w") as out_f:
            proc = subprocess.Popen(cmd, cwd=str(wdir), env=env, stdout=out_f, stderr=subprocess.STDOUT)

            while time.time() - t0 < 180.0:
                if proc.poll() is not None:
                    crashed = True
                    exit_code = proc.returncode
                    break
                if con_log.exists():
                    if "Redownloading all lightmaps" in con_log.read_text(errors="ignore"):
                        boot_ok = True
                        break
                time.sleep(1.5)

            if boot_ok and proc.poll() is None:
                time.sleep(6.0)
                xdo(disp, "mousemove", "400", "300")
                xdo(disp, "click", "1")
                time.sleep(3.0)

                for key_name, wait_s in steps:
                    if proc.poll() is not None:
                        crashed = True
                        exit_code = proc.returncode
                        break
                    print(f"[{tag}] Sending key {key_name} (wait {wait_s}s)...", flush=True)
                    xdo(disp, "key", "--delay", "150", key_name)
                    time.sleep(wait_s)

                if proc.poll() is not None:
                    crashed = True
                    exit_code = proc.returncode
    finally:
        if proc is not None and proc.poll() is None:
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

    con_text = con_log.read_text(errors="ignore") if con_log.exists() else ""
    (LOG_DIR / f"{tag}.console.log").write_text(con_text)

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
            "player_left_start_area", "finale_start", "finale_radio_start",
            "finale_vehicle_incoming", "finale_vehicle_ready", "finale_win",
            "tank_spawn", "witch_spawn", "create_panic_event",
            "gascan_pour", "scavenge_", "FINALE_PROBE",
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
    }
    print(f"\n=== {tag} ({map_name}) SUMMARY ===", flush=True)
    print(f"  boot_ok={boot_ok} crashed={crashed} vscript_err={len(vscript_errs)} snd_err={len(snd_errs)}", flush=True)
    print(f"  vscript_runs={vscript_runs}", flush=True)
    print(f"  key_events ({len(key_events)}):", flush=True)
    for ev in key_events[:35]:
        print(f"    {ev}", flush=True)
    if vscript_errs:
        print(f"  VSCRIPT ERRORS ({len(vscript_errs)}):", flush=True)
        for e in vscript_errs[:10]:
            print(f"    {e}", flush=True)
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

    r1 = run_finale_test(
        "c2m5_concert", "c2m5_concert", ":85", 0, c2m5_cfgs,
        [("F6", 8.0), ("F7", 20.0), ("F8", 15.0), ("F9", 8.0)],
    )
    r2 = run_finale_test(
        "c1m4_atrium", "c1m4_atrium", ":86", 10, c1m4_cfgs,
        [("F6", 8.0), ("F7", 20.0), ("F8", 15.0), ("F9", 8.0)],
    )

    out_json = WORK_ROOT / "finale_results.json"
    out_json.write_text(json.dumps([r1, r2], indent=2))
    print(f"\n[finale] Saved results to {out_json}", flush=True)


if __name__ == "__main__":
    main()
