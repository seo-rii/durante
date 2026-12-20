"""Score the saved-register client without changing any prices or revisiting the calibration."""
from collections import Counter
import json
from random import Random
from statistics import median, quantiles

from . import (default_model as model, trial_client_comparison as comparison, trial_compute_repeat as repeat,
               trial_compute_score as compute, trial_deadline_conflicts as conflicts, trial_judge_grid as grid,
               trial_saved_update as study, trial_timeout_inputs, trial_update_history as history,
               trial_update_score as updates, trial_v15r1 as worker)
from collect import require


def cost_by_problem(times):
    """Resample entire problems, keeping both CPUs, every build and all repetitions together."""
    before, after = times["base"], times["plus"]
    require(before and before.keys() == after.keys(), "different direct timing cases")
    base, plus = Counter(), Counter()
    for name in before:
        problem = name.split("/", 1)[0]
        for totals, values in ((base, before), (plus, after)):
            require(type(values[name]) is int and values[name] > 0, "invalid direct CPU time")
            totals[problem] += values[name]
    pairs = [(base[k], plus[k]) for k in sorted(base)]
    ratios = [b / a for a, b in pairs]
    rng = Random(77)
    draws = []
    for _ in range(10_000):
        a, b = zip(*rng.choices(pairs, k=len(pairs)))
        draws.append(sum(b) / sum(a))
    cutoffs = quantiles(draws, n=40, method="inclusive")
    return dict(cases=len(before), problems=len(pairs), faster_problems=sum(r < 1 for r in ratios),
                ratio=sum(plus.values()) / sum(base.values()), median_problem_ratio=median(ratios),
                interval=[cutoffs[0], cutoffs[-1]])


def summarize(names, data):
    result = updates.summarize(names, **data)
    rows = conflicts.initial(names, dict(data, changed={}))
    bounds = {arm: conflicts.bound(rows, arm) for arm in comparison.CLIENTS}
    for arm, bound in bounds.items():
        counts = result["submissions"]["correct_out_of_four"][arm]
        require((bound["settled"], bound["current_errors"]) == (sum(counts), counts[0]),
                "different submission references")
    return dict(**result, problems=len({n.split("/", 1)[0] for n in names}),
                submission_bounds=bounds, submission_bands={arm: grid.bands(rows, arm) for arm in comparison.CLIENTS})


def score():
    groups, data, direct = history.collect(model.read_model(), source=study, schedules=grid.EXTENDED)
    report = history.report(groups, data, direct, study)
    cost = cost_by_problem(data["times"])
    require(all(cost[k] == report["direct_cost"][k] for k in ("cases", "ratio")), "different direct totals")
    all_names = set(data["targets"])
    fresh = groups["reuse"]
    development = all_names - fresh
    old = development - groups["compute"]
    require(fresh == {s["name"] for s in study.cases("reuse")}
            and groups["compute"] == {s["name"] for s in study.cases("compute")}
            and old == set().union(groups["history"], *(groups[k] for _, k in grid.SCHEDULES)),
            "different saved update groups")

    repeats, problems = {}, {}
    inputs = dict(overall=trial_timeout_inputs.compare(data["votes"], data["readings"]))
    for pair, reader in ((worker.COMPUTE, repeat.read), (worker.REUSE, repeat.read_reuse)):
        key = pair[1]
        names = groups[key]
        repeats[key], inputs[key] = trial_timeout_inputs.recheck(names, data, pair, reader)
        for unit in ("input_limits", "submissions"):
            require(repeats[key]["results"]["original"][unit] == report["original"][key][unit],
                    "different original predictions")
        for problem in worker.TRANSFERS[key].studies:
            subset = {n for n in names if n.startswith(problem + "/")}
            problems[problem] = updates.summarize(subset, **data)

    return dict(**report, checks=study.registrations(), direct_stability=cost, earlier=summarize(old, data),
                development=summarize(development, data), transfer=summarize(fresh, data),
                overall=summarize(all_names, data), problems=problems, repeats=repeats, timeout_inputs=inputs,
                recheck=compute.recheck(old, data))


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
