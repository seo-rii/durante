#!/usr/bin/env python3
"""Replay five v14/v15 comparisons, alternating arm order at every repetition."""
import argparse
import gzip
import json
from pathlib import Path
from statistics import median

if __package__:
    from .score_native import BASE, HERE, load, validate
else:
    from score_native import BASE, HERE, load, validate


def replay(initial, repeats):
    meta, first = initial
    if len(repeats) != 4 or meta.get("reverse") or "v14" not in meta:
        raise ValueError("expected an initial paired capture and four more runs")
    _, first = validate(meta, first, "fresh")
    trials = [first]
    for i, (header, rows) in enumerate(repeats, 1):
        expected = dict(meta, reverse=True) if i % 2 else meta
        if header != expected:
            raise ValueError(f"repetition {i+1}: different client, host or order")
        _, ordered = validate(header, rows, "fresh")
        if ("activity" in first[0]) != ("activity" in ordered[0]):
            raise ValueError("different sampling capabilities")
        if any((a["first"] == b["first"]) != (i % 2 == 0) for a, b in zip(first, ordered)):
            raise ValueError(f"repetition {i+1}: wrong order")
        trials.append(ordered)
    cases = list(zip(*trials))
    # The eight-solver registration has one multi-threaded implementation.
    # Use the category only to report variability.
    threaded = [c for c in cases if c[0]["problem"] == "parallel-divisor-interval"]
    single = [c for c in cases if c[0]["problem"] != "parallel-divisor-interval"]
    if (len(single), len(threaded)) != (112, 16):
        raise ValueError("unexpected cohort")
    return {label: compare(group) for label, group in (
        ("all", cases), ("single_thread", single), ("multithread", threaded),
        ("largest_tier", [c for c in cases if c[0]["tier"] == 3]))}


def compare(cases):
    before = after = faster = 0
    varied = {"v14": [], "v15": [], "locality": [], "activity": [], "between_only": []}
    worst = 0.
    for group in cases:
        name = group[0]["case"]
        old = [r["v14"] for r in group]
        a = median(r["cpu_ns"] for r in old)
        b = median(r["cpu_ns"] for r in group)
        before += a
        after += b
        faster += b < a
        counts = {}
        for arm, runs in (("v14", old), ("v15", group)):
            counts[arm] = {tuple(r[k] for k in BASE) for r in runs}
            if len(counts[arm]) > 1:
                varied[arm].append(name)
        for key in ("locality", "activity"):
            if any(r.get(key) != group[0].get(key) for r in group):
                varied[key].append(name)
        if (all(len(v) == 1 for v in counts.values()) and counts["v14"] != counts["v15"]):
            varied["between_only"].append(name)
        all_counts = [w[0] for v in counts.values() for w in v]
        worst = max(worst, max(all_counts) / min(all_counts) - 1)
    ratios = [sum(r["cpu_ns"] for r in trial) / sum(r["v14"]["cpu_ns"] for r in trial)
              for trial in zip(*cases)]
    return {"n": len(cases), "v14_ms": round(before / 1e6, 3), "v15_ms": round(after / 1e6, 3),
            "ratio": round(after / before, 4), "faster": faster,
            "single_round_ratios": [round(x, 4) for x in ratios],
            "max_instruction_range_pct": round(worst * 100, 5), "varied": varied}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=Path, default=HERE / "fresh128.jsonl")
    parser.add_argument("--more", type=Path, nargs=4, help="pack the four additional captures")
    parser.add_argument("--archive", type=Path, default=HERE / "repeats.json.gz")
    args = parser.parse_args()
    if args.more:
        repeats = [load(path, "fresh") for path in args.more]
    else:
        repeats = json.loads(gzip.decompress(args.archive.read_bytes()))
    result = replay(load(args.first, "fresh"), repeats)
    if args.more:
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(json.dumps(repeats, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
