"""Evaluate the row-origin client with the worker clock fixed before collection."""
from fractions import Fraction

from . import (default_model as model, device_metrics, row_origins, trial_automaton, trial_counters,
               trial_entry as entry)
from collect import require

CLIENTS = row_origins.CLIENTS
PANEL = entry.Panel(CLIENTS)
PANELS = dict(paired=PANEL, controls=row_origins.PANEL, transfer=trial_automaton.PANEL)
PINS = {
    0: "2a7f637a307c8001af79f3c848b8cf69850ceef9accb3962f5003ad578a2615a",
    3: "e51c5a362bca19c8eba093f0469fc9eb4650c51841edeb5abfdcbed90d4a3a64",
}


def read(cpu):
    require(type(cpu) is int and cpu in PANEL.cpus, "unregistered origin CPU")
    return trial_counters.pinned(f"origin-cpu{cpu}.json.gz", PINS[cpu])


def timing(groups, references):
    """Compare both clients to the same four later native executions.

    The native and diagnostic CPU lists differ. Compare the first estimate
    on each diagnostic CPU to the pooled mean, keeping the larger error.
    """
    errors = {arm: {} for arm in CLIENTS}
    changes = []
    for name, target_x4 in references.items():
        delays, estimates = {}, {}
        for arm in CLIENTS:
            samples = [groups[cpu][name][arm] for cpu in PANEL.cpus]
            estimates[arm] = [r["worker_ns"] for pair in samples for r in pair]
            delays[arm] = [r["activity"]["load_delay_x4"] for pair in samples for r in pair]
            errors[arm][name] = max(device_metrics.factor(Fraction(4 * pair[0]["worker_ns"], target_x4), 1)
                                    for pair in samples)
        a, b = delays["base"], delays["plus"]
        if max(a) < min(b) or max(b) < min(a):
            changes.append(dict(case=name, native_x4=target_x4, worker_ns=estimates, delay=delays))

    return dict(arms={arm: device_metrics.spread(v.values()) for arm, v in errors.items()},
                worst={k: max(v, key=v.get) for k, v in errors.items()},
                disjoint=sorted(changes, key=lambda v: v["case"]))


def repeat_decisions(groups, limits):
    """Require all four estimates to switch together for a stable change."""
    grid = [[0] * 5 for _ in range(5)]
    stable = []
    for (name, ms), answer in limits.items():
        if answer is None:
            continue
        expected = answer == entry.votes.TLE
        a, b = [sum((row["worker_ns"] > ms * 1_000_000) == expected
                    for cpu in PANEL.cpus for row in groups[cpu][name][arm])
                for arm in CLIENTS]
        grid[a][b] += 1
        if abs(a - b) == 4:
            stable.append(dict(case=name, ms=ms, timeout=expected, corrected=b == 4))
    return dict(correct_counts=grid, corrected=grid[0][4], regressed=grid[4][0], stable=stable)


def score(*, panel=PANEL, reader=read):
    specs, frozen = entry.cases(), model.read_model()
    limits, references = entry.references(specs)
    results, groups, hosts = {}, {}, set()
    for cpu in panel.cpus:
        data = reader(cpu)
        group = entry.checked(data, cpu, specs, frozen, panel)
        groups[cpu] = group
        results[cpu] = dict(entry.summarize(group, screen_problems={"prefixes"}),
                            decisions=entry.decisions(group, limits))
        hosts.add((data["meta"]["machine"], data["meta"]["kernel"]))
    require(len(hosts) == 1, "different origin machines")
    repeats = repeat_decisions(groups, limits)
    require(all(sum(map(sum, repeats["correct_counts"])) == result["decisions"]["base"]["n"]
                for result in results.values()), "different origin decision counts")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=panel.clients,
                registration=panel.registration, launches=4 * len(panel.cpus) * len(specs), cpus=results,
                timing=timing(groups, references), repeats=repeats)


if __name__ == "__main__":
    entry.command_line(__doc__, PANEL, score)
