"""Run the historical site profiles and crossed fresh-input fixtures on one hardware thread."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time


def schedule(cases):
    historical = sorted((c["case"], c["solver"]) for c in cases if c["split"] == "history")
    fresh = sorted((c["case"], c["solver"]) for c in cases if c["split"] == "fresh")
    assert len(set(historical)) == len(historical) == 26 and len(set(fresh)) == len(fresh) == 18
    order = [(case, solver, 0, "histogram", "profile") for case, solver in historical]
    counts = Counter()
    for rep in range(9):
        start = 5 * rep % len(fresh)
        positions = list(range(start, len(fresh))) + list(range(start))
        if rep % 2:
            positions.reverse()
        for index in positions:
            case, solver = fresh[index]
            slot = (index + rep) % 9
            mode, arm = (("both", "candidate") if slot in (1, 5) else
                         ("histogram", "profile") if slot in (3, 7) else ("native", "native"))
            key = case, solver, mode
            order.append((case, solver, counts[key], mode, arm))
            counts[key] += 1
    assert len(order) == len(set(order)) == 188
    assert all([counts[c,s,m] for m in ("native","both","histogram")] == [5,2,2] for c,s in fresh)
    return order


def parse_histogram(data, pid):
    report = json.loads(data)
    assert set(report) == {"schema", "complete", "cpuid_profile", "pid", "threads", "sites"}
    assert report["schema"] == 1 and report["complete"] is True and report["cpuid_profile"] == "x86-64-v2"
    assert report["pid"] == pid and report["threads"] == 1 and isinstance(report["sites"], list)
    sites, previous = {}, -1
    for site in report["sites"]:
        assert set(site) == {"offset", "target", "visits"}
        offset, target, visits = (site[k] for k in ("offset", "target", "visits"))
        assert all(type(v) is int for v in (offset, target, visits))
        assert previous < offset < 2**64 and 0 <= target < offset and 0 < visits < 2**64
        sites[str(offset)] = visits
        previous = offset
    assert sites
    return sites


def profiled_trial(i, case, solver, rep, plan):
    import prior_guest

    root = Path.cwd()
    dest = prior_guest.OUT / f"t{i:03d}"
    dest.mkdir()
    output = dest / "histogram.json"
    target = ["setarch", "x86_64", "-R", str(prior_guest.DR / "bin64/drrun"), "-quiet", "-root", str(prior_guest.DR),
              "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M", "-c", str(root / "profile/libloop_profile.so"),
              "-out", str(output), "--", str(root / "bin" / solver)]
    with (root / "inputs" / case).open("rb") as inp, (dest/"stdout").open("wb") as out, (dest/"stderr").open("wb") as err:
        start = time.monotonic_ns()
        p = subprocess.Popen(target, stdin=inp, stdout=out, stderr=err)
        try:
            signal.alarm(120)
            pid, status, used = os.wait4(p.pid, 0)
            end = time.monotonic_ns()
            p.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            p.kill()
            p.wait()
            raise
        finally:
            signal.alarm(0)
    assert pid == p.pid and p.returncode == 0, (case, solver, p.returncode, (dest/"stderr").read_text()[:300])
    stdout = hashlib.sha256((dest/"stdout").read_bytes()).hexdigest()
    assert stdout == plan["expected"][case] and (dest/"stderr").stat().st_size == 0
    (dest/"stdout").unlink()
    (dest/"stderr").unlink()
    data = output.read_bytes()
    parse_histogram(data, pid)
    user_us, system_us = round(used.ru_utime * 1e6), round(used.ru_stime * 1e6)
    return dict(index=i, graph=case, solver=solver, rep=rep, mode="histogram", pid=pid,
                start_ns=start, end_ns=end, user_us=user_us, system_us=system_us, cpu_ns=(user_us+system_us)*1000,
                stdout_sha256=stdout, histogram_sha256=hashlib.sha256(data).hexdigest())


def main():
    import prior_guest
    from study import encoded

    root = Path.cwd()
    plan = json.loads((root / "panel.json").read_bytes())
    platform = prior_guest.platform_record()
    assert platform["affinity"] == [1] and platform["siblings"] == "1"
    prior_guest.OUT.mkdir()
    (prior_guest.OUT / "platform.json").write_bytes(encoded(platform))
    signal.signal(signal.SIGALRM, prior_guest.timed_out)
    with (prior_guest.OUT / "trials.jsonl").open("x", buffering=1) as journal:
        for i, (case, solver, rep, mode, arm) in enumerate(schedule(plan["cases"])):
            if mode == "histogram":
                row = profiled_trial(i, case, solver, rep, plan)
            else:
                prior_guest.RUNTIME = root / ("client-b" if mode == "both" else "runtime")
                row = prior_guest.trial(i, case, solver, rep, mode, plan)
            row["arm"] = arm
            journal.write(json.dumps(row, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
