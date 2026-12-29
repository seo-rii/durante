"""Isolate a fixed stack spill and unchecked and checked in-place table lookups."""
import argparse
import json

from . import (default_model as model, trial_counters, trial_entry_cost as cost, trial_ready_results as ready,
               trial_stride_pairs as previous, trial_stride_results as stride, trial_terminal_results as terminal)
from collect import require


SPILL = "74468896398067449b588140ee313596fdb5e6d22ebf345b27a282321979e28b"
REMAP = "59f967865167f10659d010cd15df4a0f3b775aaf6322b4e8e274110ff3b78a11"
GUARD = "c1bb67b2040332278e592d20bb5b7dc4304f26e4f428f7e448235d87002e3039"
PILOTS = {
    "spill": (("price-flow", "depot-zone"), (4, 6), dict(base=previous.CLIENTS["plus"], plus=SPILL),
              "a915294e3292890010ac01d977a790d1a9f81f9653700c5dd4c710afd659fd90"),
    "remap": (("ids-steps", "price-flow"), (1, 3), dict(base=SPILL, plus=REMAP),
              "eed7426a37f6263a484e638dcb678ac0d02561ce08535895c870f0ec79cbb784"),
    "guard": (("ids-steps", "price-flow"), (1, 3), dict(base=REMAP, plus=GUARD),
              "0fb7f2094f0d6d888ce0d0aa2b4a021f92ffcaf3bd7e347dd5bdf3c610dfe51d"),
}


def matched(keys):
    """Keep the worker evidence fixed, even when the pilot runs use other CPUs."""
    registrations = {key: previous.REGISTRATIONS[key] for key in keys}
    batches = tuple(study.BATCH for study in registrations.values())
    windows = [(plan, reader) for plan, reader in stride.WINDOWS
               if len(plan.BATCHES) == 1 and plan.BATCHES[0] in batches]
    meta, grids = ready.collect(previous, registrations, windows)
    require((meta["problems"], meta["cases"], meta["unique_streams"]) == (4, 128, 20_480),
            "different access pilot coverage")
    return meta, grids


def predictions(groups, cpus, grids):
    """Keep both repetitions on each CPU aligned across the inputs of a submission."""
    require(tuple(groups) == cpus and grids.keys() == {"original", "windows"}, "different access pilot order")
    names = set(grids["original"][0]["native"])
    require(all(batch.keys() == names for batch in groups.values()), "different access pilot cases")
    readings = {arm: {name: [row["worker_ns"] for cpu in cpus for row in groups[cpu][name][arm]]
                      for name in sorted(names)} for arm in ("base", "plus")}
    differences = terminal.differences(readings["base"], readings["plus"])
    reports = {}
    for key, (data, repeat) in grids.items():
        times = dict(installed=data["readings"]["installed"], **readings)
        reports[key] = ready.evaluate(dict(data, readings=times), repeat)
    return dict(differences=differences, grids=reports)


def score(name):
    require(name in PILOTS, "unknown access pilot")
    keys, cpus, clients, pin = PILOTS[name]
    data = trial_counters.pinned(f"{name}-pilot.json.gz", pin)
    rounds = cost.checked_groups(data, previous, keys, clients, cpus)
    meta, grids = matched(keys)
    return dict(meta, pilot=name, direct_cpus=cpus, clients=dict(installed=model.R1_CLIENT, **clients),
                metered_launches=2048, native_controls=4096,
                rounds=[predictions(group, cpus, grids) for group in rounds["overall"]],
                comparisons=cost.grouped_cost(rounds, clients, cpus))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", choices=tuple(PILOTS))
    print(json.dumps(score(parser.parse_args().pilot), indent=2, allow_nan=False))
