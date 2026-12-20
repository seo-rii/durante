"""Find integer submission limits worth testing between the registered worker deadlines."""
from collections import Counter, defaultdict
from itertools import combinations
import json

from . import trial_candidate as candidate, trial_client_comparison as comparison, trial_submissions
from .device_votes import AC, TLE
from .reference_screen import MAX_TIME_MS, MS, whole_ms_limits
from collect import require, uint


def load():
    """Use only the 61 problems with aligned worker and paired client measurements."""
    frozen = candidate.model.read_model()
    batches, _ = candidate.installed(frozen)
    del batches["branches"]
    _, targets, readings, votes, _ = candidate.collect("paired", batches, frozen)
    # Each CPU has a first native baseline followed by two reference runs
    # at this problem's highest limit. Preserve CPU and repeat order.
    finishes = {problem + "/" + label: [ns for run in pair for ns in run[1:]]
                for group in batches.values() for (problem, label), pair in group["finishes"].items()}
    require(len(targets) == 1804 and targets.keys() == finishes.keys()
            and all(sum(finishes[name]) == target for name, target in targets.items()),
            "different native reference")
    samples = {name: dict(native=finishes[name], **{k: data[name] for k, data in readings.items()})
               for name in sorted(targets)}
    return samples, dict(sorted(votes.items()))


def _groups(samples, votes):
    require(isinstance(samples, dict) and samples and isinstance(votes, dict), "missing worker samples")
    grid = defaultdict(set)
    for key, cell in votes.items():
        require(isinstance(key, tuple) and len(key) == 2 and key[0] in samples, "unknown vote key")
        name, ms = key
        require(uint(ms, "deadline", MAX_TIME_MS) > 0, "empty deadline")
        require(isinstance(cell, dict) and cell.keys() == comparison.VOTERS and all(
            isinstance(row, (list, tuple)) and len(row) == 3 and all(v in (AC, TLE) for v in row)
            for row in cell.values()), "invalid native votes")
        grid[name].add(ms)
    deadlines, inputs = {}, defaultdict(lambda: defaultdict(set))
    for name, runs in samples.items():
        require(isinstance(name, str) and name.count("/") >= 2 and all(name.split("/")), "invalid input label")
        problem, build, sample = name.split("/", 2)
        require(isinstance(runs, dict) and runs.keys() == {"native", *comparison.CLIENTS} and all(
            isinstance(row, (tuple, list)) and len(row) == 4 and all(uint(ns, "reading") for ns in row)
            for row in runs.values()), "invalid readings")
        require(grid[name] and deadlines.setdefault(problem, grid[name]) == grid[name], "different deadline grid")
        inputs[problem][build].add(sample)
    for problem, builds in sorted(inputs.items()):
        require(len(builds) == 4 and len({frozenset(s) for s in builds.values()}) == 1,
                "incomplete four-build inputs")
        for build, names in sorted(builds.items()):
            program = problem + "/" + build
            yield program, [program + "/" + n for n in sorted(names)], sorted(deadlines[problem])


def windows(samples, votes, arm):
    """Closed ms intervals where four predictions disagree with the completed native samples.

    The actual worker votes are independent of these hypothetical limits.
    An observed error must disagree on all four runs at a registered limit.
    """
    require(arm in comparison.CLIENTS, "unknown prediction")
    results = {}
    for program, names, grid in _groups(samples, votes):
        # A certain timeout needs one input with all four readings over
        # the limit. A certain pass needs every reading of every input.
        low = max(min(samples[n]["native"]) for n in names)
        high = max(max(samples[n]["native"]) for n in names)
        peaks = list(map(max, zip(*(samples[n][arm] for n in names), strict=True)))
        under = whole_ms_limits(max(peaks), low)
        over = whole_ms_limits(high, min(peaks))
        limits = under or over
        overlap = [ms for ms in grid if ms in limits]
        observed = []
        for ms in grid:
            answer = trial_submissions.reference([votes[n, ms] for n in names])
            if (answer == TLE and max(peaks) <= ms * MS) or (answer == AC and min(peaks) > ms * MS):
                observed.append(ms)
        new = len(limits) - len(overlap)
        results[program] = dict(
            inputs=len(names), native_low_ns=low, native_high_ns=high, peaks_ns=peaks,
            missed=bool(under) if limits else None,
            first_ms=limits[0] if limits else None, last_ms=limits[-1] if limits else None,
            grid_ms=grid, overlap_ms=overlap, observed=bool(observed), observed_ms=observed,
            new_limits=new, additional=new > 0 and not observed)
    return results


