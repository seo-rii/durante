"""Check whether each predicted submission timeout includes a confirmed late input."""
from collections import defaultdict

from . import (trial_client_comparison as comparison, trial_compute_repeat as repeat, trial_submissions,
               trial_v15r1 as worker, trial_window_repeat, trial_window_results as windows)
from .device_votes import AC, TLE
from collect import require


def compare(votes, readings):
    """Keep each launch separate. A correct peak can still come from a different input."""
    names = {name for name, _ in votes}
    require(names and readings.keys() == set(comparison.CLIENTS) and all(
        observations.keys() == names and all(len(row) == 4 and all(type(t) is int and t > 0 for t in row)
                                             for row in observations.values()) for observations in readings.values()),
        "different timeout inputs or estimates")
    groups = defaultdict(dict)
    limits = defaultdict(set)
    width = None
    for (name, ms), cell in votes.items():
        parts = name.split("/", 2)
        require(len(parts) == 3 and all(parts) and type(ms) is int and ms > 0, "invalid timeout input")
        require(cell.keys() == comparison.VOTERS, "different timeout voters")
        for row in cell.values():
            if width is None:
                width = len(row)
            require(len(row) == width and width in (3, 5) and all(v in (AC, TLE) for v in row),
                    "incomplete timeout votes")
        program = "/".join(parts[:2])
        limits[program].add(ms)
        groups[program, ms][name] = trial_submissions.reference([cell])

    clients = {arm: dict(runs=[dict(missed=0, confirmed=0, mixed_only=0, passing_only=0)
                                for _ in range(2 if arm == "native" else 4)], unmatched=[])
               for arm in ("native", *comparison.CLIENTS)}
    total = 0
    for (program, ms), outcomes in sorted(groups.items()):
        require(all((name, limit) in votes for name in outcomes for limit in limits[program]),
                "incomplete timeout grid")
        late = {n for n, verdict in outcomes.items() if verdict == TLE}
        if not late:
            continue
        total += 1
        for arm, result in clients.items():
            other = []
            for i, counts in enumerate(result["runs"]):
                if arm == "native":
                    cpu = trial_submissions.CPUS[i]
                    predicted = {n for n in outcomes if votes[n, ms][cpu][0] == TLE}
                else:
                    predicted = {n for n in outcomes if readings[arm][n][i] > ms * 1_000_000}
                if not predicted:
                    counts["missed"] += 1
                elif predicted & late:
                    counts["confirmed"] += 1
                else:
                    mixed = {n for n in predicted if outcomes[n] is None}
                    counts["mixed_only" if mixed else "passing_only"] += 1
                    other.append(dict(run=i, mixed=sorted(mixed), passed=sorted(predicted - mixed)))
            if other:
                result["unmatched"].append(dict(program=program, ms=ms, timeouts=sorted(late), predictions=other))
    return dict(submission_timeouts=total, clients=clients)


def recheck(names, data, pair, reader):
    """Compare both native recordings with the same four estimates, then require agreement per input."""
    second = repeat.repeated(pair=pair, reader=reader)
    return compare_repeat(names, data, worker.TRANSFERS[pair[1]], second)


def compare_repeat(names, data, batch, second):
    """Compare against a verified repeat without assuming which server provided it."""
    first = ({item: cell for item, cell in data["votes"].items() if item[0] in names},
             {n: data["native"][n] for n in names})
    estimates = {arm: {n: by_name[n] for n in names} for arm, by_name in data["readings"].items()}
    outcomes = repeat.evaluate(estimates, first, second)
    inputs = {phase: compare(votes, estimates) for phase, (votes, _) in
              (("original", first), ("repeat", second), ("pooled", trial_window_repeat.combine(first, second)))}
    report = dict(native_launches=12 * len(first[0]), requests=batch.registration,
                  control_change=windows.drift(first[1].keys(), first[1], second[1]), **outcomes)
    return report, inputs
