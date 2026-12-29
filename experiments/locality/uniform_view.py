"""Render two offline worker comparisons under one shared percentage of a frozen clock."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from fractions import Fraction
from itertools import accumulate
import json
from math import inf
from pathlib import Path

from . import (default_model as model, trial_client_comparison as comparison, trial_compute_repeat,
               trial_deadline_conflicts as conflicts, trial_judge_grid, trial_native_cost,
               trial_ready, trial_terminal_results, trial_uniform_pairs as previous,
               trial_update_history, trial_v15r1 as worker)
from .device_votes import AC, TLE
from collect import require


def thresholds(ms, estimates):
    """Last integer percentages allowing all four or at least one prediction to pass."""
    require(type(ms) is int and ms > 0 and isinstance(estimates, (list, tuple)) and len(estimates) == 4
            and all(type(t) is int and t > 0 for t in estimates), "invalid percentage comparison")
    scaled_limit = 100 * ms * 1_000_000
    first, last = scaled_limit // max(estimates), scaled_limit // min(estimates)
    require(last < 2**53, "inexact percentage comparison")
    return [first, last]


def population(rows):
    """Determine submission peaks before moving the common clock. Never pool worker builds."""
    problems, bounds = {}, {}
    for arm in comparison.CLIENTS:
        limit = conflicts.bound(rows, arm)
        bounds[arm] = {k: limit[k] for k in ("settled", "excluded", "current_errors",
                                             "rate_errors", "monotone_errors")}
    for row in rows:
        problem, separator, build = row["program"].partition("/")
        require(problem and separator and build and row["peaks"].keys() == bounds.keys(),
                "different percentage comparison")
        data = problems.setdefault(problem, dict(mixed=0, cells=[]))
        if row["native"] is None:
            data["mixed"] += 1
            continue
        cell = {arm: thresholds(row["limit_ms"], row["peaks"][arm]) for arm in bounds}
        data["cells"].append(dict(late=row["native"] == TLE, **cell))
    return dict(problems=dict(sorted(problems.items())), bounds=bounds)


def common_rate(history, ready, arm):
    """Minimize errors on either server first, breaking ties by errors on the other."""
    def crossings(rows, verdict):
        # One correct prediction keeps a split case out of the unanimous errors.
        choose = min if verdict == AC else max
        return sorted(Fraction(r["limit_ms"] * 1_000_000, choose(r["peaks"][arm]))
                      for r in rows if r["native"] == verdict)

    curves = [(crossings(rows, AC), crossings(rows, TLE)) for rows in (history, ready)]
    starts = {0}
    for passes, timeouts in curves:
        starts.update(passes)
        starts.update(timeouts)

    # At equality the observation still passes. Inspect the interval immediately
    # to the right of each exact crossing, including all ties on both servers.
    def errors(start, passes, timeouts):
        return bisect_right(passes, start) + len(timeouts) - bisect_right(timeouts, start)

    pairs = {(errors(start, *curves[0]), errors(start, *curves[1])) for start in starts}
    history_min, ready_at_history_min = min(pairs)
    ready_min, history_at_ready_min = min((b, a) for a, b in pairs)
    return dict(history_min=history_min, ready_min=ready_min,
                ready_at_history_min=ready_at_history_min, history_at_ready_min=history_at_ready_min)


def common_monotone(history, ready, arm, *, unanimous=False):
    """Bound one order-preserving conversion, keeping the two populations separate.

    Use the most favorable peak for a verdict unless all four repeats
    must be correct. A nondecreasing map preserves both extrema.
    """
    groups = defaultdict(list)
    deadlines = set()
    for population_id, rows in enumerate((history, ready)):
        for row in rows:
            if row["native"] is None:
                continue
            passed = row["native"] == AC
            peak = (max if passed == unanimous else min)(row["peaks"][arm])
            groups[peak].append((population_id, row["limit_ms"], passed))
            deadlines.add(row["limit_ms"])

    # Round each output up to the first deadline it passes. Infinity
    # represents missing every deadline. Equal peaks must move together.
    outputs = sorted(deadlines) + [inf]
    ordered = [groups[peak] for peak in sorted(groups)]

    def optimum(first):
        # best[j] is the smallest pair of error counts attainable so far
        # with the last converted time at most outputs[j].
        best = [(0, 0)] * len(outputs)
        for group in ordered:
            costs = []
            for time, (a, b) in zip(outputs, best, strict=True):
                for cohort, ms, passed in group:
                    if (time <= ms) != passed:
                        if cohort == first:
                            a += 1
                        else:
                            b += 1
                costs.append((a, b))
            best = list(accumulate(costs, min))
        return best[-1]

    # To preserve every pass, each peak is capped by all passing deadlines
    # at that peak or higher. Choosing every cap simultaneously is feasible
    # and catches as many timeouts as possible in both populations.
    ceiling = inf
    missed = [0, 0]
    for group in reversed(ordered):
        for _, ms, passed in group:
            if passed:
                ceiling = min(ceiling, ms)
        for cohort, ms, passed in group:
            if not passed and ceiling <= ms:
                missed[cohort] += 1

    h, r_at_h = optimum(0)
    r, h_at_r = optimum(1)
    return dict(history_min=h, ready_min=r, ready_at_history_min=r_at_h, history_at_ready_min=h_at_r,
                history_missed_without_false=missed[0], ready_missed_without_false=missed[1])


def costs(report):
    """Direct controls have the same CPUs on both sides. The installed worker has different launches."""
    def ratios(group):
        return dict(cases=group["cases"], **{arm: group["clients"][arm]["over_native"]
                                            for arm in trial_native_cost.ARMS})

    return dict(all=ratios(report["overall"]), short=ratios(report["by_native_mean"]["up_to_4_ms"]))


def payload(*, stride=False):
    require(type(stride) is bool, "invalid common clock selection")
    if stride:
        from . import trial_stride_history as source, trial_stride_pairs as recent, trial_stride_results as results
        ready_keys = tuple(recent.PANELS)
        ready_problems = 14
    else:
        source = recent = previous
        results = trial_terminal_results
        ready_keys = previous.READY
        ready_problems = 12
    plan = source.registrations()
    require(source.CLIENTS == recent.CLIENTS == plan["clients"] and plan["cpus"] == (4, 6)
            and tuple(k for k in source.PANELS if k not in ready_keys) == previous.HISTORY
            and len(ready_keys) * 2 == ready_problems, "different common clock schedules")
    _, history, direct = trial_update_history.collect(
        model.read_model(), source=source, schedules=trial_judge_grid.EXTENDED)
    require(direct.keys() == set(previous.HISTORY) and all(item["clients"] == source.CLIENTS
            and item["cpus"] == plan["cpus"] for item in direct.values()), "different historical clients")
    original = conflicts.initial(set(history["targets"]), dict(history, changed={}))
    meta, panels = results.recordings(recent)
    require(meta["clients"] == dict(installed=model.R1_CLIENT, **plan["clients"])
            and worker.SERVER != meta["server"] == trial_ready.SERVER
            and meta["direct_cpus"] == plan["cpus"], "different common clients")
    ready_rows = []
    for data, again in panels.values():
        grid = trial_compute_repeat.evaluate(data["readings"], (data["votes"], data["native"]), again)
        ready_rows.extend(dict(program=r["program"], limit_ms=r["ms"], native=r["pooled"], peaks=r["peaks_ns"])
                          for r in grid["rows"])
    earlier, later = population(original), population(ready_rows)
    shared = {arm: common_rate(original, ready_rows, arm) for arm in comparison.CLIENTS}
    monotone = {arm: common_monotone(original, ready_rows, arm) for arm in comparison.CLIENTS}
    strict = {arm: common_monotone(original, ready_rows, arm, unanimous=True) for arm in comparison.CLIENTS}
    for arm, pair in shared.items():
        require(pair["history_min"] == earlier["bounds"][arm]["rate_errors"]
                and pair["ready_min"] == later["bounds"][arm]["rate_errors"], "different common rate bounds")
        require(monotone[arm]["history_min"] == earlier["bounds"][arm]["monotone_errors"]
                and monotone[arm]["ready_min"] == later["bounds"][arm]["monotone_errors"],
                "different common monotone bounds")
    require((len(original), len(ready_rows)) == (2400, ready_problems * 4 * 12)
            and (len(earlier["problems"]), len(later["problems"])) == (75, ready_problems)
            and earlier["problems"].keys().isdisjoint(later["problems"]), "different comparison coverage")
    history_cost = trial_native_cost.score(source)
    recent_cost = trial_native_cost.compare(recent, {key: recent.PANELS[key] for key in ready_keys})
    require(not recent_cost["without_controls"] and recent_cost["overall"]["cases"] == ready_problems * 32,
            "different recent native controls")
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False, clients=meta["clients"], shared=shared,
                comparison="stride" if stride else "uniform",
                model_sha256=model.FROZEN_SHA256, monotone=monotone, strict=strict,
                history=dict(**earlier, costs=costs(history_cost), server=worker.SERVER),
                ready=dict(**later, costs=costs(recent_cost), server=meta["server"]))


def html(*, stride=False):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    require(template.count("__PAYLOAD__") == 1, "unexpected common clock template")
    data = json.dumps(payload(stride=stride), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace("__PAYLOAD__", data.replace("<", r"\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stride", action="store_true", help="compare the two cursor clients on 75 and 14 problems")
    print(html(stride=parser.parse_args().stride))
