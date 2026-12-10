#!/usr/bin/env python3
"""Summarize one or more bench.py captures: CPU by arm and count agreement."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
from statistics import median

SHORT_NS = 30_000_000


def summarize(path, languages):
    capture = json.loads(gzip.open(path, "rt").read())
    cpu = defaultdict(lambda: defaultdict(list))
    counts = defaultdict(lambda: defaultdict(set))
    for row in capture["rows"]:
        cpu[row["case"]][row["arm"]].append(row["cpu_ns"])
        if row["arm"] != "native":
            counts[row["case"]][row["arm"]].add(row["instructions"])
    groups = defaultdict(lambda: defaultdict(int))
    ratios = defaultdict(list)
    for case, arms in cpu.items():
        native = median(arms["native"])
        group = "short" if native < SHORT_NS else "long"
        for name in (group, "all"):
            for arm, values in arms.items():
                groups[name][arm] += median(values)
        ratios[group].append(median(arms["candidate"]) / median(arms["baseline"]))
        ratios["all"].append(ratios[group][-1])
    agreement = defaultdict(lambda: [0, 0])
    offsets = {}
    for case, arms in counts.items():
        same = arms["baseline"] == arms["candidate"] and len(arms["baseline"]) == 1
        agreement[languages[case]][0 if same else 1] += 1
        if not same:
            offsets[case] = sorted(arms["candidate"])[0] - sorted(arms["baseline"])[0]
    result = {"meta": capture["meta"], "groups": {}, "counts": {}, "offsets": offsets}
    for name, total in groups.items():
        result["groups"][name] = {
            "cases": len(ratios[name]),
            "native_ms": round(total["native"] / 1e6, 1),
            "baseline_ms": round(total["baseline"] / 1e6, 1),
            "candidate_ms": round(total["candidate"] / 1e6, 1),
            "baseline_over_native": round(total["baseline"] / total["native"], 3),
            "candidate_over_native": round(total["candidate"] / total["native"], 3),
            "candidate_over_baseline": round(total["candidate"] / total["baseline"], 4),
            "median_case_ratio": round(median(ratios[name]), 4),
            "max_case_ratio": round(max(ratios[name]), 4),
        }
    for language, (same, different) in agreement.items():
        result["counts"][language] = {"identical": same, "different": different}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("captures", type=Path, nargs="+")
    args = parser.parse_args()
    languages = {case["case"]: case["language"] for case in json.loads((args.payload / "cases.json").read_text())}
    print(json.dumps({path.name: summarize(path, languages) for path in args.captures}, indent=1))


if __name__ == "__main__":
    main()
