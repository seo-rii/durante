"""Compare three fixed clients on the same worker inputs, votes and submission limits."""
from collections import Counter
import json

from . import (default_model as model, trial_client_comparison as comparison, trial_entry as entry,
               trial_final_rows as study, trial_installed, trial_projection, trial_prospective,
               trial_startup, trial_v15r1, trial_worker, worker_clock)
from collect import require


CLIENTS = {"installed": model.R1_CLIENT, **study.CLIENTS}
WORKER_CPUS = trial_worker.CPUS


def installed(frozen):
    pairs = trial_v15r1.PROSPECTIVE, trial_v15r1.LATER, trial_v15r1.BRANCHES
    groups, cost, _ = acquire(frozen, pairs)
    return groups, cost


def acquire(frozen, pairs, *, history=True):
    """Retain the original server's native votes for history and each later batch's own server."""
    schedules = [k for pair in pairs for k in pair]
    if history:
        schedules.extend(trial_installed.GROUPS)
    native = {key: [] for key, _ in pairs}
    archive = {cpu: [] for cpu in WORKER_CPUS}
    for key, cpu, data, rows in trial_v15r1.captures(schedules):
        if key in native:
            native[key].append(data)
        else:
            archive[cpu].extend(rows)
    sources = {name: entry.server_group(trial_v15r1.TRANSFERS[key], native[key]) for key, name in pairs}
    if history:
        sources.update(entry.historical_groups())
    return project(frozen, sources, archive)


def project(frozen, sources, archive):
    """Match already verified native and ordinary schedules from one worker build."""
    trial_startup.disjoint(sources.values())
    # Only native durations enter the acquisition cost. Avoid replaying historical
    # direct clients whose estimates have no role in this comparison.
    for group in sources.values():
        group["observed"] = {
            key: [dict(cpu=cpu, worker=first, target_x2=a + b)
                  for cpu, (first, a, b) in zip(WORKER_CPUS, runs, strict=True)]
            for key, runs in group["finishes"].items()
        }
    groups, cost = trial_projection.installed_groups(sources, archive, frozen, client=model.R1_CLIENT)
    require(cost["receipts"] == 4 * sum(len(g["specs"]) for g in groups.values()), "missing receipt")
    charged = Counter()
    for rows in archive.values():
        for row in rows:
            charged[row["packet"]] += row["cpu_ns"]
    for batch in groups.values():
        batch["metered_ns"] = {s["case"]: charged[s["packet"]] for s in batch["specs"]}
    return groups, cost, archive


def collect(key, batches, frozen):
    panel = study.PANELS[key]
    captures = {cpu: study.read(key, cpu) for cpu in panel.cpus}
    return compare_panel(batches, panel, study.cases(key), captures, frozen)


def compare_panel(batches, panel, specs, captures, frozen, *, clients=study.CLIENTS):
    require(panel.clients == clients and tuple(captures) == panel.cpus, "different direct clients or CPU order")
    values = comparison.collect(batches, panel, specs, captures.__getitem__, frozen)
    times = {arm: Counter() for arm in CLIENTS}
    for group in batches.values():
        times["installed"].update(group["metered_ns"])
    for data in captures.values():
        for row in data["rows"]:
            if row["arm"] in panel.clients:
                times[row["arm"]][row["case"]] += row["cpu_ns"]
    return *values, times


def summarize(names, targets, readings, native, times):
    """Compare equal counts of completed runs on the worker subset, including both repeats."""
    result = comparison.summarize(names, targets, readings, native)
    require(times.keys() == CLIENTS.keys() and all(counts[n] > 0 for counts in times.values() for n in names),
            "incomplete acquisition cost")
    cpu_ns = {arm: sum(counts[n] for n in names) for arm, counts in times.items()}
    baseline = sum(targets[n] for n in names)
    result["cost"] = dict(runs_per_client=4 * len(names), native_cpu_ns=baseline, metered_cpu_ns=cpu_ns,
                          mean_over_native={k: v / baseline for k, v in cpu_ns.items()})
    return result


def score():
    frozen = model.read_model()
    batches, cost = installed(frozen)
    native_launches = sum(len(row) for g in batches.values() for cell in g["cells"].values()
                          for row in cell.values())
    branches = batches.pop("branches")
    names, *values = collect("paired", batches, frozen)
    history = set().union(*(v for k, v in names.items() if k not in trial_prospective.BATCHES))
    groups = dict(history=history, **{k: names[k] for k in trial_prospective.BATCHES})
    results = {k: summarize(v, *values) for k, v in groups.items()}
    results["combined"] = summarize(set().union(*groups.values()), *values)
    selected, *values = collect("branches", {"branches": branches}, frozen)
    results["branches"] = summarize(selected["branches"], *values)
    matched = [results[k]["cost"] for k in ("combined", "branches")]
    require(sum(r["metered_cpu_ns"]["installed"] for r in matched) == cost["metered_cpu_ns"]
            and sum(r["native_cpu_ns"] for r in matched) == cost["acquisition"]["native_total_x2_ns"],
            "different matched acquisition cost")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=CLIENTS,
                server=trial_v15r1.SERVER, model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(),
                native_launches=native_launches, installed_cost=cost, worker_cpus=WORKER_CPUS,
                additional=study.additional(),
                diagnostic_cpus={k: study.PANELS[k].cpus for k in ("paired", "branches")}, cohorts=results)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
