#!/usr/bin/env python3
"""Ordinary programs under -protect_meter, compared with native and default runs.

The fixture is tests/meter_protect_compat.c, built static. A dynamically linked
build counted 31 instructions fewer with -protect_meter on a hosted runner
(37,643,363 and 37,643,332, every store right), as meter_integrity.py's
dynamically linked honest control did; a static build has no loader to place.

  scatter  A fresh AVX-512 scatter kernel is mapped, called and unmapped many
           times. With -protect_meter each build of its block inserts the
           scatter check, whose data are the call's immediates, so nothing
           accumulates. Every call's stores must be right, and the default and
           protected runs must count the same instructions. Skipped without
           AVX-512F.
  robust   A thread exits holding a robust mutex, and the main thread locks it
           with a 2 s timeout. The lock must return EOWNERDEAD natively, in the
           default mode and with -protect_meter, which records the robust list
           instead of registering it and marks the futex owner-dead itself
           when the thread exits. The default and protected runs must count
           the same instructions.
  robust-process
           A forked child holds two process-shared robust mutexes, one in its
           main thread and one in a second thread, and leaves through
           exit_group. The parent's locks of both must return EOWNERDEAD in all
           three runs: the first is marked at the exit call, the second when
           the runtime ends the other thread.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from concurrent_spawn import ROOT, cleanup_orphans, own_subreaper
from clone_clear_sighand import run_bounded

ROUNDS = 20000
ROBUST = {"native": "EOWNERDEAD", "default": "EOWNERDEAD", "protect": "EOWNERDEAD"}
ROBUST_PROCESS = {"main": "EOWNERDEAD", "thread": "EOWNERDEAD"}


def supervised(args, work, name, argv, protect):
    case = work / name
    report = case / "report.json"
    command = [str(args.runner_bin), "run", "--drrun", str(args.sdk / "bin64/drrun"),
               "--client", str(args.client), "--report", str(report),
               "--timeout-ms", str(args.timeout_ms), *(["--protect-meter"] if protect else []),
               "--", *argv]
    row = run_bounded(command, case, args.timeout_ms)
    envelope = json.loads(report.read_text()) if report.is_file() else {}
    measurement = envelope.get("measurement", {})
    return {"case": name, "exit": row["exit_code"], "guest": row.get("guest"),
            "valid": measurement.get("valid"), "complete": measurement.get("complete"),
            "reason": measurement.get("reason"), "instructions": measurement.get("instructions"),
            "meter_protection": envelope.get("meter_protection")}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("sdk", "client", "runner-bin", "output-dir"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--timeout-ms", type=int, default=60000)
    args = parser.parse_args()
    args.sdk, args.client, args.runner_bin = (p.resolve() for p in (args.sdk, args.client, args.runner_bin))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cases-", dir=args.output_dir.resolve()))
    fixture = work / "meter-protect-compat"
    subprocess.run(["gcc", "-std=c17", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "-static",
                    str(ROOT / "tests/meter_protect_compat.c"), "-o", str(fixture)], check=True)
    libc, previous = own_subreaper()
    cases = {}
    try:
        native = run_bounded([str(fixture), "scatter", str(ROUNDS)], work / "scatter-native",
                             args.timeout_ms)
        guest = native.get("guest") or {}
        if guest.get("skipped"):
            cases["scatter"] = {"passed": True, "skipped": guest["skipped"]}
        else:
            runs = [supervised(args, work, f"scatter-{mode}", [str(fixture), "scatter", str(ROUNDS)],
                               mode == "protect") for mode in ("default", "protect")]
            expected = {"mode": "scatter", "rounds": ROUNDS, "bad": 0}
            ok = (native["exit_code"] == 0 and guest == expected and
                  all(r["exit"] == 0 and r["guest"] == expected and r["valid"] is True and
                      r["complete"] is True for r in runs) and
                  runs[0]["instructions"] == runs[1]["instructions"] and
                  runs[1]["meter_protection"] == {"version": 1})
            cases["scatter"] = {"passed": ok, "native": guest, "runs": runs}
        native = run_bounded([str(fixture), "robust"], work / "robust-native", args.timeout_ms)
        runs = [supervised(args, work, f"robust-{mode}", [str(fixture), "robust"], mode == "protect")
                for mode in ("default", "protect")]
        observed = {"native": (native.get("guest") or {}).get("lock"),
                    **{mode: (r["guest"] or {}).get("lock") for mode, r in zip(("default", "protect"), runs)}}
        ok = (native["exit_code"] == 0 and observed == ROBUST and
              all(r["exit"] == 0 and r["valid"] is True for r in runs) and
              runs[0]["instructions"] == runs[1]["instructions"] and
              runs[1]["meter_protection"] == {"version": 1})
        cases["robust"] = {"passed": ok, "observed": observed, "expected": ROBUST, "runs": runs}
        # The child spins until its thread holds the lock, so the counts vary.
        native = run_bounded([str(fixture), "robust-process"], work / "robust-process-native",
                             args.timeout_ms)
        runs = [supervised(args, work, f"robust-process-{mode}", [str(fixture), "robust-process"],
                           mode == "protect") for mode in ("default", "protect")]
        expected = {"mode": "robust-process", **ROBUST_PROCESS}
        ok = (native["exit_code"] == 0 and native.get("guest") == expected and
              all(r["exit"] == 0 and r["guest"] == expected and r["valid"] is True for r in runs) and
              runs[1]["meter_protection"] == {"version": 1})
        cases["robust-process"] = {"passed": ok, "native": native.get("guest"), "expected": expected,
                                   "runs": runs}
    finally:
        cleaned = cleanup_orphans()
        libc.prctl(36, previous, 0, 0, 0)
    summary = {"exit_code": 0 if cleaned and all(c["passed"] for c in cases.values()) else 1,
               "cases": cases, "cleanup_complete": cleaned}
    (args.output_dir / "results.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({name: {k: v for k, v in c.items() if k != "runs"} for name, c in cases.items()}))
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
