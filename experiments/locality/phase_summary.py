"""Compare one meter reading to CPU times and actual Aonohako votes, with no fitted scale."""
import argparse
from collections import Counter
from fractions import Fraction
import json

from . import (default_model as model, device_metrics as metrics, phase_replay, trial_duration, trial_growth,
               trial_limits as limits, trial_replay as replay, trial_stability, trial_worker as worker,
               walk_measure as trial)
from collect import require


def acquisition_cost(panels):
    """Total CPU of one pass and both passes, normalized to the same case mix."""
    elapsed = {}
    for arm in ("base", "plus"):
        first = both = native = measured = 0
        for panel in panels.values():
            data = panel["arms"][arm]
            both += data["cpu_ns"]
            for pair in data["timings"].values():
                require(len(pair) == len(trial.CPUS), "missing timing")
                for row in pair:
                    first += row["first"]["cpu_ns"]
                    native += model.native.twice_median(row["references"])
                    measured += 1
        require(0 < first < both and native > 0, "incomplete CPU totals")
        elapsed[arm] = dict(measured=measured, first_ns=first, both_ns=both,
                            first_over_native=2 * first / native, mean_over_native=both / native)
        if arm == "base":
            reference, size = native, measured
        require(native == reference and measured == size, "different reference mix")
    elapsed["native_total_x2_ns"] = reference
    elapsed["plus_over_base"] = elapsed["plus"]["both_ns"] / elapsed["base"]["both_ns"]
    return elapsed


def agreement(panels):
    """Repeatability includes changing CPU and ASLR. Use all four individual estimates."""
    results = {}
    for arm in ("base", "plus"):
        spans = []
        for panel in panels.values():
            for pair in panel["arms"][arm]["timings"].values():
                readings = [n for row in pair for n in row["estimates"]]
                require(len(pair) == 2 and all(len(row["estimates"]) == 2 for row in pair)
                        and min(readings) > 0, "missing repetitions")
                spans.append(Fraction(max(readings), min(readings)))
        results[arm] = dict(metrics.spread(spans), equal=spans.count(1),
                            within_one_percent=sum(x * 100 <= 101 for x in spans))
    return results


def gap_band(pair, ms):
    """Smallest separation on both cores, using later readings at the highest limit."""
    targets = [r["target_x2"] for r in pair]
    edge = 2_000_000 * ms
    require([r["cpu"] for r in pair] == list(trial.CPUS) and min(targets) > 0 and edge > 0,
            "invalid CPU comparison")
    # Inclusive thresholds. Put a disagreement on the side of the
    # deadline in the closest group regardless of either timing.
    for ratio in (200, 150, 125):
        if 100 * min(targets) >= ratio * edge or ratio * max(targets) <= 100 * edge:
            return str(ratio)
    return "near"


def margins(cases, cells, observed, *, maximum=worker.MAX_LIMIT):
    """Measure decisions on both CPUs by distance from an independent deadline."""
    def empty():
        return dict(correct=0, false_timeouts=0, missed_timeouts=0)

    bands = {key: dict(n=0, split=0, timeout=0, **{k: empty() for k in worker.READINGS})
             for key in ("near", "125", "150", "200")}
    for (i, ms), cell in cells.items():
        case = cases[i]
        pair = observed.get((case["problem"], case["label"]))
        if ms == maximum or not pair:
            continue
        bucket = bands[gap_band(pair, ms)]
        later = set(cell["cpu0"][1:] + cell["cpu2"][1:])
        if len(later) != 1:
            bucket["split"] += 1
            continue
        actual = later.pop() == limits.votes.TLE
        bucket["n"] += 1
        bucket["timeout"] += actual
        for key in worker.READINGS:
            if key == "worker":
                readings = [cell[f"cpu{cpu}"][0] == limits.votes.TLE for cpu in trial.CPUS]
            else:
                readings = [r[key] > ms * 1_000_000 for r in pair]
            outcome = "correct" if readings == [actual, actual] else (
                "missed_timeouts" if actual else "false_timeouts")
            bucket[key][outcome] += 1
    return bands


