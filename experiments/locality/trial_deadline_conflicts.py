"""Exact limits of recalibrating a single submission time without changing its order."""
from collections import Counter, defaultdict
from fractions import Fraction
import json

from . import score_native, trial_change_score, trial_submissions, trial_window_replay as replay
from . import trial_window_results as windows
from .device_votes import AC, TLE
from collect import require


def bound(rows, client, *, unanimous=False):
    """Count mistakes even if every native decision were known before choosing a map.

    To get at least one repeat right, the lowest passing estimate must
    meet its limit, or the highest timing-out estimate must exceed it.
    Requiring all four to agree uses the opposite extremes. A common
    nondecreasing map commutes with taking a submission's maximum.
    """
    require(isinstance(client, str) and client.strip() and type(unanimous) is bool, "invalid clock selection")
    seen, charges, accepted, timed_out = set(), {}, [], []
    changes = Counter()
    excluded = current = 0
    for row in rows:
        require(isinstance(row, dict), "invalid deadline row")
        program, ms, answer, peaks = (row.get(k) for k in ("program", "limit_ms", "native", "peaks"))
        key = program, ms
        require(isinstance(program, str) and program.strip() and type(ms) is int and ms > 0
                and key not in seen and "native" in row and answer in (AC, TLE, None)
                and isinstance(peaks, dict) and client in peaks, "invalid or duplicate deadline")
        seen.add(key)
        values = peaks[client]
        require(isinstance(values, (tuple, list)) and len(values) == 4
                and all(type(v) is int and v > 0 for v in values), "invalid prediction")
        if answer is None:
            excluded += 1
            continue
        passed = answer == AC
        cost = max(values) if passed == unanimous else min(values)
        charges[key] = dict(program=program, limit_ms=ms, peak_ns=cost)
        (accepted if passed else timed_out).append(key)
        current += (cost <= ms * windows.MS) != passed
        # At equality a pass remains correct. At a shared threshold both
        # events take effect together just to its right.
        changes[Fraction(ms * windows.MS, cost)] += 1 if passed else -1
    mistakes = rate = len(timed_out)
    for value in sorted(changes):
        mistakes += changes[value]
        rate = min(rate, mistakes)

    # A timeout at a lower or equal cost with an equal or looser
    # deadline contradicts the pass for every nondecreasing function.
    # There are no edges within either side. The existing matching
    # check also verifies a conflict-free set of complementary size.
    keys = accepted + timed_out
    costs = [charges[k]["peak_ns"] for k in keys]
    edges = [[] for _ in keys]
    for i, (_, ms) in enumerate(timed_out, len(accepted)):
        edges[i] = [j for j, (_, limit) in enumerate(accepted) if limit <= ms and costs[j] >= costs[i]]
    pairs = score_native.conflict_chains(keys, edges)
    conflicts = [{"pass": charges[p], "timeout": charges[f]} for f, p in pairs]
    require(len(conflicts) <= rate <= current <= len(keys), "invalid deadline bound")
    return dict(settled=len(keys), excluded=excluded, current_errors=current, rate_errors=rate,
                monotone_errors=len(conflicts), conflicts=conflicts)


def initial(names, data):
    """Keep the same repeat index across every input from the original eight limits."""
    predictions = dict(data["readings"], **{k + "_adjusted": v for k, v in data["changed"].items()})
    builds = defaultdict(list)
    for (name, ms), cell in data["votes"].items():
        if name in names:
            problem, build, _ = name.split("/", 2)
            builds[problem + "/" + build, ms].append((name, cell))
    rows = []
    for (program, ms), records in sorted(builds.items()):
        peaks = {arm: list(map(max, zip(*(samples[n] for n, _ in records), strict=True)))
                 for arm, samples in predictions.items()}
        rows.append(dict(program=program, limit_ms=ms, peaks=peaks,
                         native=trial_submissions.reference([c for _, c in records])))
    return rows


def compare(rows):
    return {client: dict(all_wrong=bound(rows, client), any_wrong=bound(rows, client, unanimous=True))
            for client in windows.CLIENTS}


def evaluate(groups, data, observed):
    old = initial(set().union(*(groups[k] for k in ("history", "prospective", "unseen"))), data)
    stress = [row for row in observed if row["role"] != "controls"]
    return dict(original=compare(old), new_limits=compare(stress), combined=compare(old + stress),
                new_problems=compare(initial(groups["changes"], data)))


def score():
    selected, specs = replay.registered()
    votes, controls = windows.receipts(specs, [windows.read(cpu) for cpu in windows.comparison.WORKER_CPUS])
    groups, data = trial_change_score.collect()
    windows.original(selected, groups, data)
    _, observed, _ = windows.examine(selected, specs, data, votes, controls)
    return dict(authority="diagnostic_only", trusted_verdict_eligible=False,
                **evaluate(groups, data, observed))


if __name__ == "__main__":
    print(json.dumps(score(), allow_nan=False, indent=2))
