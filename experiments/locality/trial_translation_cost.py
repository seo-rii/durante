"""Replay compiler, translation and callback costs on 72 fixed programs and inputs."""
import json

import numpy as np

from . import (benchmark, trial_change_panel as changes, trial_compute_pairs, trial_counters,
               trial_operands, trial_update_pairs)
from collect import require

PIN = "2a3333ef63feefe463dd14523effb83633567e84250aba876c9338826d9aba5e"
RESTORE_PIN = "cd321a9088bf92a61484841a815bf3e23be3a52c38b8afdb0adcdb9813422d8f"
COMPACT_PIN = "7193c355df7056441f691ca5a7550047c3cb99cc7d1570188a1d73581f0a84ca"
PANELS = {"compiler": (("loop", "opt2", "size", "part", "cold"), ("1", "3"), trial_update_pairs.CLIENTS["base"]),
          "scan": (("move", "scan"), ("0", "2"), trial_update_pairs.MOTION),
          "restore": (("aluf", "pops"), ("0", "2"), trial_operands.CLIENTS["plus"]),
          "compact": (("mix1", "cpct"), ("0", "2"), trial_compute_pairs.CLIENTS["plus"])}


def order(study, j, reverse):
    """j is the position in the local schedule, after reversing the case order."""
    labels, _, _ = PANELS[study]
    if study == "compiler":
        offsets = (0, 1, 4, 2, 3)
        return [labels[(j + i + k) % 5] for i in range(5) for k in (offsets[::-1] if reverse else offsets)]
    # Reversing 72 cases also reverses the parity of each case's index.
    return [labels[(j + turn + k) % 2] for turn in range(6) for k in (0, 1, 1, 0)]


def summarize(data):
    study = data["study"]
    require(study in PANELS and data["registration"] == changes.PANEL.registration,
            "different translation inputs")
    labels, cpus, control = PANELS[study]
    clients = data["clients"]
    require(set(clients) == set(labels) and set(data["observations"]) == set(cpus)
            and clients[labels[0]] == control,
            "different translation clients or CPUs")
    names = sorted((s["name"] for s in changes.cases()), key=lambda n: benchmark.sha(n.encode()))
    totals = []
    for cpu in cpus:
        reverse = cpu == cpus[1]
        cases = data["observations"][cpu]
        require(len(cases) == len(names), "incomplete translation schedule")
        rows = []
        for j, case in enumerate(cases):
            expected = order(study, j, reverse)
            times = case["cpu_ns"]
            require(case["case"] == names[-1 - j if reverse else j] and case["order"] == expected
                    and len(times) == len(expected) and all(type(t) is int and t > 0 and t % 1000 == 0 for t in times),
                    "different case, order or CPU time")
            rows.append([sum(t for t, arm in zip(times, expected) if arm == label) for label in labels])
        totals.append(rows[::-1] if reverse else rows)

    values = np.asarray(totals, dtype=np.int64)
    by_case = values.sum(axis=0)
    by_cpu = values.sum(axis=1)
    # Keep both CPUs, all trials and all clients for each sampled input.
    rng = np.random.default_rng(77)
    samples = rng.integers(len(names), size=(10000, len(names)))
    result = {}
    for i, label in enumerate(labels[1:], 1):
        ratios = by_cpu[:, i] / by_cpu[:, 0]
        median = np.median(by_case[:, i] / by_case[:, 0])
        ratio = by_case[:, i].sum() / by_case[:, 0].sum()
        draws = by_case[:, i][samples].sum(axis=1) / by_case[:, 0][samples].sum(axis=1)
        interval = np.percentile(draws, (2.5, 97.5))
        result[label] = dict(ratio=float(ratio), interval=interval.tolist(), median=float(median),
                             faster=int((by_case[:, i] < by_case[:, 0]).sum()),
                             ratios=dict(zip(cpus, ratios.tolist())),
                             advance=bool(max(ratios) <= 0.99 and median < 1 and interval[1] < 1))
    return dict(clients=clients, cases=len(names), launches=2 * len(names) * len(order(study, 0, False)),
                cpu_ns={cpu: dict(zip(labels, times.tolist())) for cpu, times in zip(cpus, by_cpu)},
                comparisons=result)


def inputs():
    return [*trial_counters.pinned("translation-times.json.gz", PIN),
            trial_counters.pinned("restore-times.json.gz", RESTORE_PIN),
            trial_counters.pinned("compact-times.json.gz", COMPACT_PIN)]


def score():
    data = inputs()
    require([r["study"] for r in data] == list(PANELS), "missing translation study")
    return {r["study"]: summarize(r) for r in data}


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