def worker_score(groups, campaign=phase_replay.PHASE, *, completed=None):
    """Pool by original case and deadline. No averaging rates across panels."""
    cases, cells, observed, panels = [], {}, {}, {}
    repeated = {}
    sources = Counter()
    groups = tuple(groups)
    require(groups and len({b.deadlines for b, _ in groups}) == 1, "mixed worker deadlines")
    deadlines = groups[0][0].deadlines
    for batch, study in groups:
        require(study["candidate"] == campaign.candidate and study["panels"].keys() == batch.studies.keys()
                and panels.keys().isdisjoint(batch.studies), "mixed or repeated worker study")
        panels.update(study["panels"])
    for batch, study in groups:
        specs = limits.registered(batch)
        runs = [limits.read(c, batch) for c in trial.CPUS]
        finished = worker.completed(runs, specs, max(deadlines), deadlines=deadlines)
        sources.update(t["receipt"]["result"]["cpu_accounting"]["selected_source"] for r in runs
                       for g in r["rows"] for t in g["trials"])
        observed.update(worker.observations(study["panels"], finished))
        repeated.update(trial_stability.bounds(study["panels"], finished))
        offset = len(cases)
        for (i, ms), votes in limits.vote_cells(runs, specs, deadlines=deadlines).items():
            cells[offset + i, ms] = votes
        cases.extend(specs)
    require(len(cells) == len(cases) * len(deadlines), "incomplete deadline grid")
    if completed is not None:
        require(completed.keys().isdisjoint(observed), "repeated completed input")
        completed.update(observed)
    scores = {arm: limits.predictions(cases, cells, panels, arm, deadlines=deadlines) for arm in ("base", "plus")}
    by_arm = {}
    for arm, score in scores.items():
        by_arm[arm] = {k: score[k] for k in ("held_out", "winners", "boundaries", "prediction_flips")}
    return dict(cases=len(cases), launches=len(cells) * 6, completed=len(observed),
                times=worker.summarize(panels, observed), decisions=by_arm, cpu_source=dict(sources),
                stability=trial_stability.summarize(cases, repeated),
                growth=trial_growth.summary(panels, cases, observed),
                by_limit=trial_duration.deadlines(cells, scores),
                deadlines=deadlines, margins=margins(cases, cells, observed, maximum=max(deadlines)))


def combined(groups, completed):
    """Add counts across disjoint grids after scoring each at its own limits."""
    def total(*keys):
        count = 0
        for data in groups:
            for key in keys:
                data = data[key]
            count += data
        return count

    clocks = {}
    for key in worker.READINGS:
        methods = ("times", "methods")
        orders = {gap: dict(n=total(*methods, gap, "n"), correct=total(*methods, gap, key, "both"))
                  for gap in ("agreed", "agreed_125")}
        clocks[key] = dict(**orders, pairs=total(*methods, "n"),
                           ratio_130=total(*methods, key, "worse_of_two", "within", "130"),
                           time_130=total("times", "absolute", key, "within", "130"))
    decisions = {}
    for name, source, reading in trial_duration.PREDICTIONS:
        key = ("decisions", source)
        result = {k: total(*key, "held_out", reading, k)
                  for k in ("n", "correct", "missed_timeouts", "false_timeouts")}
        decisions[name] = dict(**result, separated=total(*key, "winners", "n"),
                               winners=total(*key, "winners", reading, "correct"))
    margins = {}
    for band in groups[0]["margins"]:
        values = {name: total("margins", band, name, "correct") for name in worker.READINGS}
        margins[band] = dict(n=total("margins", band, "n"), split=total("margins", band, "split"), **values)
    return dict(cases=total("cases"), completed=total("completed"), launches=total("launches"),
                times=clocks, decisions=decisions, margins=margins, duration=trial_duration.times(completed),
                stability={k: {field: total("stability", k, field) for field in counts}
                           for k, counts in groups[0]["stability"].items()},
                by_limit=trial_duration.sum_deadlines(groups))


