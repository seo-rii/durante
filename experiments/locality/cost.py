#!/usr/bin/env python3
"""Compare native and metered costs, or cross both clock settings on one CPU."""
import argparse
import gzip
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
from statistics import median
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from experiments.locality import benchmark, default_model, native_panel, score_native

ORDERS = tuple(permutations(benchmark.ARMS))
DURATION_GROUPS = ("under_10ms", "10_to_under_100ms", "at_least_100ms")


def schedule(clock):
    if clock == "both":
        # Four Williams sequences. Each version/clock pair occupies each
        # position once and follows every other pair exactly once per case.
        arms = (("v14", False), ("v15", False), ("v14", True), ("v15", True))
        return tuple(tuple(arms[(i + j) % 4] for j in (0, 1, 3, 2)) for i in range(4))
    native_panel.check(type(clock) is bool, "invalid clock setting")
    return tuple(tuple((arm, clock) for arm in order) for order in ORDERS)


def selected(client=None, *, expanded=False):
    """One high-tier input per solver, or the entire balanced 80-case panel."""
    original = default_model.read_model()["engine"]
    identity = original.copy()
    if client == default_model.NEW_CLIENT:
        identity["client"] = client
    if expanded:
        clients, panel = default_model.capture(HERE / "native216.jsonl", "native")
        native_panel.check(clients == original, "changed original clients")
        rows = [r for r in panel if r["panel"] == "expanded"]
        native_panel.check(len(rows) == 80 and len({r["binary_sha256"] for r in rows}) == 10,
                           "unexpected expanded panel")
        return identity, rows
    rows = []
    for group, file in (("fresh", "fresh128.jsonl"), ("atlas", "atlas512.jsonl")):
        clients, panel = default_model.capture(HERE / file, group)
        top = max(r["tier"] for r in panel)
        native_panel.check(clients == original, "changed original clients")
        chosen = {}
        for row in panel:
            if row["tier"] == top:
                chosen.setdefault(row["problem"], row)
        rows.extend(chosen.values())
    native_panel.check(len(rows) == len({r["binary_sha256"] for r in rows}) == 40, "unexpected solvers")
    return identity, rows


def capture(args):
    identity, rows = selected(benchmark.sha(args.client.read_bytes()), expanded=bool(args.expanded))
    native_panel.check(args.cpu in os.sched_getaffinity(0), "unavailable CPU")
    native_panel.check(int(Path("/proc/self/personality").read_text(), 16) & 0x40000, "use setarch -R")
    runtime = args.drrun.resolve().parents[1]
    tools = dict(drrun=args.drrun, v14=args.v14, client=args.client, core=runtime / "lib64/release/libdynamorio.so")
    native_panel.check({k: benchmark.sha(path.read_bytes()) for k, path in tools.items()} == identity,
                       "mismatched installation")
    sources = {k: native_panel.registrations(args, k) for k in {r["panel"] for r in rows}}
    host = benchmark.overhead.host_identity(args.cpu)
    meta = dict(cpu=args.cpu, model=host["cpu"]["model name"], kernel=host["kernel"],
                aslr_disabled=True, clock="both" if args.both_clocks else not args.no_clock,
                client_options=benchmark.CLIENT, identity=identity)
    if args.expanded:
        meta["panel"] = "expanded"
    orders = schedule(meta["clock"])
    observations = []
    os.sched_setaffinity(0, {args.cpu})
    benchmark.overhead.MAX_CAPTURE = 2 << 20
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clients = {"v14": work / "v14.so", "v15": work / "v15.so"}
        shutil.copyfile(args.v14, clients["v14"])
        shutil.copyfile(args.client, clients["v15"])
        for trial in range(len(orders)):
            for index, row in enumerate(rows):
                group, name = row["panel"], row["case"]
                spec = sources[group][name]
                folder = args.expanded
                if group == "fresh":
                    folder = args.fresh / "panel/wires"
                elif group == "atlas":
                    folder = args.atlas / spec["algorithm_bank"] / "wires"
                packet = (folder / (name + ".json.gz")).read_bytes()
                case = native_panel.unpack(packet, spec, work / "Main")
                for arm, live in orders[(trial + index) % len(orders)]:
                    result = benchmark.measure(name, case, arm, args.drrun, clients, live, timeout=900)
                    if args.both_clocks:
                        result["clock"] = live
                    observations.append(result)
    return dict(meta=meta, rows=observations)


