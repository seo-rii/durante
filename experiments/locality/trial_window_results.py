"""Validate suspected submission errors against a fresh run of the native worker."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from statistics import median

from . import (default_model as model, device_metrics, trial_change_score as change,
               trial_client_comparison as comparison, trial_counters, trial_limits, trial_submissions,
               trial_window_replay as replay, trial_windows)
from .device_votes import AC, TLE
from collect import require

PINS = {
    0: "098292e4c86dc961f45d57e7c3ed1ff63814031e748bbfe197ee15260bfa378a",
    2: "32bd1eb55c62604b8d04d2d27c07974d4d92003e3b2f66d97520210cf60b2602",
}
CLIENTS = (*comparison.CLIENTS, "installed_adjusted", "plus_adjusted")
MS = 1_000_000


def read(cpu):
    require(type(cpu) is int and cpu in comparison.WORKER_CPUS and cpu in PINS, "unregistered window CPU")
    return trial_counters.pinned(f"window-limits-cpu{cpu}.json.gz", PINS[cpu])


def receipts(specs, captures, *, seen=None, server=replay.trial_v15r1.SERVER):
    """Require both CPU orders and recover the four held-out times at each repeated control."""
    if seen is None:
        seen = set()
    count = 0
    times = defaultdict(list)
    for cpu, data in zip(comparison.WORKER_CPUS, captures, strict=True):
        count += replay.validate(data, cpu, specs, seen, server=server)
        for pair in data["rows"]:
            for trial in pair["trials"]:
                spec = specs[trial["index"]]
                if trial["limit_ms"] == max(spec["fixed"]):
                    result = trial["receipt"]["result"]
                    times[spec["case"]].append(result["cpu_time_ns"] if result["status"] == AC else None)
    cells = trial_limits.collect_votes(captures)
    expected = {(i, ms) for i, spec in enumerate(specs) for ms in spec["fixed"]}
    require(cells.keys() == expected and count == 6 * len(expected)
            and len(times) == len(specs) and all(len(v) == 6 for v in times.values()), "missing window receipts")
    votes = {(specs[i]["case"], ms): cell for (i, ms), cell in cells.items()}
    controls = {name: values[1:3] + values[4:] for name, values in times.items()}
    return votes, controls


def original(selection, groups, data):
    """Recover the selection from the same 61 problems even after further archives are added."""
    names = set().union(*(groups[k] for k in ("history", "prospective", "unseen")))
    votes = {key: v for key, v in data["votes"].items() if key[0] in names}
    samples = {n: dict(native=data["native"][n], **{k: v[n] for k, v in data["readings"].items()}) for n in names}
    plan = replay.plan(trial_windows.windows(samples, votes, "installed"))
    require(model.fingerprint(plan) == replay.PLAN_SHA256 and plan == selection, "changed window selection")


def classify(native, ms, *, runs=1):
    """Check if complete runs at the control also predict a pass or a timeout at ms."""
    require(type(runs) is int and runs in (1, 2), "invalid run count")
    require(type(ms) is int and ms > 0 and native and all(
        len(r) == 4 * runs and all(v is None or (type(v) is int and v > 0) for v in r) for r in native),
        "invalid control times")
    if any(all(t is not None and t > ms * MS for t in row) for row in native):
        return TLE
    if all(t is not None and t <= ms * MS for row in native for t in row):
        return AC
    return None


def drift(names, old, new, *, runs=1):
    """A censored run has a verdict but cannot supply an uncensored duration."""
    require(type(runs) is int and runs in (1, 2), "invalid run count")
    signed = []
    for name in names:
        a, b = old[name], new[name]
        require(len(a) == 4 and len(b) == 4 * runs and all(type(t) is int and t > 0 for t in a)
                and all(t is None or (type(t) is int and t > 0) for t in b), "invalid control times")
        if None not in b:
            signed.append(Fraction(sum(b), runs * sum(a)))
    return dict(inputs=len(names), censored=len(names) - len(signed),
                median_ratio=float(median(signed)) if signed else None,
                factors=device_metrics.spread(device_metrics.factor(v, 1) for v in signed) if signed else None)


def endpoint(ms, target, installed, actual):
    """Use the preregistered direction. Retain split votes in the denominator."""
    expected = TLE if target["miss"] else AC
    require(type(ms) is int and ms > 0 and ms == target["ms"] and type(target["miss"]) is bool
            and target["window"][0] <= ms <= target["window"][1] and ms < target["control"]
            and actual in (AC, TLE, None) and len(installed) == 4
            and all(type(t) is int and t > 0 and (t <= ms * MS) == target["miss"] for t in installed),
            "prediction outside selected window")
    return "mixed" if actual is None else "confirmed" if expected == actual else "refuted"


def examine(selection, specs, data, votes, controls, *, runs=1, clients=CLIENTS):
    """All four builds share a grid. Mark only the selected limit for each target."""
    builds = defaultdict(list)
    for spec in specs:
        problem, build, _ = spec["case"].split("/", 2)
        require(list(spec["fixed"]) == selection["grids"][problem], "different window grid")
        builds[problem + "/" + build].append(spec["case"])
    estimates = dict(data["readings"], **{k + "_adjusted": v for k, v in data["changed"].items()})
    require(estimates.keys() == set(clients) and len(estimates) == len(clients) and "installed" in estimates,
            "different window clients")
    verdicts = {k: [] for k in ("targeted", "others", "controls")}
    targets, rows = {}, []
    for program, names in sorted(builds.items()):
        problem = program.split("/", 1)[0]
        grid = selection["grids"][problem]
        target = selection["targets"].get(program)
        peaks = {arm: list(map(max, zip(*(estimates[arm][n] for n in names), strict=True))) for arm in clients}
        for ms in grid:
            cells = [votes[n, ms] for n in names]
            actual = trial_submissions.reference(cells)
            if ms == grid[-1]:
                role = "controls"
                require(trial_submissions.reference([data["votes"][n, ms] for n in names]) == AC,
                        "original maximum did not finish")
            elif target and ms == target["ms"]:
                role = "targeted"
                require(target["control"] == grid[-1], "different target control")
                result = endpoint(ms, target, peaks["installed"], actual)
                targets[program] = dict(ms=ms, miss=target["miss"], result=result, native=actual,
                                        control_projection=classify([controls[n] for n in names], ms, runs=runs))
            else:
                role = "others"
            verdicts[role].append((program, ms, cells, peaks))
            first = [TLE if any(c[f"cpu{cpu}"][0] == TLE for c in cells) else AC for cpu in comparison.WORKER_CPUS]
            rows.append(dict(program=program, role=role, limit_ms=ms, native=actual, first=first, peaks=peaks))
    require(targets.keys() == selection["targets"].keys(), "missing targeted decision")
    return targets, rows, verdicts


def counts(targets):
    tally = Counter(t["result"] for t in targets)
    return {k: tally[k] for k in ("confirmed", "refuted", "mixed")}


def evaluate(selected, specs, data, votes, controls, *, runs=1):
    targets, rows, parts = examine(selected, specs, data, votes, controls, runs=runs)
    by_direction = {k: counts(t for t in targets.values() if t["miss"] == miss)
                    for k, miss in (("missed_timeouts", True), ("false_timeouts", False))}
    predictions = {k: comparison.decisions(items, clients=CLIENTS, reference="installed_adjusted")
                   for k, items in parts.items()}
    matched = counts(targets.values())
    require(predictions["targeted"]["correct_out_of_four"]["installed"]
            == [matched["confirmed"], 0, 0, 0, matched["refuted"]], "inconsistent window outcomes")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                model_sha256=model.FROZEN_SHA256, requests=replay.REQUESTS_SHA256, server=replay.trial_v15r1.SERVER,
                clients=change.candidate.CLIENTS, problems=len(selected["grids"]), inputs=len(specs),
                native_launches=6 * runs * len(votes), submitted=len(rows), matched=matched, by_direction=by_direction,
                drift=drift(controls.keys(), data["native"], controls, runs=runs), predictions=predictions,
                targets=targets, decisions=rows)


def score():
    selected, specs = replay.registered()
    votes, controls = receipts(specs, [read(cpu) for cpu in comparison.WORKER_CPUS])
    groups, data = change.collect()
    original(selected, groups, data)
    return evaluate(selected, specs, data, votes, controls)


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
