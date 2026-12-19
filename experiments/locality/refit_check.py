"""Offline counterfactual. Change the training counts, never the deployed prices.

Both fits use the same 984 development labels, calibration walks, features
and penalty search. Always predict on the current counters. Worker receipts
are checked against the frozen model before doing any hypothetical scoring.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from statistics import median

from . import contest, cutoff_replay, default_model as model, limit_stability, parallel
from . import peer, revision, transfer_replay, validation, worker_replay
from collect import require


def paired(rows, frozen, refit):
    """Count both directions, including transitions right on the 30% boundary."""
    errors = defaultdict(list)
    gains = losses = 0
    for row, before, after in zip(rows, frozen, refit, strict=True):
        target = model.native.twice_median(row["gce_samples_ns"])
        a, b = (Fraction(abs(2 * ns - target), target) for ns in (before, after))
        errors[row["problem"]].append((a, b))
        gains += 10 * b <= 3 < 10 * a
        losses += 10 * a <= 3 < 10 * b
    better = worse = 0
    for pairs in errors.values():
        a, b = map(median, zip(*pairs))
        better += b < a
        worse += b > a
    result = {key: peer.compare(rows, estimates) for key, estimates in
              (("original", frozen), ("refit", refit))}
    require(result["refit"]["within_30pct"] - result["original"]["within_30pct"] == gains - losses,
            "paired 30% boundary disagrees with summary")
    return dict(**result, gained_30pct=gains, lost_30pct=losses,
                problems=dict(n=len(errors), median_better=better, median_worse=worse))


def excluded(original, current, anchors, *, by_problem=False):
    """Hold each group out of penalty selection as well as price fitting."""
    tested, before, after = [], [], []
    selected = {"original": Counter(), "refit": Counter()}
    for original_fold, current_fold in zip(
            revision.splits(original, current, anchors, by_problem=by_problem),
            revision.splits(current, current, anchors, by_problem=by_problem), strict=True):
        key, train, rows = original_fold
        other, updated, test = current_fold
        require(key == other and rows == test, "mismatched held-out sets")
        prices = {"original": model.fit(train, anchors=anchors), "refit": model.fit(updated, anchors=anchors)}
        for label, fit in prices.items():
            selected[label][fit["ridge"]] += 1
        estimates = validation.times(rows, prices)
        tested.extend(rows)
        before.extend(estimates["original"])
        after.extend(estimates["refit"])
    require(len(tested) == len(current), "missing held-out cases")
    return dict(paired(tested, before, after), penalties=selected)


def worker_inputs(frozen):
    direct, seeds = worker_replay.fixed()
    runs = worker_replay.checked_runs(direct + seeds, [revision.read(path) for path in
                                     (worker_replay.ARCHIVE, *worker_replay.REPEATS)], frozen)
    replay = [run[:len(direct)] for run in runs]
    for source in (cutoff_replay.panel, cutoff_replay.recombined_limits):
        count, requests = cutoff_replay.schedule(source)
        data, *captures = map(revision.read, cutoff_replay.archives(source))
        fixed = cutoff_replay.transfer.validated_rows(source, data, check=cutoff_replay.registration)
        extra = worker_replay.checked_runs(fixed, captures, frozen, count=count, requests=requests)
        for run, rows in zip(replay, extra, strict=True):
            run.extend(rows)
    for run in replay:
        limit_stability.check_registrations(run, 255, 662)
    return replay, runs[0][len(direct):]


def clock_prices(frozen):
    """Lower bounds on the full price using only nondecreasing live totals."""
    p = frozen["prices"]
    require(all(type(x) is int and x >= 0 for costs in (p, frozen["rep_prices"]) for x in costs.values()),
            "clock projection requires nonnegative charges")
    keys = model.native.BASE
    cheapest = min(p[k] for k in keys)
    return dict(typed={"prices": dict(launch=p["launch"], **{k: p[k] for k in keys})},
                untyped={"prices": dict(launch=p["launch"], **dict.fromkeys(keys, cheapest))})


def deadlines(rows, prices):
    cells = (limit_stability.decisions(rows[:66], prices)
             + limit_stability.decisions(rows[66:231], prices, additional=True)
             + cutoff_replay.decisions(rows[231:], prices))
    result = contest.distinct_limits(rows, cells)
    require((result["n"], result["split"]) == (624, 12), "registered limits changed")
    return {k: result[k] for k in ("n", "split", "native_timeouts", "false_pass", "false_timeout")}


def score(*, by_problem=False):
    original, current, external, _, _ = revision.validate(revision.read())
    frozen = model.read_model()
    anchors = model.calibration_walks(frozen["engine"])
    prices, held_out = {}, {}
    for label, source in (("original", original), ("refit", current)):
        prices[label], held_out[label] = model.fit(source, anchors=anchors, cross_fit=True, comparison_rows=current)
    require(all(prices["original"][k] == frozen[k] for k in ("prices", "rep_prices")),
            "original prices differ from frozen model")
    report = dict(authority="diagnostic_only", client=model.NEW_CLIENT, model_sha256=model.fingerprint(frozen),
                  penalties={name: fit["ridge"] for name, fit in prices.items()},
                  development=paired(current, held_out["original"], held_out["refit"]),
                  excluded_panel=excluded(original, current, anchors))
    if by_problem:
        report["excluded_problem"] = excluded(original, current, anchors, by_problem=True)

    runs, seeds = worker_inputs(frozen)
    report["worker_limits"] = {label: [deadlines(rows, fit) for rows in runs] for label, fit in prices.items()}
    # A final count below the limit rules out an earlier strict crossing.
    # Crossing at completion does not establish when a worker could stop.
    report["clock_only"] = {label: [deadlines(rows, fit) for rows in runs]
                            for label, fit in clock_prices(frozen).items()}
    studies = {source: [row for row in external if row["reference"] == source]
               for source in ("aonohako_wait_rusage", "standalone_wait4")}
    require(sum(map(len, studies.values())) == len(external), "unexpected independent reference")
    studies.update(parallel=parallel.load(), seeded_worker=seeds, first_52=[], latest_187=[])
    for panel, _, rows in transfer_replay.registered():
        studies["latest_187" if panel in transfer_replay.THIRD else "first_52"].extend(rows)
    report["external"] = {}
    for name, rows in studies.items():
        estimates = validation.times(rows, prices)
        report["external"][name] = paired(rows, estimates["original"], estimates["refit"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nested-problems", action="store_true", help="also select penalties inside 74 problem folds")
    args = parser.parse_args()
    print(json.dumps(score(by_problem=args.nested_problems), indent=2, sort_keys=True, allow_nan=False))
