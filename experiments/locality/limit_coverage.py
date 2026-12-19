"""How tightly do the registered Milan limits constrain an ordinary estimate?

Use one verified prediction per executable/input pair. The caller has
merged all native votes across request IDs and output oracles, retaining
even split decisions. Only a separate ample run on each boot supplies
timing evidence. A deadline trial never supplies a completion time here.

A near-limit group includes the boundary. Its denominator is the limit,
and the native group requires BOTH boot medians to be near. In contrast,
timing error is relative to each native median. 'Implied' counts pairs
where every positive integer ns prediction matching all unanimous limits
would meet that error tolerance on both boots. This is per pair, without
assuming a particular estimator or that all extremes are jointly attainable.
"""
from collections import defaultdict

from .score_native import twice_median
from collect import require, uint


THRESHOLDS = (10, 20, 30)


def _counts():
    return dict(unanimous=0, timeouts=0, split=0, pairs=0, two_sided=0)


def _record(counts, limits):
    # Each call covers one pair. A split is one excluded limit, even
    # when there are many native trials or alternate expected outputs.
    finished = sum(v is False for _, v in limits)
    late = sum(v is True for _, v in limits)
    counts["unanimous"] += late + finished
    counts["timeouts"] += late
    counts["split"] += len(limits) - late - finished
    counts["pairs"] += late + finished > 0
    counts["two_sided"] += late > 0 and finished > 0


def _near(groups, limits, doubled):
    for pct in THRESHOLDS:
        _record(groups[str(pct)], [(ns, v) for ns, v in limits
                                   if all(100 * abs(t - 2 * ns) <= 2 * pct * ns for t in doubled)])


def score(rows, votes, predictions):
    """Consume the merged boolean votes and ns predictions in contest.distinct_limits."""
    by_pair = defaultdict(list)
    for (pair, ms), outcomes in votes.items():
        require(uint(ms, "limit") > 0 and outcomes and all(type(v) is bool for v in outcomes),
                "invalid merged CPU votes")
        by_pair[pair].append((ms * 1_000_000, next(iter(outcomes)) if len(outcomes) == 1 else None))
    require(len(rows) == len(by_pair) and by_pair.keys() == predictions.keys(), "different deadline pairs")
    result = dict(pairs=len(rows), split_only=0, finish_only=0, timeout_only=0, contradictory=0,
                  limits=_counts(), native_pairs=0, native_limits=_counts(), both_medians_match=0,
                  near_prediction={str(t): _counts() for t in THRESHOLDS},
                  near_native={str(t): _counts() for t in THRESHOLDS},
                  timing={str(t): dict(within=0, implied=0) for t in THRESHOLDS})
    for row in rows:
        pair = row["binary_sha256"], row["input_sha256"]
        limits = by_pair.pop(pair, None)
        require(limits, "missing or duplicate deadline pair")
        estimate = uint(predictions[pair], "prediction")
        require(estimate > 0, "empty prediction")
        _record(result["limits"], limits)
        _near(result["near_prediction"], limits, (2 * estimate,))

        # A tie finishes, so the lower endpoint is open and the upper
        # endpoint closed. Conflicting constraints must not imply accuracy.
        lower = max((ns for ns, v in limits if v is True), default=0)
        upper = min((ns for ns, v in limits if v is False), default=None)
        result["split_only"] += lower == 0 and upper is None
        result["finish_only"] += lower == 0 and upper is not None
        result["timeout_only"] += lower > 0 and upper is None
        result["contradictory"] += upper is not None and lower >= upper

        if "gce_samples_ns" not in row and "peer_samples_ns" not in row:
            continue
        clocks = (row.get("gce_samples_ns"), row.get("peer_samples_ns"))
        require(all(s and all(uint(ns, "native time") > 0 for ns in s) for s in clocks),
                "missing native clock")
        medians = [twice_median(s) for s in clocks]
        result["native_pairs"] += 1
        _record(result["native_limits"], limits)
        _near(result["near_native"], limits, medians)
        result["both_medians_match"] += sum(all((t > 2 * ns) == v for t in medians)
                                            for ns, v in limits if v is not None)
        for pct in THRESHOLDS:
            timing = result["timing"][str(pct)]
            # Keep both bounds in units of 1/200 ns, including half-ns medians.
            low = (100 - pct) * max(medians)
            high = (100 + pct) * min(medians)
            timing["within"] += low <= 200 * estimate <= high
            timing["implied"] += (upper is not None and lower < upper
                                  and low <= 200 * (lower + 1) and 200 * upper <= high)
    return result


def combine(groups):
    """Add count-only reports after the registration checks prove pair disjointness."""
    first = groups[0]
    if isinstance(first, dict):
        return {k: combine([g[k] for g in groups]) for k in first}
    return sum(groups)
