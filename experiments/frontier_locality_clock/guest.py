"""Run all three registered modes with one Linux wait4 measurement per launch."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

import loop_guest
from observation import parse_report
import prior_guest
from study import encoded


def locality_trial(index, name, solver, rep, plan):
    dest = prior_guest.OUT / f"t{index:03d}"
    dest.mkdir()
    root = Path.cwd()
    dr = prior_guest.DR
    report = dest / "locality.json"
    cmd = ["setarch", "x86_64", "-R", dr / "bin64/drrun", "-quiet", "-root", dr, "-disable_traces",
           "-vm_size", "32M", "-vmheap_size", "32M", "-c", root / "profile/libfrontier_locality.so",
           "-out", report, "--", root / "bin" / solver]
    with (root / "inputs" / name).open("rb") as inp, (dest / "stdout").open("wb") as out, (dest / "stderr").open("wb") as err:
        start = time.monotonic_ns()
        child = subprocess.Popen(cmd, stdin=inp, stdout=out, stderr=err)
        try:
            signal.alarm(120)
            pid, status, usage = os.wait4(child.pid, 0)
            end = time.monotonic_ns()
            child.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            child.kill()
            child.wait()
            raise
        finally:
            signal.alarm(0)
    assert pid == child.pid and child.returncode == 0, (name, child.returncode)
    output_digest = hashlib.sha256((dest / "stdout").read_bytes()).hexdigest()
    assert output_digest == plan["expected"][name]
    assert not (dest / "stderr").stat().st_size, (dest / "stderr").read_text()[:300]
    (dest / "stdout").unlink()
    (dest / "stderr").unlink()
    data = report.read_bytes()
    parse_report(data, pid)
    user_us, system_us = round(usage.ru_utime * 1e6), round(usage.ru_stime * 1e6)
    return dict(index=index, graph=name, solver=solver, rep=rep, mode="locality", pid=pid,
                start_ns=start, end_ns=end, user_us=user_us, system_us=system_us,
                cpu_ns=(user_us + system_us) * 1000, stdout_sha256=output_digest,
                locality_sha256=hashlib.sha256(data).hexdigest())


def main():
    plan = json.loads(Path("panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for i, (name, solver, rep, mode, arm) in enumerate(plan["order"]):
            if mode == "locality":
                row = locality_trial(i, name, solver, rep, plan)
            elif mode == "histogram":
                row = loop_guest.profiled_trial(i, name, solver, rep, plan)
            else:
                assert mode == "native"
                row = prior_guest.trial(i, name, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
