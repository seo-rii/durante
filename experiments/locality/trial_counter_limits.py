"""Check if a deterministic time from the direct counters can fit the native input verdicts."""
import argparse
from collections import defaultdict
from itertools import combinations
import json

from . import (default_model as model, trial_counters, trial_entry, trial_judge_grid, trial_report_limits,
               trial_report_results, trial_submissions, trial_terminal_results, trial_tested_pairs,
               trial_uniform_pairs, trial_update_history, trial_window_repeat)
from .device_votes import AC, TLE
from collect import require


def counters(row):
    """Use the exact quantities available to both clock implementations."""
    return json.dumps({field: row[field] for field in trial_counters.FIELDS},
                      sort_keys=True, separators=(",", ":"), allow_nan=False)


def direct(source, schedules, expected):
    """Retain both repeats in CPU order for every matched case and check the corresponding projections."""
    frozen = model.read_model()
    cpus = source.PANELS[schedules[0]].cpus
    fields = {arm: {} for arm in source.CLIENTS}
    names = set(expected["installed"])
    for key in schedules:
        panel = source.PANELS[key]
        require(panel.cpus == cpus and panel.clients == source.CLIENTS, "different direct counter schedule")
        cases = source.cases(key)
        for i, cpu in enumerate(cpus):
            runs = trial_entry.checked(source.read(key, cpu), cpu, cases, frozen, panel)
            for name, rows in runs.items():
                if name not in names:
                    continue
                for arm in fields:
                    values = fields[arm].setdefault(name, [])
                    require(len(values) == 2 * i and [r["worker_ns"] for r in rows[arm]] ==
                            expected[arm][name][2 * i:2 * i + 2], "different direct counter readings")
                    values.extend(counters(r) for r in rows[arm])
    require(all(records.keys() == names and all(len(v) == 4 for v in records.values())
                for records in fields.values()), "unmatched direct counters")
    return cpus, fields


def compare(cpus, fields, votes):
    """Use the same native references for both arms and retain unresolved cells separately."""
    decisions = {k: trial_submissions.reference([cell]) for k, cell in votes.items()}
    deadlines = defaultdict(list)
    for (name, ms), answer in decisions.items():
        deadlines[name].append((ms, answer))
    names = deadlines.keys()
    reversals = [dict(case=name, passed_ms=a, timed_out_ms=b)
                 for name, limits in sorted(deadlines.items())
                 for (a, first), (b, second) in combinations(sorted(limits), 2)
                 if first == AC and second == TLE]
    result = {}
    for arm, readings in fields.items():
        require(readings.keys() >= names, "missing direct limit input")
        result[arm] = trial_report_limits.compare({n: readings[n] for n in names}, decisions, cpus=cpus)
    return dict(inputs=len(names), limits=len(decisions), excluded=sum(v is None for v in decisions.values()),
                clients=result, native_reversals=reversals)


def rounds(cpus, fields, *panels):
    grids = dict(original={}, repeat={}, pooled={})
    for first, second in panels:
        pooled = trial_window_repeat.combine(first, second)
        for name, (votes, _) in (("original", first), ("repeat", second), ("pooled", pooled)):
            require(grids[name].keys().isdisjoint(votes), "duplicate counter deadline")
            grids[name].update(votes)
    return {name: compare(cpus, fields, votes) for name, votes in grids.items()}


def score(source=trial_uniform_pairs):
    _, data, _ = trial_update_history.collect(
        model.read_model(), source=source, schedules=trial_judge_grid.EXTENDED)
    cpus, fields = direct(source, trial_uniform_pairs.HISTORY, data["readings"])
    full = compare(cpus, fields, data["votes"])
    recheck = rounds(cpus, fields, trial_report_results.references(data))
    require((full["inputs"], full["limits"], full["excluded"]) == (2220, 17760, 513)
            and recheck["pooled"]["inputs"] == 88, "different historical counter coverage")
    report = dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=source.CLIENTS,
                  direct_cpus=cpus, fields=trial_counters.FIELDS, history=full, recheck=recheck)
    if source is trial_uniform_pairs:
        meta, panels = trial_terminal_results.recordings(source)
        recent_cpus, fields = direct(source, source.READY, panels["original"][0]["readings"])
        require(recent_cpus == cpus == meta["direct_cpus"], "different common counter CPUs")
        references = [((batch["votes"], batch["native"]), again) for batch, again in panels.values()]
        report["ready"] = rounds(cpus, fields, *references)
        combined = report["ready"]["pooled"]
        require((combined["inputs"], combined["limits"], combined["excluded"]) == (384, 4608, 309),
                "different recent counter coverage")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tested", action="store_true", help="replay the earlier two-read pair on historical limits")
    args = parser.parse_args()
    print(json.dumps(score(trial_tested_pairs if args.tested else trial_uniform_pairs), indent=2, allow_nan=False))
