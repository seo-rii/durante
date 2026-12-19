"""Exact hindsight bounds for a nondecreasing correction of one time estimate.

Each tolerance is optimized separately. The correction sees only the
original estimate, so it must give identical answers to ties. These
bounds do not apply to a new function of the underlying work counters.
"""
from collections import defaultdict
from fractions import Fraction


def _positive(value):
    if type(value) is not int or value <= 0:
        raise ValueError("expected a positive integer")
    return value


def _twice(ns):
    if isinstance(ns, Fraction) and ns.denominator in (1, 2):
        return _positive((2 * ns).numerator)
    return 2 * _positive(ns)


def _constraints(decisions):
    bounds = {}
    count = 0
    for estimate, limit_ms, timed_out in decisions:
        limit = _positive(limit_ms) * 1_000_000
        if type(timed_out) is not bool:
            raise ValueError("expected a boolean timeout decision")
        lo, hi = bounds.get(_positive(estimate), (0, None))
        if timed_out:
            lo = max(lo, limit + 1)
        elif hi is None or limit < hi:
            hi = limit
        bounds[estimate] = lo, hi
        count += 1
    return bounds, count


def _maximum(bands, required):
    # Round any feasible assignment down to the nearest lower endpoint
    # on this common grid. This preserves order, every required decision
    # and every hit. The endpoint zero covers values below all intervals.
    levels = {0}
    levels.update(lo for lo, _ in required.values())
    levels.update(lo for group in bands.values() for lo, _ in group)
    levels = sorted(levels)
    # best[i] is the largest hit count up through the preceding estimate
    # when its output may be at most levels[i]. Update a whole tie group
    # at once, using a running prefix maximum. -1 means infeasible.
    best = [0] * len(levels)
    for estimate in sorted(bands.keys() | required.keys()):
        intervals = bands.get(estimate, ())
        lo, hi = required.get(estimate, (0, None))
        running = -1
        for i, x in enumerate(levels):
            if best[i] >= 0 and lo <= x and (hi is None or x <= hi):
                hits = sum(a <= x <= b for a, b in intervals)
                running = max(running, best[i] + hits)
            best[i] = running
        if running < 0:
            raise ValueError("incompatible decisions for a nondecreasing correction")
    return best[-1]


def sole_winners(pairs):
    """Maximum opposite decisions with one nondecreasing conversion of an integer cost.

    A pair is (cost of the native finisher, cost of the native timeout, limit in ms).
    At each limit the costs that finish form a prefix. Its last allowed cost
    must lie in [fast, slow-1] to reproduce both decisions. These cutoffs
    are nondecreasing in the limit. Conversely, assign each cost the first
    deadline that admits it, or a time above the last one if none does.
    """
    cuts = defaultdict(list)
    for fast, slow, limit_ms in pairs:
        deadline = _positive(limit_ms)
        if _positive(fast) < _positive(slow):
            cuts[deadline].append((fast, slow-1))
    return _maximum(cuts, {})


def _score(records, required, pct):
    bands = defaultdict(list)
    frozen = impossible = 0
    peak = witness = None
    gap = 0
    for estimate, case, smaller, larger in records:
        # Twice each native median is an integer. Intersect both closed
        # bands before rounding inwards to whole nanoseconds.
        lo = ((100 - pct) * larger + 199) // 200
        hi = (100 + pct) * smaller // 200
        if lo > hi:
            impossible += 1
            continue
        bands[estimate].append((lo, hi))
        frozen += lo <= estimate <= hi
        # With ties sorted by decreasing lower endpoint, the largest
        # earlier lower bound also detects incompatible equal estimates.
        if peak and peak[0] - hi > gap:
            gap = peak[0] - hi
            witness = dict(first_case=peak[1], first_estimate_ns=peak[2], required_min_ns=peak[0],
                           second_case=case, second_estimate_ns=estimate, required_max_ns=hi)
        if not peak or lo > peak[0]:
            peak = lo, case, estimate
    maximum = _maximum(bands, {})
    return dict(frozen=frozen, maximum=maximum,
                constrained_maximum=_maximum(bands, required) if required else maximum,
                no_common_estimate=impossible, witness=witness)


def timing(rows, decisions=()):
    """Count simultaneous hits on two native medians at 10, 20 and 30%.

    Rows are (unique case name, estimated ns, first median ns, second
    median ns). Use positive integers or exact half-ns Fractions for
    medians. Optional (estimated ns, limit ms, timed out) triples require
    the corrected value to exceed the limit exactly when timed out.
    These constraints may come from other cases or repeated runs.
    Incompatible mandatory decisions raise ValueError.
    """
    names = set()
    records = []
    for case, estimate, first, second in rows:
        if not isinstance(case, str) or not case or case in names:
            raise ValueError("expected distinct nonempty case names")
        names.add(case)
        small, large = sorted((_twice(first), _twice(second)))
        records.append((_positive(estimate), case, small, large))
    records.sort(key=lambda row: (row[0], -row[3], row[1]))
    required, count = _constraints(decisions)
    result = dict(n=len(records), distinct_estimates=len({r[0] for r in records}), decisions=count)
    for pct in (10, 20, 30):
        result[str(pct)] = _score(records, required, pct)
    return result
