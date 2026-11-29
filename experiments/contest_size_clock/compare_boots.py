"""Compare equally weighted cell medians and fixed forecasts across independently verified boots."""
import argparse
import json
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.contest_size_clock.replay import HERE, encoded, replay


def compare(primary, repeat):
    assert primary["models"] == repeat["models"]
    by_key = [{(c["problem"], c["size"], c["solver"]): c for c in r["cells"]} for r in (primary, repeat)]
    assert by_key[0].keys() == by_key[1].keys() and len(by_key[0]) == 18
    agreement = {name: {"both_within": 0, "one_within": 0, "neither_within": 0} for name in primary["overall"]}
    per_cell = []
    for key in sorted(by_key[0]):
        p, r = [index[key] for index in by_key]
        assert p["case"] == r["case"] and p["features"].keys() == r["features"].keys()
        changed = [k for k in p["features"] if median(p["features"][k]) != median(r["features"][k])]
        per_cell.append({"case": p["case"], "solver": p["solver"], "changed_median_counters": changed,
                         "same_work": p["forecast_ns"]["connectivity"] == r["forecast_ns"]["connectivity"],
                         "native_median_ratio": r["median_native_ns"] / p["median_native_ns"]})
        for name, tally in agreement.items():
            passed = sum(abs(c["error"][name]) <= .2 for c in (p, r))
            tally[("neither_within", "one_within", "both_within")[passed]] += 1

    growth = {}
    for problem, _, solver in by_key[0]:
        if solver in growth:
            continue
        samples = {}
        for label, index in zip(("primary","repeat"), by_key):
            small, large = (index[problem, s, solver] for s in ("small", "large"))
            samples[label] = {"native": large["median_native_ns"]/small["median_native_ns"],
                              "work": large["forecast_ns"]["connectivity"]/small["forecast_ns"]["connectivity"]}
        growth[solver] = samples
    ratios = [c["native_median_ratio"] for c in per_cell]
    return {"cells": per_cell, "agreement": agreement, "small_to_large": growth,
            "unchanged_counter_vectors": sum(not c["changed_median_counters"] for c in per_cell),
            "unchanged_work": sum(c["same_work"] for c in per_cell),
            "native_median_ratios": {"min": min(ratios), "median": median(ratios), "max": max(ratios)}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--previous-payload", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    archives = [HERE/"evidence"/part/"cloud.json" for part in ("", "repeat")]
    receipts = [json.loads(path.read_bytes()) for path in archives]
    assert len({c["raw"]["boot_sha256"] for c in receipts}) == 2
    assert len({c["independent_cleanup"]["name"] for c in receipts}) == 2
    assert receipts[0]["registration"]["payload_sha256"] == receipts[1]["registration"]["payload_sha256"]
    studies = [replay(args.payload, args.previous_payload, repeat=flag) for flag in (False, True)]
    for fname, result in zip(("results.json", "repeat-results.json"), studies):
        assert (HERE / fname).read_bytes() == encoded(result)
    report = encoded(compare(*studies))
    path = HERE / "comparison.json"
    if args.write:
        path.write_bytes(report)
    else:
        assert path.read_bytes() == report
    print("Reproduced both boots, 180 native times, 108 terminal/live records and all 18 paired cells.")
