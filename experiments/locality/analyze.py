#!/usr/bin/env python3
"""Replay the locality controls and compare flags with archived native labels."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from time_features import nnls
from overhead import FIXTURES
if __package__:
    from .score_native import activity
else:
    from score_native import activity

ARMS = ("native", "v14", "v15")
LOADS = tuple(f"load_{order}_{bucket}" for order in ("adjacent", "scattered")
              for bucket in ("serial", "parallel"))
CONTROLS = (*LOADS, "startup", "loop", "rep")


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def evidence(cases):
    # Both studies used the same three input byte streams. Never score a
    # locally rebuilt binary against a timing label from a different ELF.
    files = {}
    for study, field in (("successor_locality", "payload"), ("successor_load_chain", "files")):
        for row in read(HERE.parent / study / "registration.json")[field]:
            key = row["file"]
            if key.startswith(("inputs/", "bin/")):
                require(files.setdefault(key, row["sha256"]) == row["sha256"], key)
    history = read(HERE.parent / "successor_load_chain/results.json")
    seen = set()
    for panel in ("archived", "first", "repeat"):
        for cell in history[panel]["cells"]:
            name = cell["solver"] + "_" + cell["input"]
            case = cases[name]
            require(case["binary"] == files["bin/" + cell["solver"]] and
                    case["stdin"] == files["inputs/" + cell["input"]], name + ": identity mismatch")
            seen.add(name)
            yield name, cell
    require(seen == set(cases) - set(CONTROLS), "unexpected successor cases")


def transfer(features, times):
    """Hold out all layouts of one solver, then group the related walks."""
    import numpy as np

    names = sorted(features)
    solvers = [name.rsplit("_", 1)[0] for name in names]
    cpu = np.array([times[name]["native"] / 1e6 for name in names])
    output = {}
    for grouped in (False, True):
        groups = np.array(["walks" if grouped and s in ("pointer", "walk1", "walk4") else s for s in solvers])
        scores = output["group_walks" if grouped else "by_solver"] = {}
        for model, keys in (("instructions", ("instructions",)),
                            ("combined", ("instructions", "far")),
                            ("separate", ("instructions", "serial_far", "parallel_far"))):
            x = np.array([[features[name][key] for key in keys] for name in names], dtype=float)
            predictions = np.empty_like(cpu)
            for group in sorted(set(groups)):
                train = groups != group
                # All preprocessing and fitting use training rows alone.
                scaled = x / np.maximum(1, x[train].max(axis=0))
                weights = nnls(scaled[train] / cpu[train, None], np.ones(train.sum()))
                predictions[~train] = scaled[~train] @ weights
            error = np.abs(predictions - cpu)
            scores[model] = {
                "within_10pct_or_5ms": int((error <= np.maximum(5, .10 * cpu)).sum()),
                "within_30pct_or_10ms": int((error <= np.maximum(10, .30 * cpu)).sum()),
                "median_abs_pct": round(float(np.median(error / cpu)) * 100, 2),
                "max_abs_pct": round(float((error / cpu).max()) * 100, 2),
                "worst": names[int((error / cpu).argmax())],
            }
    return output


def score(run):
    cases, meta = run["cases"], run["meta"]
    require(type(meta["repeats"]) is int and 1 <= meta["repeats"] <= 10, "invalid repetition count")
    repeats = range(meta["repeats"])
    rows = {(r["case"], r["repeat"], r["arm"]): r for r in run["rows"]}
    require(len(rows) == len(run["rows"]) and set(rows) == {
        (name, i, arm) for name in cases for i in repeats for arm in ARMS
    }, "duplicate, missing or unexpected execution")
    require(set(CONTROLS) <= set(cases), "missing controls")
    has_activity = any("activity" in row for row in rows.values())
    for row in rows.values():
        require(all(type(row[k]) is int and row[k] > 0 for k in ("cpu_ns", "wall_ns")),
                "invalid time")
        if row["arm"] != "native":
            require(all(type(row[k]) is int and 0 <= row[k] < 2**64
                        for k in ("instructions", "movs_bytes", "stos_bytes")) and row["instructions"] > 0,
                    "invalid work")
        if row["arm"] == "v15":
            observation = row["locality"]
            require(set(observation) == {"version", "serial_pairs", "serial_far", "parallel_pairs", "parallel_far"}
                    and all(type(v) is int and 0 <= v < 2**64 for v in observation.values()), "invalid sample")
            if has_activity:
                activity(row.get("activity"), serial_far=observation["serial_far"])
        else:
            require("locality" not in row and "activity" not in row, "unexpected sample")
    plan = read(HERE.parent / "successor_load_chain/protocol.json")

    def flagged(sample, bucket):
        pairs = sample[bucket + "_pairs"]
        far = sample[bucket + "_far"]
        require(sample["version"] == 1 and 0 <= far <= pairs, "invalid locality")
        return pairs >= plan["minimum_pairs"] and far * plan["far_denominator"] >= pairs * plan["far_numerator"]

    def field(name, arm, key):
        return [rows[name, i, arm][key] for i in repeats]

    flags, times, drift, samples = {}, {}, {}, {}
    for name in cases:
        times[name] = {arm: median(field(name, arm, "cpu_ns")) for arm in ARMS}
        require(min(times[name].values()) > 0, name + ": invalid CPU time")
        differences = {}
        for key in ("instructions", "movs_bytes", "stos_bytes"):
            a, b = (field(name, arm, key) for arm in ("v14", "v15"))
            if len(set(a + b)) > 1:
                differences[key] = {"v14": a, "v15": b}
        if differences:
            drift[name] = differences
        if name in CONTROLS:
            require(not differences, name + ": work changed on fixed control")
            operations = (3 if meta["short"] else 33) * (1 << 21)
            expected = (19 * (1 << 21) + 46 + 6 * (operations // 4)
                        if name in LOADS else FIXTURES[name]["instructions"])
            rep = 128 * 65536 if name == "rep" else 0
            require(field(name, "v15", "instructions")[0] == expected and
                    field(name, "v15", "movs_bytes")[0] == field(name, "v15", "stos_bytes")[0] == rep,
                    name + ": wrong fixed work")
        observations = field(name, "v15", "locality")
        labels = {(flagged(s, "serial"), flagged(s, "parallel")) for s in observations}
        require(len(labels) == 1, name + ": unstable flag")
        flags[name] = labels.pop()
        samples[name] = {key: median(s[key] for s in observations)
                         for key in ("serial_pairs", "serial_far", "parallel_pairs", "parallel_far")}
        for s in observations:
            if name in LOADS:
                _, order, bucket = name.split("_")
                other = "serial" if bucket == "parallel" else "parallel"
                require(s[bucket + "_pairs"] >= plan["minimum_pairs"] and s[other + "_pairs"] == 0 and
                        (s[bucket + "_far"] == 0 if order == "adjacent" else flagged(s, bucket)),
                        name + ": wrong chain or distance")
            elif name in CONTROLS:
                require(s["serial_pairs"] == s["parallel_pairs"] == 0, name + ": unexpected chain")

    def cost(names):
        totals = {arm: sum(times[name][arm] for name in names) for arm in ARMS}
        ratios = [times[name]["v15"] / times[name]["v14"] for name in names]
        return {"sum_case_medians_ms": {k: round(v / 1e6, 3) for k, v in totals.items()},
                "v15_over_v14": round(totals["v15"] / totals["v14"], 4),
                "median_case_ratio": round(median(ratios), 4),
                "range_case_ratios": [round(min(ratios), 4), round(max(ratios), 4)]}

    costs = {"assembly": cost(LOADS), "all_controls": cost(CONTROLS)}
    forecasts = {}
    outcomes = {rule: Counter() for rule in ("previous", "either", "serial")}
    if meta["successor"] == "registered":
        successors = sorted(set(cases) - set(CONTROLS))
        costs["successors"] = cost(successors)
        for name, cell in evidence(cases):
            predictions = {"previous": cell["flag"], "either": any(flags[name]), "serial": flags[name][0]}
            for rule, predict in predictions.items():
                for exceeded in cell["native_over_limit"]:
                    outcomes[rule][("true_" if predict == exceeded else "false_") +
                                   ("positive" if predict else "negative")] += 1
        features = {name: dict(samples[name], instructions=median(field(name, "v15", "instructions")),
                               far=samples[name]["serial_far"] + samples[name]["parallel_far"])
                    for name in successors}
        forecasts = transfer(features, times)
    else:
        require(set(cases) == set(CONTROLS), "missing successor registration")
    return {"costs": costs, "work_variation": drift, "historical_96ms": outcomes, "local_transfer": forecasts,
            "serial_flags": sorted(n for n in cases if flags[n][0]),
            "parallel_flags": sorted(n for n in cases if flags[n][1]), "median_samples": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, nargs="?", default=HERE / "results.json")
    print(json.dumps(score(read(parser.parse_args().run)), indent=2))