HISTORY = dict(transfer=limits.TRANSFER, extension=limits.EXTENSION, holdout=limits.HOLDOUT,
               arithmetic=limits.ARITHMETIC, sequences=limits.SEQUENCES, sustained=limits.SUSTAINED,
               complexity=limits.COMPLEXITY, thresholds=limits.THRESHOLDS, affine=limits.AFFINE,
               access=limits.ACCESS, transfers=limits.TRANSFERS, arrays=limits.ARRAYS,
               records=limits.RECORDS, routes=limits.ROUTES, queries=limits.QUERIES, lineage=limits.LINEAGE,
               strings=limits.STRINGS, searches=limits.SEARCHES, workloads=limits.WORKLOADS,
               scans=limits.SCANS, structures=limits.STRUCTURES, grids=limits.GRIDS,
               challenges=limits.CHALLENGES, arrangements=limits.ARRANGEMENTS)


def studies(campaign):
    measured = phase_replay.registered(campaign)
    # A campaign remeasures older panels. Only the studies registered
    # on that same candidate may supply a new reference without replay.
    batches = {}
    for key, batch in HISTORY.items():
        if key not in measured:
            if not all(study.clients["plus"] == campaign.candidate for study in batch.studies.values()):
                continue
            measured[key] = replay.transfer_score(batch.studies)
        batches[key] = batch
    for key, controls in phase_replay.EXTRA_CONTROLS.items():
        if key not in measured and all(study.clients["plus"] == campaign.candidate for study in controls.values()):
            panels = {name: study.registered_score() for name, study in controls.items()}
            measured[key] = dict(candidate=campaign.candidate, panels=panels)
    return measured, batches


def score(campaign=phase_replay.PHASE):
    measured, batches = studies(campaign)
    # Compare identical votes at identical limits. Keep the long grid separate.
    primary = {key: (batch, measured[key]) for key, batch in batches.items()
               if batch.deadlines == limits.TRANSFER.deadlines}
    groups = list(primary.values())
    results = {}
    for name, study in measured.items():
        require(study["candidate"] == campaign.candidate, "different client")
        panels = study["panels"]
        values = dict(cost=acquisition_cost(panels), repeat=agreement(panels))
        if "aggregate" in study:
            values["times"] = study["aggregate"]
        else:
            values["contrasts"] = {
                label: {arm: {key: row for key, row in result.items()
                              if isinstance(row, dict) and "pairs" in row}
                        for arm, result in panel["arms"].items()}
                for label, panel in panels.items()
            }
        results[name] = values
    latest = next(reversed(primary))
    completed = {}
    comparisons = {latest: worker_score(groups[-1:], campaign),
                   "all": worker_score(groups, campaign, completed=completed)}
    if campaign is not phase_replay.PHASE:
        comparisons["previous"] = worker_score(groups[:-1], campaign)
    # "previous" and the most recent short batch are both subsets of "all".
    distinct = [comparisons["all"]]
    for key, batch in batches.items():
        if key not in primary:
            comparisons[key] = worker_score([(batch, measured[key])], campaign, completed=completed)
            distinct.append(comparisons[key])
    return dict(authority="diagnostic_only", candidate=campaign.candidate, model=model.FROZEN_SHA256,
                name=campaign.name, direct=results, worker=comparisons, combined=combined(distinct, completed))


