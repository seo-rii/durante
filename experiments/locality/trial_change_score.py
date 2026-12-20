"""Compare a single fixed correction on the same installed and direct reports."""
from collections import defaultdict
from functools import partial
import json

from . import (change_pressure, default_model as model, trial_candidate as candidate,
               trial_change_panel as fresh, trial_change_ratios, trial_client_comparison as comparison,
               trial_final_rows as previous, trial_v15r1 as worker,
               trial_xornearest, worker_clock)
from collect import require


TRANSFER = (worker.PROSPECTIVE, worker.LATER, worker.BRANCHES, worker.XOR, worker.CHANGES)
ARMS = ("installed", "plus")


def panels(batches):
    """Keep the timing study for each set of problems separate."""
    other = dict(
        branches=(previous.PANELS["branches"], previous.cases("branches"), partial(previous.read, "branches")),
        xornearest=(trial_xornearest.PANEL, trial_xornearest.cases("xornearest"),
                    partial(trial_xornearest.read, "xornearest")),
        changes=(fresh.PANEL, fresh.cases(), fresh.read))
    paired = {key: group for key, group in batches.items() if key not in other}
    yield paired, previous.PANELS["paired"], previous.cases("paired"), partial(previous.read, "paired")
    for key, (panel, specs, reader) in other.items():
        yield {key: batches[key]}, panel, specs, reader


def adjusted(rows, readings, frozen):
    """Recompute each original estimate before adding the frozen charge in acquisition order."""
    result = defaultdict(list)
    for row in rows:
        name = row["case"]
        if name not in readings:
            continue
        work = model.features(row)
        raw = model.estimate_ns(work, frozen)
        pos = len(result[name])
        require(pos < 4 and worker_clock.WORKER(raw, work, frozen) == readings[name][pos],
                "different original reading or order")
        result[name].append(change_pressure.project(raw, work, frozen))
    require(result.keys() == readings.keys() and all(len(r) == 4 for r in result.values()),
            "incomplete adjustment")
    return dict(result)


def collect():
    """Align both repeated measurements and native labels before consulting decisions."""
    frozen = model.read_model()
    batches, cost, archive = candidate.acquire(frozen, TRANSFER)
    groups = defaultdict(set)
    native, targets, votes = {}, {}, {}
    readings = {arm: {} for arm in candidate.CLIENTS}
    times = {arm: {} for arm in candidate.CLIENTS}
    changed = {arm: {} for arm in ARMS}
    for label, batch in batches.items():
        cohort = label if label in worker.TRANSFERS else "history"
        groups[cohort].update(s["case"] for s in batch["specs"])
        for (problem, case), cpus in batch["finishes"].items():
            native[problem + "/" + case] = [v for run in cpus for v in run[1:]]
    for selected, panel, specs, reader in panels(batches):
        captures = {cpu: reader(cpu) for cpu in panel.cpus}
        _, sums, estimates, cells, durations = candidate.compare_panel(selected, panel, specs, captures, frozen)
        require(targets.keys().isdisjoint(sums), "duplicate change panel case")
        targets.update(sums)
        votes.update(cells)
        for arm in candidate.CLIENTS:
            readings[arm].update(estimates[arm])
            times[arm].update(durations[arm])
        direct = (dict(row, arm="v15") for data in captures.values()
                  for row in data["rows"] if row["arm"] == "plus")
        changed["plus"].update(adjusted(direct, estimates["plus"], frozen))
    installed = (row for cpu in candidate.WORKER_CPUS for row in archive[cpu])
    changed["installed"] = adjusted(installed, readings["installed"], frozen)
    require(set(groups) == {"history", *(name for _, name in TRANSFER)}
            and {k: sum(v) for k, v in native.items()} == targets
            and sum(times["installed"].values()) == cost["metered_cpu_ns"], "different change panel coverage")
    return groups, dict(targets=targets, readings=readings, native=native, votes=votes, times=times, changed=changed)

def summarize(names, *, targets, readings, native, votes, times, changed):
    """Use identical denominators and limit grids for the two clocks."""
    result = candidate.summarize(names, targets, readings, votes, times)
    result["methods"] = trial_change_ratios.summarize(names, native, readings)
    result["problems"] = len({k.split("/", 1)[0] for k in names})
    result["adjustments"] = {}
    for arm in ARMS:
        choices = dict(public=readings[arm], adjusted=changed[arm])
        effect = comparison.summarize(names, targets, choices, votes, clients=tuple(choices), reference="adjusted")
        effect["methods"] = trial_change_ratios.summarize(names, native, choices)
        for unit in ("input_limits", "submissions"):
            require(effect[unit]["correct_out_of_four"]["public"] == result[unit]["correct_out_of_four"][arm],
                    "different public decisions")
        result["adjustments"][arm] = effect
    return result


def evaluate(groups, data):
    """Do not pool results from known problems into the independent test."""
    studies = {name: summarize(names, **data) for name, names in groups.items()}
    by_problem = defaultdict(set)
    for name in groups["changes"]:
        by_problem[name.split("/", 1)[0]].add(name)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=candidate.CLIENTS,
                model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(),
                server=worker.SERVER, registration=worker.CHANGE_SET.registration, checks=fresh.registrations(),
                worker_cpus=candidate.WORKER_CPUS, new_direct_cpus=fresh.PANEL.cpus,
                native_launches=sum(len(row) for cell in data["votes"].values() for row in cell.values()),
                cohorts=studies, new_problems={k: summarize(v, **data) for k, v in sorted(by_problem.items())})


def score():
    return evaluate(*collect())


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
