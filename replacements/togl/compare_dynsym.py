#!/usr/bin/env python3
"""Compare .dynsym exports, imports, DT_NEEDED, and symbol versions between
the reference Linux libtogl.so and a locally built MIT ValveSoftware/ToGL libtogl.so.
"""
import subprocess
import sys


def inspect_so(path):
    out_d = subprocess.check_output(["nm", "-D", "--defined-only", path], text=True)
    defs = {line.split()[-1].split("@")[0] for line in out_d.splitlines() if line.strip()}

    out_u = subprocess.check_output(["nm", "-D", "--undefined-only", path], text=True)
    undefs = {line.split()[-1].split("@")[0] for line in out_u.splitlines() if line.strip()}
    undefs_ver = {line.split()[-1] for line in out_u.splitlines() if line.strip()}

    dyn = subprocess.check_output(["readelf", "-d", path], text=True)
    dt_needed = [l.split("[")[1].split("]")[0] for l in dyn.splitlines() if "(NEEDED)" in l]
    return defs, undefs, undefs_ver, dt_needed


def demangle(sym):
    return subprocess.check_output(["c++filt", sym], text=True).strip()


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else "/mnt/c/Users/Administrator/repos/left-4-dead-2/lib/public/linux32/libtogl.so"
    new = sys.argv[2] if len(sys.argv) > 2 else "/var/tmp/l4d2-togl-build/libtogl.so"

    r_def, r_und, r_uver, r_need = inspect_so(ref)
    n_def, n_und, n_uver, n_need = inspect_so(new)

    print(f"REF DT_NEEDED: {r_need}")
    print(f"NEW DT_NEEDED: {n_need}")
    print(f"Exports: REF={len(r_def)}, NEW={len(n_def)}, COMMON={len(r_def & n_def)}")
    print(f"Imports: REF={len(r_und)}, NEW={len(n_und)}, COMMON={len(r_und & n_und)}")

    missing = sorted(r_def - n_def)
    extra = sorted(n_def - r_def)
    print(f"\n=== MISSING EXPORTS (in REF, not in NEW): {len(missing)} ===")
    for s in missing:
        print(f"  {s}  [{demangle(s)}]")

    print(f"\n=== EXTRA EXPORTS (in NEW, not in REF): {len(extra)} ===")
    for s in extra:
        print(f"  {s}  [{demangle(s)}]")

    extra_imp = sorted(n_und - r_und)
    print(f"\n=== NEW UNDEFINED IMPORTS (not in REF): {len(extra_imp)} ===")
    for s in extra_imp:
        print(f"  {s}  [{demangle(s)}]")

    vers = sorted({s.split("@")[-1] for s in n_uver if "@" in s})
    print(f"\n=== REQUIRED SYMBOL VERSIONS IN NEW ===\n  {', '.join(vers)}")


if __name__ == "__main__":
    main()
