#!/usr/bin/env python3
"""Load an ELF with segments at 3 and 4 GiB under a 1 GiB address-space limit."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from clone_clear_sighand import run_bounded
from concurrent_spawn import cleanup_orphans, own_subreaper


def build(executable):
    # GNU gold can fail internally when placing the distant NOBITS section.
    subprocess.run([
        "gcc", "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-mcmodel=large",
        "-no-pie", "-fuse-ld=bfd", "-Wl,--section-start=.far_data=0xc0000000",
        "-Wl,--section-start=.far_bss=0x100000000", str(Path(__file__).with_suffix(".c")),
        "-o", str(executable),
    ], check=True)


def run_case(work, case, command):
    limited = ["prlimit", "--as=1073741824", "--core=0", "--", *command]
    row = run_bounded(limited, work / case, 15000)
    row["case"] = case
    row["passed"] = (row["exit_code"] == 0 and row["stdout"] == "sparse-exe-ok\n"
                     and not row["harness_timeout"] and row["harness_cleanup_complete"])
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--engine-debug", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    engine = [str(args.sdk.resolve() / "bin64/drrun"), "-quiet"]
    if args.engine_debug:
        engine.append("-debug")
    engine += ["-early_inject", "-vm_size", "32M", "-vmheap_size", "32M", "--"]
    libc, previous = own_subreaper()
    try:
        with tempfile.TemporaryDirectory(prefix="sparse-exe-", dir=args.output_dir) as directory:
            work = Path(directory).resolve()
            executable = work / "sparse-exe"
            build(executable)
            rows = [run_case(work, "native", [str(executable)]),
                    run_case(work, "drrun", [*engine, str(executable)])]
    finally:
        cleaned = cleanup_orphans()
        libc.prctl(36, previous, 0, 0, 0)
    summary = {"cases": len(rows), "passed": sum(row["passed"] for row in rows),
               "cleanup_complete": cleaned, "engine_debug": args.engine_debug, "rows": rows}
    (args.output_dir / "results.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: value for key, value in summary.items() if key != "rows"}))
    return 0 if cleaned and all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
