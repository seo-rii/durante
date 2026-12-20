"""Score the paired compute clients on the earlier programs and two unseen problems."""
import json

from . import (default_model as model, trial_client_comparison as comparison, trial_compute_pairs as study,
               trial_deadline_conflicts as conflicts, trial_grid_results as repeated, trial_judge_grid as grid,
               trial_update_history as history, trial_update_score as updates, trial_v15r1 as worker)
from collect import require


def align(rows, decisions):
    """Match all four installed peaks and the original verdict before using repeated votes."""
    index = {(r["program"], r["limit_ms"]): r for r in decisions}
    require(len(index) == len(decisions), "duplicate submission")
    matched, seen = [], set()
    for row in rows:
        key = row["program"], row["ms"]
        require(key in index and key not in seen, "missing or repeated submission")
        seen.add(key)
        item = index[key]
        peaks = item["peaks"]
        require(peaks.keys() == set(comparison.CLIENTS) and peaks["installed"] == row["peaks_ns"]
                and item["native"] == row["original"] and all(
                    len(v) == 4 and all(type(t) is int and t > 0 for t in v) for v in peaks.values()),
                "different submission or estimate")
        matched.append(dict(row, estimates=peaks))
    return matched


def recheck(earlier, data):
    """Reuse the selection made with the installed client only."""
    result = repeated.score()
    decisions = conflicts.initial(earlier, dict(data, changed={}))
    rows = align(result["rows"], decisions)
    outcomes = {}
    for role, baseline in result["outcomes"].items():
        part = [r for r in rows if r["role"] == role]
        outcomes[role] = {}
        for arm in comparison.CLIENTS:
            values = [dict(r, peaks_ns=r["estimates"][arm]) for r in part]
            counts = {k: repeated.tally(values, k) for k in ("original", "repeat", "pooled")}
            outcomes[role][arm] = counts
            if arm == "installed":
                require(all(counts[k] == baseline[k] for k in counts), "different installed recheck")
    return dict(selection=result["selection"], cases=result["cases"], native_launches=result["native_launches"],
                outcomes=outcomes, targets=[r for r in rows if r["role"] == "targeted"])


def score(*, source=study):
    """Keep the same 73 problem groups and votes when comparing a later direct client."""
    groups, data, direct = history.collect(model.read_model(), source=source, schedules=(*grid.SCHEDULES, worker.COMPUTE))
    result = history.report(groups, data, direct, source)
    fresh = groups["compute"]
    earlier = set().union(groups["history"], *(groups[name] for _, name in grid.SCHEDULES))
    require(fresh == {r["name"] for r in study.cases("compute")}
            and earlier.isdisjoint(fresh) and earlier | fresh == data["targets"].keys(),
            "incomplete transfer comparison")
    problems = {p: updates.summarize({n for n in fresh if n.split("/", 1)[0] == p}, **data)
                for p in worker.COMPUTE_SET.studies}
    return dict(**result, checks=study.registrations(), requests=worker.COMPUTE_SET.registration,
                earlier=updates.summarize(earlier, **data), new_problems=problems,
                recheck=recheck(earlier, data))


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