def brief(result):
    print("First readings on both CPUs. Held references omit those CPU readings.")
    print("Agreement requires both directions to match and the reference gap to reach 1.25x.")
    print("Direct runs               stable 1%    CPU order    meter order    1.30x time    cost/native")
    for name, group in result["direct"].items():
        repeat = group["repeat"]["plus"]
        stable = f"{repeat['within_one_percent']}/{repeat['n']}"
        cpu = meter = accuracy = "-"
        if "times" in group:
            times = group["times"]["plus"]
            agreed = times["methods"]["agreed_125"]
            cpu = f"{agreed['cpu']['both']}/{agreed['n']}"
            meter = f"{agreed['durante']['both']}/{agreed['n']}"
            within = times["held_absolute"]["durante"]
            accuracy = f"{within['within']['130']}/{within['n']}"
        print(f"{name:23} {stable:>11} {cpu:>12} {meter:>14} {accuracy:>13} "
              f"{group['cost']['plus']['mean_over_native']:>13.2f}")
    print("Worker times use completed trials at the highest limit. Decisions use four unanimous later votes.")
    pooled = result["combined"]
    print(f"Distinct worker cases {pooled['cases']}    completed {pooled['completed']}    votes {pooled['launches']}")
    print("The short and long grids were scored separately before adding the counts.")
    for name, row in pooled["times"].items():
        clear = row["agreed_125"]
        print(f"  {name:8} clear {clear['correct']}/{clear['n']}    ratio 1.30x {row['ratio_130']}/{row['pairs']}"
              f"    time 1.30x {row['time_130']}/{pooled['completed']}")
    for name, row in pooled["decisions"].items():
        print(f"  {name:13} deadlines {row['correct']}/{row['n']}    missed {row['missed_timeouts']}"
              f"    extra {row['false_timeouts']}    sole winner {row['winners']}/{row['separated']}")
    for name, row in pooled["stability"].items():
        print(f"  {name:8} four runs within 1% {row['within_1pct']}/{row['cases']}    "
              f"stable worker orders {row['matched']}/{pooled['stability']['worker']['disjoint']}    "
              f"reversed {row['reversed']}")
    trial_duration.brief(pooled)
    for name, group in result["worker"].items():
        label = {"all": "all short-grid groups", "previous": "earlier short-grid groups"}.get(name, name)
        print(f"{label} with {group['completed']}/{group['cases']} completed, {group['launches']} votes")
        times = group["times"]
        order = times["methods"]["agreed_125"]
        ratio = times["methods"]["n"]
        for key in ("worker", "timer", "base", "plus"):
            absolute = times["absolute"][key]
            gap = times["methods"][key]["worse_of_two"]["within"]["130"]
            print(f"  {key:8} order {order[key]['both']}/{order['n']}   ratio 1.30x {gap}/{ratio}   "
                  f"time 1.30x {absolute['within']['130']}/{absolute['n']}")
        for key, source, read in (("cpu0", "plus", "cpu0"), ("cpu2", "plus", "cpu2"),
                                  ("control", "base", "forward"), ("control", "base", "reverse"),
                                  (result["name"], "plus", "forward"), (result["name"], "plus", "reverse")):
            data = group["decisions"][source]
            deadline = data["held_out"][read]
            winner = data["winners"]
            print(f"  {key:8} {read:7} deadlines {deadline['correct']}/{deadline['n']}   "
                  f"missed {deadline['missed_timeouts']}   extra {deadline['false_timeouts']}   "
                  f"sole winner {winner[read]['correct']}/{winner['n']}")
        print(f"  Lower limits grouped by distance from later {max(group['deadlines'])} ms CPU times. "
              "Both reads must agree.")
        for band, counts in group["margins"].items():
            readings = "   ".join(f"{k} {counts[k]['correct']}" for k in worker.READINGS)
            print(f"  {band:4} n {counts['n']}  split {counts['split']}   {readings}")
        growth = group["growth"]
        print(f"  Worker minus C timer median {growth['median_delta_ns'] / 1_000_000:.3f} ms")
        for clock in ("worker", "timer"):
            stats = growth[clock]
            counts = "   ".join(f"{k} {r['within_130']}" for k, r in stats["readings"].items())
            print(f"  {clock:8} added time 1.30x, positive {stats['larger']}/{stats['n']}   {counts}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", action="store_true")
    phase_replay.select_campaign(parser)
    args = parser.parse_args()
    data = score(args.campaign)
    if args.brief:
        brief(data)
    else:
        print(json.dumps(data, indent=2, allow_nan=False))