def clock_counters(cases, costs):
    """Compare application work with and without the shared page.

    Check repeatability of each setting before attributing a difference
    to the setting. The signed delta is live minus plain.
    """
    model = default_model.read_model()
    result = {}
    for language in ("CPP20", "RUST2024"):
        group = [pairs for case, pairs in zip(cases, costs, strict=True) if case["language"] == language]
        result[language] = {}
        for arm in ("v14", "v15"):
            fields = list(score_native.BASE)
            if arm == "v15":
                fields.extend(("locality", "activity", *score_native.REP_FIELDS))
            stable = []
            for pairs in group:
                plain, live = pairs[arm, False], pairs[arm, True]
                if all(row[k] == runs[0][k] for runs in (plain, live) for row in runs[1:] for k in fields):
                    stable.append((plain[0], live[0]))
            stats = dict(n=len(group), repeatable=len(stable),
                         same_across_clocks=sum(all(a[k] == b[k] for k in fields) for a, b in stable))
            if stable:
                changes = [b["instructions"] - a["instructions"] for a, b in stable]
                stats.update(instruction_difference=[min(changes), median(changes), max(changes)],
                             same_rep=sum(a["movs_bytes"] == b["movs_bytes"] and a["stos_bytes"] == b["stos_bytes"]
                                          for a, b in stable))
                if arm == "v15":
                    def estimate(row):
                        return default_model.estimate_ns(default_model.features(row), model)

                    differences = [abs(estimate(b) / estimate(a) - 1) * 100 for a, b in stable]
                    stats.update(median_price_difference_pct=round(median(differences), 4),
                                 max_price_difference_pct=round(max(differences), 4))
            result[language][arm] = stats
    return result


