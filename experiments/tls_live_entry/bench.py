#!/usr/bin/env python3
"""Paired CPU of the baseline and candidate clients on the prepared native panel.

Each case runs natively and under both clients with the same Aonohako work
clock options, or with the same options but no live clock (--no-clock). The arm order rotates across repetitions. Every child is
pinned to one CPU, address randomization is disabled so that both clients
see the same application layout, and both clients are copied to paths of
equal length. Each measured child's own user plus system CPU comes from
wait4. Every run must reproduce the registered stdout, and every metered run
must yield a complete record whose aggregate the reference collector checks.
"""
import argparse
import gzip
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from collect import collect  # noqa: E402

ENGINE = ["-quiet", "-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M"]
CLIENT = ["-rep_bytes", "-cpuid_profile", "x86-64-v2"]
ARMS = ("native", "baseline", "candidate")


def run(arm, payload, case, drrun, clients, cpu, scratch, clock=True):
    work = Path(tempfile.mkdtemp(prefix="run-", dir=scratch))
    try:
        command = ["taskset", "-c", str(cpu), "setarch", "-R"]
        records = work / "records"
        if arm != "native":
            records.mkdir()
            command += [str(drrun), *ENGINE, "-c", str(clients[arm]), "-outdir", str(records), *CLIENT]
            if clock:
                live = work / "live"
                live.write_bytes(bytes(48))
                command += ["-live_work_v1", str(live), "-live_work_require_eligible"]
            command.append("--")
        command.append(str(payload / "bin" / case["binary"]))
        stdin = payload / "corpus" / (case["case"] + ".in")
        expected = (payload / "corpus" / (case["case"] + ".out")).read_bytes()
        with stdin.open("rb") as source, (work / "stdout").open("wb") as output:
            started = time.perf_counter()
            process = subprocess.Popen(command, stdin=source, stdout=output, stderr=subprocess.PIPE)
            _, status, usage = os.wait4(process.pid, 0)
            elapsed = time.perf_counter() - started
            stderr = process.stderr.read()
            process.stderr.close()
        row = {"case": case["case"], "arm": arm, "exit": os.waitstatus_to_exitcode(status),
               "cpu_ns": round((usage.ru_utime + usage.ru_stime) * 1e9),
               "wall_ns": round(elapsed * 1e9), "max_rss_kb": usage.ru_maxrss,
               "stdout_ok": (work / "stdout").read_bytes() == expected, "stderr": stderr[-400:].decode(errors="replace")}
        if arm != "native":
            report = collect(records, process.pid)
            row.update(complete=report.get("complete"), valid=report.get("valid"),
                       quality=report.get("quality"), instructions=report.get("instructions"),
                       rep_bytes=report.get("rep_bytes"), cpuid_profile=report.get("cpuid_profile"))
        return row
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, required=True, help="prepare.py destination")
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--cpu", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True, help="new .json.gz file")
    parser.add_argument("--no-clock", action="store_true", help="measure without -live_work_v1")
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("output exists")
    cases = json.loads((args.payload / "cases.json").read_text())
    scratch = Path(tempfile.mkdtemp(prefix="tls-live-"))
    clients = {}
    for arm, path in (("baseline", args.baseline), ("candidate", args.candidate)):
        directory = scratch / ("client-" + arm[0])  # equal-length client paths
        directory.mkdir()
        clients[arm] = directory / "libdurante.so"
        shutil.copy2(path, clients[arm])
    drrun = args.sdk / "bin64" / "drrun"
    rows = []
    try:
        for repeat in range(args.repeats):
            for index, case in enumerate(cases):
                shift = (repeat + index) % len(ARMS)
                for arm in ARMS[shift:] + ARMS[:shift]:
                    row = run(arm, args.payload, case, drrun, clients, args.cpu, scratch, not args.no_clock)
                    row["repeat"] = repeat
                    rows.append(row)
                    ok = row["stdout_ok"] and row["exit"] == 0 and (
                        arm == "native" or (row["complete"] and row["valid"]))
                    print(f"{case['case']:34s} {arm:9s} cpu={row['cpu_ns'] / 1e6:9.2f} ms "
                          f"instructions={row.get('instructions')} ok={ok}", flush=True)
                    if not ok:
                        raise SystemExit(f"failed run: {json.dumps(row)}")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    meta = {"platform": platform.platform(), "cpu": args.cpu, "repeats": args.repeats, "clock": not args.no_clock,
            "model": next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                           if line.startswith("model name")), None),
            "clients": {arm: subprocess.run(["sha256sum", str(path)], capture_output=True, text=True,
                                             check=True).stdout.split()[0]
                        for arm, path in (("baseline", args.baseline), ("candidate", args.candidate))}}
    with gzip.open(args.output, "wt") as output:
        json.dump({"meta": meta, "rows": rows}, output)


if __name__ == "__main__":
    main()
