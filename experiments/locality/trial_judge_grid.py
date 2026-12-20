"""Can one ordinary installed run predict native judging over the original limits?"""
import argparse
import json

from . import (default_model as model, trial_candidate, trial_change_ratios, trial_client_comparison as comparison,
               trial_deadline_conflicts as conflicts, trial_ranking, trial_v15r1 as worker, worker_clock)
from collect import require


CLOCKS = ("raw", "worker")
# Freeze the 71-problem comparison and its follow-up selection together.
SCHEDULES = (worker.LATER, worker.PROSPECTIVE, worker.BRANCHES, worker.XOR,
             worker.CHANGES, worker.KEYSLOTS, worker.UPDATES, worker.OPERANDS)
EXTENDED = (*SCHEDULES, worker.COMPUTE, worker.REUSE)


def collect(groups):
    """Use both clocks on the exact same installed receipts. No direct runs or selected limits."""
    readings = {arm: {} for arm in CLOCKS}
    native, votes, costs, batches = {}, {}, {}, {}
    for batch, group in groups.items():
        trial_ranking.build_grid(group["specs"])
        for index, spec in enumerate(group["specs"]):
            problem, label = key = spec["problem"], spec["label"]
            name = spec["case"]
            require(name == problem + "/" + label and name not in native
                    and batches.setdefault(problem, batch) == batch, "duplicate or unmatched case")
            times = group["finishes"][key]
            require(len(times) == 2 and all(len(r) == 3 for r in times), "missing native repeat")
            native[name] = [n for runs in times for n in runs[1:]]
            costs[name] = group["metered_ns"][name]
            require(len(native[name]) == 4 and all(type(n) is int and n > 0 for n in (*native[name], costs[name])),
                    "invalid native or installed cost")
            samples = [group["samples"][*key, cpu] for cpu in comparison.WORKER_CPUS]
            require(all(len(pair) == 2 for pair in samples), "missing installed repeat")
            readings["raw"][name] = [s[0] for pair in samples for s in pair]
            readings["worker"][name] = [worker_clock.WORKER.project(*s, ticks=model.TICKS)
                                        for pair in samples for s in pair]
            for ms in group["deadlines"]:
                votes[name, ms] = group["cells"][index, ms]
    return dict(readings=readings, native=native, votes=votes, costs=costs, batches=batches)


def bands(rows, arm):
    """Decisions that stay on the same side of the limit under a 1.30× or 2× change."""
    return [worker.outside_bands([(row["peaks"][arm][i], row["limit_ms"] * 1_000_000, row["native"])
                                  for row in rows if row["native"] is not None]) for i in (0, 2)]


def summarize(data, problems):
    names = {k for k in data["native"] if k.split("/", 1)[0] in problems}
    require(names and problems == {n.split("/", 1)[0] for n in names}, "unknown problem group")
    targets = {k: sum(data["native"][k]) for k in names}
    report = comparison.summarize(names, targets, data["readings"], data["votes"], clients=CLOCKS, reference="worker")
    methods = trial_change_ratios.summarize(names, data["native"], data["readings"])
    rows = conflicts.initial(names, dict(data, changed={}))
    errors = report["submissions"]["correct_out_of_four"]
    bounds = {}
    for arm in CLOCKS:
        bound = conflicts.bound(rows, arm)
        require((bound["settled"], bound["current_errors"]) == (sum(errors[arm]), errors[arm][0]),
                "inconsistent submission comparison")
        bounds[arm] = bound
    cost = sum(data["costs"][n] for n in names)
    native = sum(targets.values())
    return dict(problems=len(problems), **report, methods=methods,
                submission_bands={arm: bands(rows, arm) for arm in CLOCKS}, submission_bounds=bounds,
                native_cpu_ns=native, installed_cpu_ns=cost, mean_over_native=cost / native)


def score(*, extended=False):
    schedules = EXTENDED if extended else SCHEDULES
    groups, cost, _ = trial_candidate.acquire(model.read_model(), schedules)
    data = collect(groups)
    all_problems = set(data["batches"])
    later_batches = {name for _, name in schedules}
    later = {p for p, batch in data["batches"].items() if batch in later_batches}
    calibration = all_problems - later
    full = summarize(data, all_problems)
    require(cost["receipts"] == 4 * full["cases"] and cost["metered_cpu_ns"] == full["installed_cpu_ns"]
            and cost["acquisition"]["native_total_x2_ns"] == full["native_cpu_ns"], "different installed cost")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, installed=model.R1_CLIENT,
                model_sha256=model.FROZEN_SHA256, clock=worker_clock.WORKER._asdict(),
                worker_cpus=comparison.WORKER_CPUS, worker_receipts=cost["receipts"],
                native_launches=sum(len(r) for cell in data["votes"].values() for r in cell.values()),
                batches=dict(sorted(data["batches"].items())), calibration=summarize(data, calibration),
                later=summarize(data, later), overall=full)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="include all 75 problems at their original limits")
    print(json.dumps(score(extended=parser.parse_args().extended), indent=2, allow_nan=False))
