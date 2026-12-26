"""CPU comparisons from completed requests at a common worker deadline."""
import argparse
from collections import defaultdict
from fractions import Fraction
import json

from . import (device_metrics as metrics, trial_clock, trial_gaps, trial_limits as limits,
               trial_replay as replay)
from collect import require, uint

MAX_LIMIT = max(limits.limits.LIMITS)
CPUS = replay.trial.CPUS
READINGS = ("worker", "timer", "base", "plus")


def completed(data, specs, ms, *, deadlines=limits.limits.LIMITS):
    """One clock at a time. Never price a censored run as a completion."""
    require(type(ms) is int and ms in deadlines, "unknown deadline")
    limits.vote_cells(data, specs, deadlines=deadlines)
    return finish_times(data, specs, ms)


def finish_times(data, specs, ms, *, include_censored=False):
    """Extract both CPU triplets. Vote replays can keep timeouts as missing durations."""
    require(type(include_censored) is bool, "invalid control policy")
    raw = defaultdict(list)
    for cpu, sample in zip(CPUS, data, strict=True):
        for group in sample["rows"]:
            for row in group["trials"]:
                if row["limit_ms"] != ms:
                    continue
                result = row["receipt"]["result"]
                ok = result["status"] == limits.votes.AC
                t = uint(result["cpu_time_ns"], "worker ns")
                require(t > 0 and ok == (t <= ms * 1_000_000), "invalid finish time")
                raw[row["index"], cpu].append(t if ok else None)
    values = {}
    for i, spec in enumerate(specs):
        pair = [raw[i, c] for c in CPUS]
        require(all(len(run) == 3 for run in pair), "missing worker vote")
        if include_censored or all(None not in run for run in pair):
            key = spec["problem"], spec["label"]
            require(key not in values, "duplicate worker case")
            values[key] = pair
    return values


def observations(panels, values):
    result = {}
    for (problem, label), pair in values.items():
        arms = panels[problem]["arms"]
        rows = []
        for cpu, refs, a, b in zip(CPUS, pair, arms["base"]["timings"][label],
                                   arms["plus"]["timings"][label], strict=True):
            require(a["case"] == b["case"] == label and a["spec"]["problem"] == b["spec"]["problem"] == problem
                    and len(refs) == 3 and a["references"] == b["references"], "wrong reference or compiler")
            row = dict(cpu=cpu, worker=refs[0], target_x2=refs[1] + refs[2],
                       timer=a["references"][0], base=a["estimates"][0], plus=b["estimates"][0])
            require(all(uint(row[key], key) > 0 for key in (*READINGS, "target_x2")), "nonpositive clock")
            rows.append(row)
        result[problem, label] = rows
    return result


def absolute(rows, readings=READINGS):
    return {k: metrics.spread(max(metrics.factor(Fraction(2 * row[k], row["target_x2"]), 1) for row in pair)
                              for pair in rows) for k in readings}


def comparisons(groups, readings=READINGS):
    """Use the same CPU and denominators for a worker, a direct run and either meter."""
    result = dict(gaps=trial_gaps.compare(groups, readings))
    for reading in readings[1:]:
        trials = []
        for left, right in groups:
            item = {}
            for d, a, b in zip(metrics.DIRECTIONS, left, right, strict=True):
                require(a["cpu"] == b["cpu"], "different worker CPUs")
                item[d] = dict(later_cpu=Fraction(b["target_x2"], a["target_x2"]),
                               first_cpu=Fraction(b["worker"], a["worker"]),
                               durante=Fraction(b[reading], a[reading]))
            trials.append(item)
        measured = metrics.first_runs(trials, choices=True)
        for group in ("agreed", "agreed_125"):
            item = measured[group]
            result.setdefault(group, dict(n=item["n"], worker=item["cpu"]))[reading] = item["durante"]
        for k, value in measured["slowdowns"].items():
            bucket = result.setdefault("slowdowns", {}).setdefault(
                k, dict(slower=value["slower"], closer=value["closer"],
                        unresolved=value["unresolved"], worker=value["cpu"]))
            bucket[reading] = value["durante"]
        result.update(n=measured["n"], worker=measured["cpu"])
        result[reading] = measured["durante"]
    return result


def summarize(panels, observed, *, readings=READINGS):
    require(observed, "no completed cases")
    groups = defaultdict(list)
    for name, _, category, row in replay.contrasts(panels, "plus"):
        a, b = (name, row["first"]), (name, row["second"])
        if a in observed and b in observed:
            groups[category].append((observed[a], observed[b]))
    return dict(absolute=absolute(list(observed.values()), readings),
                **{k: comparisons(rows, readings) for k, rows in groups.items()})


def score(batch=limits.TRANSFER, *, ms=None):
    if ms is None:
        ms = max(batch.deadlines)
    specs = limits.registered(batch)
    raw = [limits.read(cpu, batch) for cpu in CPUS]
    values = completed(raw, specs, ms, deadlines=batch.deadlines)
    trials = (trial_clock.score("transfer") if batch == limits.TRANSFER
              else replay.transfer_score(batch.studies))
    panels = trials["panels"]
    result = observations(panels, values)
    missed = [s["case"] for s in specs if (s["problem"], s["label"]) not in result]
    summary = summarize(panels, result)
    return dict(authority="diagnostic_only", candidate=trials["candidate"], limit_ms=ms,
                inputs=len(specs), excluded=missed, aggregate=summary,
                by_problem={k: summarize({k: panels[k]}, {q: v for q, v in result.items() if q[0] == k})
                            for k in sorted({name for name, _ in result})},
                readings={f"{p}/{label}": rows for (p, label), rows in result.items()})


def campaign_inputs(campaign):
    """Join complete observations at each batch's own highest native deadline."""
    from . import phase_summary

    studies, batches = phase_summary.studies(campaign)
    specs, observed, panels = [], {}, {}
    for key, batch in batches.items():
        require(studies[key]["candidate"] == campaign.candidate, "different campaign client")
        partial = studies[key]["panels"]
        require(panels.keys().isdisjoint(partial), "duplicate problem")
        cases = limits.registered(batch)
        data = [limits.read(c, batch) for c in CPUS]
        values = completed(data, cases, max(batch.deadlines), deadlines=batch.deadlines)
        observed.update(observations(partial, values))
        panels.update(partial)
        specs.extend(cases)
    return panels, specs, observed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    limits.add_batches(parser)
    args = parser.parse_args()
    print(json.dumps(score(args.batch), indent=2, allow_nan=False))
