"""Compare native wait4 costs under three placements of a second task.

Measurements are local diagnostics only. The predictor never sees CPU
placement, peer progress, or any of the native timings in this file.
"""
import argparse
import contextlib
from fractions import Fraction
from itertools import permutations
import json
import os
from pathlib import Path
import re
import select
from statistics import median
import subprocess
import sys
import tempfile

from . import benchmark, default_model as model, revision, vector_reuse, vector_sweep, vector_update
from collect import require, uint

ARCHIVE = model.HERE / "vector-host.json.gz"
PANELS = (vector_update, vector_reuse, vector_sweep)
ORDERS = tuple(permutations(("alone", "other", "sibling")))
# One task hashes the same 1 MiB buffer until the control pipe closes.
# Report its actual process CPU time so an idle peer is detectable.
PEER = """
import hashlib, os, select, sys, time
os.sched_setaffinity(0, {int(sys.argv[1])})
block = bytes(1 << 20)
start = time.process_time_ns()
print("ready", flush=True)
chunks = 0
while not select.select([0], [], [], 0)[0]:
    hashlib.sha256(block).digest()
    chunks += 1
print(chunks, time.process_time_ns() - start)
"""


def specs():
    return {p.ARCHIVE.stem.split(".")[0]: list(p.cases()) for p in PANELS}


def schedule():
    cases = [(panel, row["case"]) for panel, rows in specs().items() for row in rows]
    for i, order in enumerate(ORDERS):
        yield i, order, cases[::-1] if i & 1 else cases


def cpu_ranges(value):
    """Parse Linux thread_siblings_list without expanding CPU ranges."""
    require(isinstance(value, str) and re.fullmatch(r"[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*", value),
            "invalid CPU list")
    groups = []
    for item in value.split(","):
        lo, _, hi = item.partition("-")
        a, b = int(lo), int(hi or lo)
        require(a <= b and (not groups or a > groups[-1][1]), "invalid CPU range")
        groups.append((a, b))
    return groups


def topology(cpu):
    return (Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list")
            .read_text().strip())


