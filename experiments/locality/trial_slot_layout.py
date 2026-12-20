"""Measure how much of the cost of scattering identical updates reaches the worker clock."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
import json

from . import (default_model as model, device_metrics, keyslots, trial_candidate as candidate,
               trial_change_ratios, trial_keyslots as panel, trial_submissions,
               trial_v15r1 as worker)
from .device_votes import TLE
from collect import require


def compare(dense, spread, clocks):
    """Use two native runs per CPU and the first prediction on each CPU. Equality is a tie."""
    def four(seq):
        return (isinstance(seq, (list, tuple)) and len(seq) == 4 and all(type(n) is int and n > 0 for n in seq))

    require(four(dense) and four(spread) and isinstance(clocks, dict) and clocks, "invalid layout times")
    native = [Fraction(sum(spread[i:i+2]), sum(dense[i:i+2])) for i in (0, 2)]
    pooled = Fraction(sum(spread), sum(dense))
    gap = Fraction(5, 4)
    slower = "spread" if min(native) >= gap else "dense" if max(native) <= 1 / gap else None
    clients = {}
    for name, pair in clocks.items():
        require(isinstance(name, str) and name.strip() and isinstance(pair, (tuple, list)) and len(pair) == 2
                and all(map(four, pair)), "invalid layout estimates")
        a, b = pair
        ratios = [Fraction(b[i], a[i]) for i in (0, 2)]
        order = threshold = None
        if slower:
            smallest = min(ratios) if slower == "spread" else 1 / max(ratios)
            order, threshold = smallest > 1, smallest >= gap
        error = max(device_metrics.factor(r, pooled) for r in ratios)
        clients[name] = dict(ratios=list(map(float, ratios)), order=order, threshold=threshold, error=float(error))
    return dict(ratio=float(pooled), native_ratios=list(map(float, native)), slower=slower, clients=clients)


def splits(dense, spread, votes, readings, deadlines):
    """Keep the thresholds where only one mapping actually passed."""
    rows = []
    for ms in deadlines:
        actual = [trial_submissions.reference([votes[k, ms]]) for k in (dense, spread)]
        if None in actual or actual[0] == actual[1]:
            continue
        matches = {}
        for name, estimates in readings.items():
            matches[name] = sum(all((estimates[k][i] > ms * 1_000_000) == (v == TLE)
                                    for k, v in zip((dense, spread), actual, strict=True)) for i in range(4))
        rows.append(dict(ms=ms, timeout="dense" if actual[0] == TLE else "spread", correct_out_of_four=matches))
    return rows


def overlap(dense, spread):
    """Match complete report digests without reusing a measurement from either side."""
    require(len(dense) == len(spread) == 4, "missing report digest")
    a, b = Counter(dense), Counter(spread)
    return dict(shared_reports=sum((a & b).values()), one_report=len(a | b) == 1)


def score():
    frozen = model.read_model()
    groups, cost, installed = candidate.acquire(frozen, [worker.KEYSLOTS], history=False)
    batch = groups["keyslots"]
    specs = panel.cases()
    captures = {cpu: panel.read(cpu) for cpu in panel.PANEL.cpus}
    cohorts, targets, readings, votes, times = candidate.compare_panel(groups, panel.PANEL, specs, captures, frozen)
    names = cohorts["keyslots"]
    native = {problem + "/" + case: [t for cpu in pair for t in cpu[1:]]
              for (problem, case), pair in batch["finishes"].items()}
    require(names == {s["name"] for s in specs} == set(native)
            and {n: sum(ts) for n, ts in native.items()} == targets, "missing layout control")
    summary = candidate.summarize(names, targets, readings, votes, times)
    summary["methods"] = trial_change_ratios.summarize(names, native, readings)
    require(summary["cost"]["metered_cpu_ns"]["installed"] == cost["metered_cpu_ns"], "different worker cost")

    # Each direct run has its own native controls. Keep these separate
    # from the Aonohako references, even on the same physical machine.
    local = defaultdict(list)
    counters = {arm: defaultdict(list) for arm in readings}
    reports = defaultdict(list)
    for cpu in candidate.WORKER_CPUS:
        raw = worker.read("keyslots", cpu)["rows"]
        for receipt, r in zip(raw, installed[cpu], strict=True):
            require(receipt["request_sha256"] == r["packet"], "different installed receipt order")
            reports[r["case"]].append(model.fingerprint(receipt["result"]["work_measurement"]))
            work = model.features(r)
            counters["installed"][r["case"]].append([work["instructions"], work["regions"]])
    for capture in captures.values():
        for row in capture["rows"]:
            if row["arm"] == "native":
                local[row["case"]].append(row["cpu_ns"])
            else:
                work = model.features(dict(row, arm="v15"))
                counters[row["arm"]][row["case"]].append([work["instructions"], work["regions"]])
    require(all(len(local[k]) == 16 and all(len(c[k]) == 4 for c in counters.values()) for k in names),
            "missing layout readings")
    rows = []
    for build, active in product(keyslots.BUILDS, keyslots.SIZES):
        a, b = (f"keyslots/{build}/{active}/{order}" for order in keyslots.ORDERS)
        row = compare(native[a], native[b], {arm: (v[a], v[b]) for arm, v in readings.items()})
        row.update(build=build, active=active, dense_ns=native[a], spread_ns=native[b],
                   **overlap(reports[a], reports[b]),
                   direct_native_ratios=[sum(local[b][i:i+8]) / sum(local[a][i:i+8]) for i in (0, 8)],
                   splits=splits(a, b, votes, readings, batch["deadlines"]))
        for arm, values in readings.items():
            row["clients"][arm].update(dense_ns=values[a], spread_ns=values[b],
                                       dense_counts=counters[arm][a], spread_counts=counters[arm][b])
        rows.append(row)
    clear = [row for row in rows if row["slower"]]
    divided = [item for row in rows for item in row["splits"]]
    # At a split every disjoint pair of identical observations forces at
    # least one error for any deterministic function of report and limit.
    floor = dict(readings=sum(row["shared_reports"] * len(row["splits"]) for row in rows),
                 unanimous=sum(len(row["splits"]) for row in rows if row["one_report"]))
    counts = {k: dict(order=sum(row["clients"][k]["order"] for row in clear),
                      threshold=sum(row["clients"][k]["threshold"] for row in clear),
                      split_correct=sum(s["correct_out_of_four"][k] == 4 for s in divided))
              for k in readings}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=candidate.CLIENTS,
                registration=panel.registrations(), model_sha256=model.FROZEN_SHA256, server=worker.SERVER,
                requests=worker.SLOT_SET.registration, worker_cpus=candidate.WORKER_CPUS, direct_cpus=panel.PANEL.cpus,
                native_launches=6 * len(votes), worker_receipts=cost["receipts"],
                direct_launches=sum(len(v["rows"]) for v in captures.values()), summary=summary,
                pairs=len(rows), clear=len(clear), splits=len(divided), error_floor=floor, counts=counts, layouts=rows)


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
