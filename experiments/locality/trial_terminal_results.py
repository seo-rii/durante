"""Compare the two fixed clients across both native grids and the separate transfer set."""
from dataclasses import replace
import json

from . import (trial_native_cost, trial_price_recordings, trial_price_windows,
               trial_ready_results as ready, trial_terminal_pairs as clients)
from collect import require


WINDOWS = (*ready.WINDOWS, (trial_price_windows, trial_price_recordings.read))


def recordings(source=clients, *, new_only=False):
    """Check each worker stream once, retaining a separate view of the new pair."""
    require(tuple(key for key in source.PANELS if key in clients.REGISTRATIONS) == tuple(clients.PANELS)
            and source.CLIENTS["plus"] == clients.CLIENTS["plus"]
            and all(source.PANELS[key] == replace(panel, clients=source.CLIENTS)
                    for key, panel in clients.PANELS.items()), "different dependent access schedules")
    if new_only:
        meta, panels = ready.collect(source, {clients.NEW: clients.fresh}, WINDOWS[-1:])
    else:
        meta, panels = ready.collect(source, clients.REGISTRATIONS, WINDOWS)
    expected = (2, 64, 10240) if new_only else (12, 384, 61440)
    require((meta["problems"], meta["cases"], meta["unique_streams"]) == expected,
            "different dependent access coverage")
    return meta, panels


def select(panels, names):
    """Keep both complete grids and the original order of all four predictions."""
    result = {}
    for key, limits in (("original", ready.LIMITS), ("windows", ready.windows.LIMITS)):
        data, again = panels[key]
        votes, times = ready.windows.select((data["votes"], data["native"]), names, limits)
        subset = dict(votes=votes, native=times)
        for field in ("readings", "times"):
            subset[field] = {arm: {n: values[n] for n in sorted(names)} for arm, values in data[field].items()}
        result[key] = subset, ready.windows.select(again, names, limits)
    return result


def differences(left, right):
    """Distinguish separated estimates from changes within the run-to-run spread."""
    require(left and left.keys() == right.keys(), "different comparison cases")
    changes = []
    for name in sorted(left):
        a, b = left[name], right[name]
        require(len(a) == len(b) == 4 and all(type(ns) is int and ns > 0 for ns in (*a, *b)),
                "invalid comparison estimates")
        if a != b:
            direction = "higher" if min(b) > max(a) else "lower" if max(b) < min(a) else "overlap"
            changes.append(dict(case=name, before_ns=a, after_ns=b, direction=direction))
    return changes


def evaluate(source, meta, panels, *, plan=clients):
    """Keep the development schedules separate from the predeclared transfer group."""
    names = {key: {spec["name"] for spec in source.cases(key)} for key in plan.PANELS}
    full = panels["original"][0]["native"]
    require(set().union(*names.values()) == full.keys() and sum(map(len, names.values())) == len(full),
            "different dependent access inputs")

    def report(keys):
        selection = set().union(*(names[k] for k in keys))
        subset = select(panels, selection)
        costs = trial_native_cost.compare(source, {k: source.PANELS[k] for k in keys})
        require(not costs["without_controls"] and costs["overall"]["cases"] == len(selection)
                and costs["schedules"].keys() == set(keys)
                and all(row["cases"] == 64 for row in costs["schedules"].values()),
                "different dependent access controls")
        readings = subset["original"][0]["readings"]
        return dict(cases=len(selection), problems=2 * len(keys), schedules=tuple(keys),
                    differences=differences(readings["base"], readings["plus"]), **ready.report(subset, costs))

    return dict(**meta, overall=report(plan.PANELS), previous=report(plan.DEVELOPMENT),
                new=report((plan.NEW,)))


def score():
    return evaluate(clients, *recordings())


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
