"""Check if a deterministic time from the direct counters can fit the native input verdicts."""
import argparse
from collections import defaultdict
from itertools import combinations
import json

from . import (default_model as model, trial_counters, trial_entry, trial_judge_grid, trial_report_limits,
               trial_report_results, trial_stride_history, trial_stride_pairs, trial_stride_results,
               trial_submissions, trial_terminal_results, trial_tested_pairs,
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
    require(source in (trial_tested_pairs, trial_uniform_pairs, trial_stride_history), "unknown direct counter study")
    schedules = source.registrations()["schedules"] if source is trial_stride_history else trial_uniform_pairs.HISTORY
    _, data, _ = trial_update_history.collect(
        model.read_model(), source=source, schedules=trial_judge_grid.EXTENDED)
    cpus, fields = direct(source, schedules, data["readings"])
    full = compare(cpus, fields, data["votes"])
    recheck = rounds(cpus, fields, trial_report_results.references(data))
    require((full["inputs"], full["limits"], full["excluded"]) == (2220, 17760, 513)
            and recheck["pooled"]["inputs"] == 88, "different historical counter coverage")
    report = dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=source.CLIENTS,
                  direct_cpus=cpus, fields=trial_counters.FIELDS, history=full, recheck=recheck)
    if source is not trial_tested_pairs:
        report["ready"] = recent_limits(source, cpus)
    return report


def recent_limits(source, cpus):
    """Replay the same libraries on the other worker without pooling votes across workers."""
    if source is trial_stride_history:
        recent, schedules = trial_stride_pairs, tuple(trial_stride_pairs.PANELS)
        meta, panels = trial_stride_results.recordings()
        expected = (448, 5376, 354)
    else:
        require(source is trial_uniform_pairs, "unknown common counter study")
        recent, schedules = source, source.READY
        meta, panels = trial_terminal_results.recordings(source)
        expected = (384, 4608, 309)
    require(recent.CLIENTS == source.CLIENTS and meta["clients"] == dict(installed=model.R1_CLIENT, **source.CLIENTS),
            "different common counter clients")
    require(panels.keys() == {"original", "windows"}, "different common counter grids")
    recent_cpus, fields = direct(recent, schedules, panels["original"][0]["readings"])
    require(recent_cpus == cpus == meta["direct_cpus"], "different common counter CPUs")
    references = [((batch["votes"], batch["native"]), again) for batch, again in panels.values()]
    results = rounds(cpus, fields, *references)
    combined = results["pooled"]
    require((combined["inputs"], combined["limits"], combined["excluded"]) == expected,
            "different recent counter coverage")
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    clients = parser.add_mutually_exclusive_group()
    clients.add_argument("--tested", dest="source", action="store_const", const=trial_tested_pairs,
                         help="replay the earlier two-read pair on historical limits")
    clients.add_argument("--stride", dest="source", action="store_const", const=trial_stride_history,
                         help="compare byte and element cursors on both worker populations")
    parser.set_defaults(source=trial_uniform_pairs)
    args = parser.parse_args(argv)
    print(json.dumps(score(args.source), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
