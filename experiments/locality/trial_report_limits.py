"""How often must identical observations give incompatible native decisions?"""
from collections import Counter, defaultdict
import json

from . import (default_model as model, trial_candidate as candidate, trial_installed, trial_judge_grid as grid,
               trial_submissions, trial_v15r1 as worker)
from .device_votes import AC, TLE
from collect import require


def full_reports(archive):
    """Recover complete work measurements in the checked CPU and request order."""
    keys = [k for _, k in grid.EXTENDED] + list(trial_installed.GROUPS)
    result = defaultdict(list)
    for cpu in candidate.WORKER_CPUS:
        receipts = (row for k in keys for row in worker.read(k, cpu)["rows"])
        for receipt, spec in zip(receipts, archive[cpu], strict=True):
            require(receipt["request_sha256"] == spec["packet"], "different installed report order")
            # Compare the entire JSON object. Key order is irrelevant. Only display uses a digest.
            measurement = receipt["result"]["work_measurement"]
            result[spec["case"]].append(json.dumps(measurement, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return result


def count(records):
    """Find the fewest wrong observations with a freely chosen answer or a single time per value."""
    groups = defaultdict(lambda: defaultdict(list))
    observations = 0
    for name, ms, answer, value in records:
        require(answer in (AC, TLE) and type(ms) is int and ms > 0, "unsettled vote or invalid deadline")
        groups[value][ms].append((name, answer))
        observations += 1

    witnesses = []
    by_limit = one_time = 0
    for value, limits in groups.items():
        # Predict a pass at every limit. Raising the time past each deadline flips all ties together.
        errors = sum(answer == TLE for rows in limits.values() for _, answer in rows)
        best = errors
        for ms, rows in sorted(limits.items()):
            passed = Counter(n for n, v in rows if v == AC)
            late = Counter(n for n, v in rows if v == TLE)
            a, b = sum(passed.values()), sum(late.values())
            errors += a - b
            best = min(best, errors)
            if a and b:
                by_limit += min(a, b)
                key = model.fingerprint(json.loads(value)) if isinstance(value, str) else value
                witnesses.append(dict(ms=ms, value=key, passed=passed, timed_out=late, errors=min(a, b)))
        one_time += best
    require(by_limit <= one_time <= observations, "inconsistent report bounds")
    return dict(observations=observations, values=len(groups), deadline_errors=by_limit, time_errors=one_time,
                conflicts=sorted(witnesses, key=lambda row: (row["ms"], row["value"])))


def compare(readings, outcomes, *, cpus=candidate.WORKER_CPUS):
    """Keep both first observations and the subset with four identical observations separate."""
    require(isinstance(cpus, (tuple, list)) and len(cpus) == 2
            and all(type(cpu) is int and cpu >= 0 for cpu in cpus) and cpus[0] != cpus[1], "invalid report CPUs")
    require(readings and readings.keys() == {name for name, _ in outcomes}
            and all(len(row) == 4 for row in readings.values()), "different input or repeat count")
    settled = [(n, ms, v) for (n, ms), v in sorted(outcomes.items()) if v is not None]

    def records(indices):
        return ((n, ms, v, readings[n][i]) for n, ms, v in settled for i in indices)

    constant = {name for name, row in readings.items() if len(set(row)) == 1}
    return dict(all_runs=count(records(range(4))),
                first={f"cpu{cpu}": count(records([2 * i])) for i, cpu in enumerate(cpus)},
                constant_inputs=count((n, ms, v, readings[n][0]) for n, ms, v in settled if n in constant))


def original():
    groups, cost, archive = candidate.acquire(model.read_model(), grid.EXTENDED)
    data = grid.collect(groups)
    full = full_reports(archive)
    prices = {}
    readings = data["readings"]
    require(full.keys() == readings["worker"].keys() == readings["raw"].keys(), "unmatched report")
    for name, measurements in full.items():
        for report, raw, projected in zip(measurements, readings["raw"][name], readings["worker"][name], strict=True):
            require(prices.setdefault(report, (raw, projected)) == (raw, projected), "inconsistent report pricing")
    require(cost["receipts"] == 4 * len(full), "different installed coverage")
    return data, full


def score():
    data, full = original()
    outcomes = {k: trial_submissions.reference([cell]) for k, cell in data["votes"].items()}
    results = {arm: compare(values, outcomes) for arm, values in dict(report=full, **data["readings"]).items()}
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, installed=model.R1_CLIENT,
                model_sha256=model.FROZEN_SHA256, problems=len(data["batches"]), cases=len(full),
                worker_receipts=4 * len(full), input_limits=len(outcomes),
                excluded=sum(v is None for v in outcomes.values()), results=results)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