def pairs(rows):
    """Count each unordered pair once. Keep strict nanosecond reversals separate from ties."""
    groups = defaultdict(list)
    for program in rows:
        groups[program.split("/", 1)[0]].append(program)
    total = separable = outside = ordered = 0
    reversed_pairs = []
    for builds in groups.values():
        for a, b in combinations(sorted(builds), 2):
            total += 1
            fast, slow = sorted((a, b), key=lambda k: rows[k]["native_high_ns"])
            x, y = rows[fast], rows[slow]
            limits = whole_ms_limits(x["native_high_ns"], y["native_low_ns"])
            if not limits:
                continue
            separable += 1
            overlap = [ms for ms in x["grid_ms"] if ms in limits]
            outside += not overlap
            ordered += max(x["peaks_ns"]) < min(y["peaks_ns"])
            if min(x["peaks_ns"]) > max(y["peaks_ns"]):
                # A reversed order can still give two passes or two
                # timeouts at every limit separating the native runs.
                reverse = whole_ms_limits(max(y["peaks_ns"]), min(x["peaks_ns"]))
                both = range(max(limits.start, reverse.start), min(limits.stop, reverse.stop))
                reversed_pairs.append(dict(fast=fast, slow=slow, first_ms=limits[0], last_ms=limits[-1],
                                           overlap_ms=overlap, both_wrong_ms=[both[0], both[-1]] if both else None))
    return dict(total=total, separable=separable, off_grid_only=outside, ordered=ordered,
                reversed=len(reversed_pairs), reversed_pairs=reversed_pairs)


def summary(rows):
    """Separate previously measured errors from off-grid hypotheses."""
    values = list(rows.values())
    additional = {k: v for k, v in rows.items() if v["additional"]}
    # Sweep only unmeasured limits. All events at a boundary take
    # effect together, including holes for each problem's own grid.
    changes = Counter()
    for row in values:
        if row["missed"] is not None:
            changes[row["first_ms"]] += 1
            changes[row["last_ms"] + 1] -= 1
            for ms in row["overlap_ms"]:
                changes[ms] -= 1
                changes[ms + 1] += 1
    count = worst = 0
    first = None
    for ms, delta in sorted(changes.items()):
        count += delta
        if count > worst:
            first, worst = ms, count
    return dict(programs=len(rows), observed_programs=sum(r["observed"] for r in values),
                observed_decisions=sum(len(r["observed_ms"]) for r in values),
                missed=sum(r["missed"] is True for r in values),
                false_timeouts=sum(r["missed"] is False for r in values),
                off_grid_only=sum(r["missed"] is not None and not r["overlap_ms"] for r in values),
                new_limits=sum(r["new_limits"] for r in values),
                additional=len(additional), additional_missed=sum(r["missed"] for r in additional.values()),
                additional_problems=len({k.split("/", 1)[0] for k in additional}),
                off_grid_stress=dict(first_ms=first, programs=worst))


def score():
    samples, votes = load()
    results = {}
    for arm in comparison.CLIENTS:
        rows = windows(samples, votes, arm)
        results[arm] = dict(summary=summary(rows), pairs=pairs(rows), windows=rows)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                cases=len(samples), problems=len({n.split("/", 1)[0] for n in samples}),
                clients=candidate.CLIENTS, model_sha256=candidate.model.FROZEN_SHA256,
                clock=candidate.worker_clock.WORKER._asdict(), results=results)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
