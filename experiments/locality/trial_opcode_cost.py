"""Measure one integer opcode table on four problems with matched native controls."""
from dataclasses import replace
import json

from . import (default_model as model, trial_counters, trial_entry_cost as cost,
               trial_stride_pairs as study)
from collect import require


ARCHIVE = "opcode-cost.json.gz"
PIN = "6e22337bef30a6e771cf9033f194a90a7efd7bf967d15b42f7a86d680d0e9ee5"
CLIENTS = dict(base=study.CLIENTS["plus"], plus="22fafeaa3468f5e25374713e3e6104465d29d6bc8b87c30ecc0fe5932e9a1eda")
CPUS = (4, 6)
GROUPS = ("price-flow", "depot-zone")


def checked(data):
    """Keep the rounds and CPU positions intact when joining the two disjoint schedules."""
    require(isinstance(data, dict) and data.keys() == set(GROUPS), "different opcode cost schedules")
    frozen, hosts, seen = model.read_model(), set(), set()
    combined = [{cpu: {} for cpu in CPUS} for _ in range(2)]
    groups = {}
    for key in GROUPS:
        panel, specs = replace(study.PANELS[key], clients=CLIENTS), study.cases(key)
        require(panel.cpus == CPUS and panel.native_each_side == 4 and len(specs) == 64,
                "different opcode cost controls")
        groups[key] = cost.checked_rounds(data[key], panel, specs, frozen, hosts, seen)
        for total, batch in zip(combined, groups[key], strict=True):
            for cpu in CPUS:
                require(total[cpu].keys().isdisjoint(batch[cpu]), "duplicate opcode cost case")
                total[cpu].update(batch[cpu])
    require(len(hosts) == 1 and len(seen) == 6144, "different opcode cost coverage")
    return dict(groups, overall=combined)


def score():
    rounds = checked(trial_counters.pinned(ARCHIVE, PIN))
    reports = {}
    for key, runs in rounds.items():
        report = {name: cost.summarize(batch, CLIENTS, cpus=CPUS, breakdown=True)
                  for name, batch in (("first", runs[:1]), ("second", runs[1:]), ("combined", runs))}
        report["combined"]["native_bands"] = cost.native_bands(runs, CPUS)
        reports[key] = report
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                model_sha256=model.FROZEN_SHA256, clients=CLIENTS, cpus=CPUS, cases=128,
                registrations={k: study.PANELS[k].registration for k in GROUPS},
                metered_launches=2048, native_controls=4096, deadlines_ms=[1 << bit for bit in range(12)],
                bootstrap=dict(draws=cost.DRAWS, seed=cost.SEED), comparisons=reports)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
