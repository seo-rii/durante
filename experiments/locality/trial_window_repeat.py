"""Replicate selected deadlines and require eight agreeing votes on the same worker input."""
from collections import Counter
import json

from . import trial_deadline_conflicts as conflicts, trial_submissions, trial_window_results as study
from .device_votes import AC, TLE
from collect import require

PINS = {
    0: "5f191962e7137ad45b84cffd34fe099879073a48c4dd95d05ef9b4e82143883e",
    2: "b03618a547d6680e2ad96d05323de453fdc26509f47f32cae99326fc292a8793",
}


def read(cpu):
    require(type(cpu) is int and cpu in study.comparison.WORKER_CPUS and cpu in PINS, "unregistered repeat CPU")
    return study.trial_counters.pinned(f"window-repeat-cpu{cpu}.json.gz", PINS[cpu])


def combine(first, second):
    """Retain the first capture's baseline and pool only the two held-out votes per CPU in each run."""
    (a, left), (b, right) = first, second
    require(all(isinstance(name, str) and name and type(ms) is int and ms > 0
                for grid in (a, b) for name, ms in grid), "invalid repeat request")
    require(a and a.keys() == b.keys() and left.keys() == right.keys() == {name for name, _ in a},
            "different repeat grids or controls")
    cpus = trial_submissions.CPUS
    votes = {}
    for name, ms in a:
        x, y = a[name, ms], b[name, ms]
        require(all(isinstance(v, dict) and v.keys() == set(cpus) and all(
            isinstance(r, list) and len(r) == 3 and all(s in (AC, TLE) for s in r)
            for r in v.values()) for v in (x, y)), "invalid repeat votes")
        votes[name, ms] = {cpu: x[cpu] + y[cpu][1:] for cpu in cpus}
    controls = {}
    for name in left:
        rows = left[name], right[name]
        require(all(isinstance(row, list) and len(row) == 4 and all(
            t is None or type(t) is int and t > 0 for t in row) for row in rows), "invalid repeated control")
        controls[name] = left[name] + right[name]
    return votes, controls


def measurements(specs):
    """Disallow reuse of a response even across different passes on the same CPU."""
    seen = set()
    first, repeat = [study.receipts(specs, [reader(c) for c in study.comparison.WORKER_CPUS], seen=seen)
                     for reader in (study.read, read)]
    return first, repeat, combine(first, repeat)


def transitions(first, repeat):
    """Keep all three possible classifications, including the mixed ones."""
    require(first.keys() == repeat.keys(), "different repeat targets")
    pairs = Counter((a["result"], repeat[name]["result"]) for name, a in first.items())
    choices = "confirmed", "refuted", "mixed"
    require(all(x in choices and y in choices for x, y in pairs), "invalid repeat result")
    return {a: {b: pairs[a, b] for b in choices} for a in choices}


def score():
    selected, specs = study.replay.registered()
    observed = measurements(specs)
    groups, data = study.change.collect()
    study.original(selected, groups, data)
    first, repeat, both = [study.evaluate(selected, specs, data, *evidence, runs=runs)
                           for evidence, runs in zip(observed, (1, 1, 2), strict=True)]
    pooled = [row for row in both["decisions"] if row["role"] != "controls"]
    previous, current = observed[0][1], observed[1][1]
    complete = [n for n in previous if None not in previous[n]]
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                native_launches=both["native_launches"], pooled_baseline="first",
                transitions=transitions(first["targets"], repeat["targets"]),
                control_change=study.drift(complete, previous, current),
                previous_censored=len(previous) - len(complete),
                bounds=conflicts.compare(pooled), first=first, repeat=repeat, pooled=both)


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
