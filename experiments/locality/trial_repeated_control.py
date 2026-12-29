"""Compare a shared client on the deadlines registered for each input."""
from collections import defaultdict

from . import default_model as model, trial_entry as entry, trial_uniform_results
from collect import require


def read(source, schedules, arm):
    """Return the paired readings in CPU order, then launch order within each CPU."""
    keys = tuple(schedules)
    require(arm in ("base", "plus") and arm in source.CLIENTS, "unknown repeated client arm")
    require(keys and len(set(keys)) == len(keys) and all(k in source.PANELS for k in keys),
            "invalid repeated schedules")
    frozen = model.read_model()
    readings = {}
    for key in keys:
        panel = source.PANELS[key]
        require(panel.clients == source.CLIENTS and panel.cpus == (4, 6)
                and all(type(cpu) is int for cpu in panel.cpus), "different repeated clients or CPUs")
        specs = source.cases(key)
        batch = {spec["name"]: [] for spec in specs}
        require(batch and len(batch) == len(specs) and readings.keys().isdisjoint(batch),
                "empty or duplicate repeated cases")
        for cpu in panel.cpus:
            run = entry.checked(source.read(key, cpu), cpu, specs, frozen, panel)
            require(run.keys() == batch.keys(), "different repeated inputs")
            for name, values in batch.items():
                pair = run[name].get(arm, ())
                require(len(pair) == 2 and all(type(row.get("worker_ns")) is int and row["worker_ns"] > 0
                                               for row in pair), "invalid repeated readings")
                values.extend(row["worker_ns"] for row in pair)
        readings.update(batch)
    return readings


def repeat(before, after, votes):
    """Use every scheduled deadline, including those with a split native decision."""
    require(before and before.keys() == after.keys(), "different repeated cases")
    deadlines = defaultdict(set)
    for key in votes:
        require(isinstance(key, tuple) and len(key) == 2, "invalid repeated deadline key")
        name, ms = key
        require(name in before and type(ms) is int and ms > 0 and ms not in deadlines[name],
                "invalid or duplicate repeated deadline")
        deadlines[name].add(ms)
    require(deadlines.keys() == before.keys(), "incomplete repeated deadlines")

    builds, groups = {}, defaultdict(list)
    for name, limits in deadlines.items():
        parts = name.split("/", 2)
        require(len(parts) == 3 and all(parts), "invalid repeated input label")
        grid = tuple(sorted(limits))
        require(builds.setdefault(tuple(parts[:2]), grid) == grid, "different deadlines within a submission")
        groups[grid].append(name)

    report = dict(cases=len(before), estimates=[], input_limits=dict(cells=0, changes=[]),
                  submissions=dict(cells=0, changes=[]))
    for limits, names in groups.items():
        old = {n: before[n] for n in names}
        new = {n: after[n] for n in names}
        result = trial_uniform_results.repeat(old, new, limits)
        report["estimates"].extend(result["estimates"])
        for unit in ("input_limits", "submissions"):
            report[unit]["cells"] += result[unit]["cells"]
            report[unit]["changes"].extend(result[unit]["changes"])
    report["estimates"].sort(key=lambda row: row["case"])
    for unit in ("input_limits", "submissions"):
        report[unit]["changes"].sort(key=lambda row: (row["case"], row["ms"]))
    return report