@contextlib.contextmanager
def load(cpu, report):
    if cpu is None:
        yield
        return
    with subprocess.Popen([sys.executable, "-B", "-c", PEER, str(cpu)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            require(select.select([proc.stdout], [], [], 10)[0] and proc.stdout.readline() == "ready\n"
                    and os.sched_getaffinity(proc.pid) == {cpu},
                    "peer affinity failed")
            yield
        finally:
            proc.stdin.close()
            try:
                require(proc.wait(timeout=10) == 0, "peer failed")
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        report["chunks"], report["peer_ns"] = map(int, proc.stdout.read().split())


def capture(cpu, sibling, other, work):
    original = os.sched_getaffinity(0)
    require(len({cpu, sibling, other}) == 3 and {cpu, sibling, other} <= original
            and topology(cpu) == topology(sibling) != topology(other), "bad peer placement")
    host = benchmark.overhead.host_identity(cpu)
    placement = dict(alone=None, sibling=sibling, other=other)
    meta = dict(cpu=cpu, placement=placement, siblings=topology(cpu), separate=topology(other),
                model=host["cpu"]["model name"], kernel=host["kernel"],
                reference=model.fingerprint(specs()), peer=model.fingerprint(PEER))
    files = {}
    for panel in PANELS:
        files.update(panel.build(work))
    require(len(files) == 88, "changed vector cases")
    try:
        os.sched_setaffinity(0, {cpu})
        rows = []
        for trial, order, group in schedule():
            for arm in order:
                block = dict(trial=trial, arm=arm, times=[])
                with load(placement[arm], block):
                    for _, name in group:
                        measured = benchmark.measure(name, files[name], "native", None, {}, False)
                        block["times"].append([name, measured["cpu_ns"], measured["wall_ns"]])
                require(os.sched_getaffinity(0) == {cpu}, "changed runner affinity")
                rows.append(block)
    finally:
        os.sched_setaffinity(0, original)
    return dict(meta=meta, rows=rows)


def validate(data):
    require(isinstance(data, dict) and set(data) == {"meta", "rows"} and isinstance(data["rows"], list),
            "wrong native capture fields")
    meta = data["meta"]
    fields = {"cpu", "placement", "siblings", "separate", "model", "kernel", "reference", "peer"}
    require(isinstance(meta, dict) and set(meta) == fields
            and all(isinstance(meta[k], str) and meta[k].strip() for k in ("model", "kernel"))
            and meta["peer"] == model.fingerprint(PEER) and meta["reference"] == model.fingerprint(specs()),
            "changed host or inputs")
    place = meta["placement"]
    require(isinstance(place, dict) and set(place) == set(ORDERS[0]) and place["alone"] is None,
            "invalid placement")
    cpus = [uint(c, "CPU") for c in (meta["cpu"], place["sibling"], place["other"])]
    local, remote = cpu_ranges(meta["siblings"]), cpu_ranges(meta["separate"])
    require(len(set(cpus)) == 3 and all(any(a <= c <= b for a, b in local) for c in cpus[:2])
            and any(a <= cpus[2] <= b for a, b in remote)
            and all(b < x or y < a for a, b in local for x, y in remote), "inconsistent CPU topology")
    runs = {}
    schedule_rows = ((trial, arm, group) for trial, order, group in schedule() for arm in order)
    for (trial, arm, group), row in zip(schedule_rows, data["rows"], strict=True):
        keys = {"trial", "arm", "times"}
        if arm != "alone":
            keys.update(("chunks", "peer_ns"))
        require(isinstance(row, dict) and set(row) == keys and uint(row["trial"], "trial") == trial
                and row["arm"] == arm and isinstance(row["times"], list), "wrong placement order or fields")
        if arm != "alone":
            require(0 < uint(row["chunks"], "chunks") <= uint(row["peer_ns"], "peer time"), "idle peer")
        for (panel, name), sample in zip(group, row["times"], strict=True):
            require(isinstance(sample, list) and len(sample) == 3 and sample[0] == name
                    and uint(sample[1], "native") > 0 and uint(sample[2], "wall") > 0, "wrong native sample")
            runs.setdefault((panel, name), {}).setdefault(arm, []).append(sample[1])
    return runs


def medians(data):
    # The middle two times can differ by an odd number of nanoseconds.
    return {k: {arm: median(map(Fraction, times)) for arm, times in row.items()}
            for k, row in validate(data).items()}


def minimum_worst(a, b):
    """Smallest worst relative error for one whole-nanosecond estimate."""
    # The two errors are equal at the harmonic mean. Check both neighbors
    # to enforce the predictor's rounding unit even at exact thresholds.
    lo = (2 * a * b) // (a + b)
    return min(max(Fraction(abs(ns - t), t) for t in (a, b)) for ns in (lo, lo + 1))


def score(data):
    native = medians(data)
    panels = {}
    for name in [*specs(), "all"]:
        rows = [z for (key, _), z in native.items() if name in ("all", key)]
        ratios = [z["sibling"] / z["alone"] for z in rows]
        errors = [minimum_worst(z["alone"], z["sibling"]) for z in rows]
        panels[name] = dict(n=len(rows), median_sibling_ratio=round(float(median(ratios)), 4),
                            median_other_ratio=round(float(median(z["other"] / z["alone"] for z in rows)), 4),
                            min_ratio=round(float(min(ratios)), 4), max_ratio=round(float(max(ratios)), 4),
                            median_min_worst_pct=round(float(100 * median(errors)), 4),
                            max_min_worst_pct=round(float(100 * max(errors)), 4),
                            incompatible_20pct=sum(5 * e > 1 for e in errors),
                            incompatible_30pct=sum(10 * e > 3 for e in errors))
    return dict(authority="diagnostic_only", meta=data["meta"], panels=panels,
                launches=sum(len(t["times"]) for t in data["rows"]))


def score_predictions(data, panels):
    """Compare the same two frozen predictions against each placement."""
    native = medians(data)
    inputs = specs()
    require(isinstance(panels, dict) and panels.keys() == inputs.keys(), "wrong vector prediction groups")
    estimates = {}
    for name, cases in inputs.items():
        require(isinstance(panels[name], dict) and isinstance(panels[name].get("cases"), list),
                "missing vector predictions")
        for spec, row in zip(cases, panels[name]["cases"], strict=True):
            require(isinstance(row, dict) and model.exact_object({k: row.get(k) for k in spec}, spec),
                    "different vector input")
            estimates[name, spec["case"]] = {k: uint(row.get(k + "_ns"), "prediction")
                                             for k in ("before", "current")}

    def errors_for(panel, placement, arm):
        placements = ("alone", "sibling") if placement == "both" else (placement,)
        errors = [max(abs(estimates[k][arm] / times[p] - 1) for p in placements)
                  for k, times in native.items() if panel in ("all", k[0])]
        return dict(n=len(errors), median_pct=round(float(100 * median(errors)), 4),
                    worst_pct=round(float(100 * max(errors)), 4),
                    within_20=sum(5 * e <= 1 for e in errors), within_30=sum(10 * e <= 3 for e in errors))

    return {name: {p: {k: errors_for(name, p, k) for k in ("before", "current")} for p in (*ORDERS[0], "both")}
            for name in [*inputs, "all"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--capture", action="store_true")
    for name in ("cpu", "sibling", "other"):
        parser.add_argument("--" + name, type=int)
    args = parser.parse_args()
    if args.capture:
        if args.archive.exists() or None in (args.cpu, args.sibling, args.other):
            parser.error("use a new archive and specify --cpu, --sibling and --other")
        with tempfile.TemporaryDirectory() as tmp:
            data = capture(args.cpu, args.sibling, args.other, Path(tmp))
    else:
        data = revision.read(args.archive)
    result = score(data)
    if args.capture:
        revision.write(args.archive, data)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