def score(data):
    meta = data["meta"]
    expanded = meta.get("panel") == "expanded"
    identity, cases = selected(meta["identity"].get("client"), expanded=expanded)
    clock = meta["clock"]
    orders = schedule(clock)
    native_panel.check(("panel" not in meta or expanded)
                       and type(meta["cpu"]) is int and meta["cpu"] >= 0
                       and (clock is True or expanded) and meta["identity"] == identity and meta["aslr_disabled"] is True
                       and meta["client_options"] == ["-rep_bytes"], "unexpected settings")
    native_panel.check(len(data["rows"]) == len(cases) * len(orders) * len(orders[0]), "incomplete capture")
    base = {"case", "arm", "cpu_ns", "wall_ns"}
    if clock == "both":
        base.add("clock")
    exact = base.union(score_native.BASE)
    fields = {"native": base, "v14": exact, "v15": exact | {"locality", "activity"}}
    if identity["client"] == default_model.NEW_CLIENT:
        fields["v15"].update(score_native.REP_FIELDS)
    costs = [{k: [] for k in orders[0]} for _ in cases]
    observations = iter(data["rows"])
    for trial in range(len(orders)):
        for index, case in enumerate(cases):
            for arm, live in orders[(trial + index) % len(orders)]:
                row = next(observations)
                native_panel.check(set(row) == fields[arm], "unexpected measurements for " + arm)
                native_panel.check(row["case"] == case["case"] and row["arm"] == arm
                                   and row.get("clock", clock) is live, "wrong case or order")
                native_panel.check(all(type(row[k]) is int and 0 < row[k] < 2**64 for k in ("cpu_ns", "wall_ns")),
                                   "invalid cost")
                if arm == "v15":
                    default_model.features(row)
                elif arm == "v14":
                    native_panel.check(all(type(row[k]) is int and 0 <= row[k] < 2**64 for k in score_native.BASE)
                                       and row["instructions"] > 0, "invalid v14 counters")
                costs[index][arm, live].append(row)

    def timing(group, field, before, after):
        medians = [{arm: median(row[field] for row in rows) for arm, rows in costs.items()}
                   for _, costs in group]
        a, b = (sum(m[key] for m in medians) for key in (before, after))
        trials = [sum(c[after][i][field] for _, c in group) / sum(c[before][i][field] for _, c in group)
                  for i in range(len(orders))]
        ratios = [c[after] / c[before] for c in medians]
        # Several sizes can share one expensive solver.
        omitted = [(b - c[after]) / (a - c[before]) for c in medians]
        by_solver = {}
        for (case, _), values in zip(group, medians, strict=True):
            sample = by_solver.setdefault(case["binary_sha256"], [0, 0])
            sample[0] += values[before]
            sample[1] += values[after]
        missing_solver = [(b - y) / (a - x) for x, y in by_solver.values()]
        result = {"n": len(group), "per_case_median": round(median(ratios), 4),
                  "faster": sum(v < 1 for v in ratios),
                  "omit_one_range": [round(min(omitted), 4), round(max(omitted), 4)],
                  "omit_solver_range": [round(min(missing_solver), 4), round(max(missing_solver), 4)],
                  "round_ratios": [round(r, 4) for r in trials]}
        if clock == "both":
            return dict(result, ratio=round(b / a, 4))
        native = sum(c["native", clock] for c in medians)
        return dict(result, v14_over_native=round(a / native, 4), v15_over_native=round(b / native, 4),
                    v15_over_v14=round(b / a, 4),
                    sum_case_medians_ms=dict(native=round(native / 1e6, 3), v14=round(a / 1e6, 3),
                                             v15=round(b / 1e6, 3)))

    def summary(keep):
        group = [(r, c) for r, c in zip(cases, costs, strict=True) if keep(r)]

        def compare(before, after):
            return {**timing(group, "cpu_ns", before, after),
                    "elapsed": timing(group, "wall_ns", before, after)}

        if clock == "both":
            return {"plain_v15_over_v14": compare(("v14", False), ("v15", False)),
                    "live_v15_over_v14": compare(("v14", True), ("v15", True)),
                    "v14_live_over_plain": compare(("v14", False), ("v14", True)),
                    "v15_live_over_plain": compare(("v15", False), ("v15", True))}
        return compare(("v14", clock), ("v15", clock))

    result = {"all": summary(lambda _: True), "cpp": summary(lambda r: r["language"] == "CPP20"),
              "rust": summary(lambda r: r["language"] == "RUST2024"),
              "single_thread": summary(lambda r: r["problem"] not in
                                       ("parallel-divisor-interval", "concurrent-shard-aggregation"))}
    # Group on the previous native references, independently of the host
    # timings being compared. The same partition works for the four-arm
    # crossover, which does not have an uninstrumented arm.
    def duration(row):
        ns = median(row["gce_samples_ns"])
        return DURATION_GROUPS[0 if ns < 10_000_000 else 1 if ns < 100_000_000 else 2]

    for label in DURATION_GROUPS:
        result[label] = summary(lambda r: duration(r) == label)
    if clock == "both":
        result["counter_comparison"] = clock_counters(cases, costs)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--archive", type=Path, default=HERE / "cost.json.gz")
    parser.add_argument("--capture", action="store_true")
    clocks = parser.add_mutually_exclusive_group()
    clocks.add_argument("--no-clock", action="store_true", help="omit the live page during expanded capture")
    clocks.add_argument("--both-clocks", action="store_true", help="cross both v14/v15 clock settings on one CPU")
    for name in ("fresh", "atlas", "expanded", "aonohako", "client", "v14", "drrun"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.archive.exists() or not all((args.client, args.v14, args.drrun)):
            parser.error("supply a new archive, both clients and the launcher")
        if args.expanded:
            if not args.aonohako or args.atlas or args.fresh:
                parser.error("supply --expanded with --aonohako only")
        elif args.no_clock or args.both_clocks or not all((args.fresh, args.atlas)):
            parser.error("supply --fresh and --atlas with the clock, or --expanded with --aonohako")
        data = capture(args)
    else:
        if args.no_clock or args.both_clocks or args.expanded:
            parser.error("use --capture to choose the panel and clock setting")
        data = json.loads(gzip.decompress(args.archive.read_bytes()), object_pairs_hook=default_model.unique)
    result = score(data)
    if args.capture:
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps(result, indent=2))
