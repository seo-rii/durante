"""Fit a single mixing weight for the two-counter estimate and the released startup clock."""

from fractions import Fraction
from itertools import combinations

HORIZON_NS = 250_000_000


def work_share(meter):
    meter = Fraction(meter)
    return meter ** 2 / (meter ** 2 + HORIZON_NS ** 2)


def price(startup, meter, weight):
    return startup + weight * work_share(meter) * (meter - startup)


def fit(cases):
    # Each signed error is affine in the mixing weight. The maximum absolute
    # error attains its minimum on [0, 1] at an endpoint or a line crossing.
    lines = []
    for startup, meter, ref in cases:
        if min(startup, meter, ref) <= 0:
            raise ValueError("expected positive estimates and reference time")
        a = Fraction(startup, ref) - 1
        b = work_share(meter) * (meter - startup) / ref
        lines.extend(((a, b), (-a, -b)))
    if not lines:
        raise ValueError("empty fitting cohort")
    candidates = {Fraction(0), Fraction(1)}
    for (a1, b1), (a2, b2) in combinations(lines, 2):
        if b1 != b2:
            w = (a1 - a2) / (b2 - b1)
            if 0 < w < 1:
                candidates.add(w)
    return min((max(a + b * w for a, b in lines), w) for w in candidates)
