"""Exact nonnegative minimax prices for one or two features and no intercept."""

from fractions import Fraction
from itertools import combinations
from statistics import median


def fit(observations):
    """Fit positive reference times by minimizing max(abs(predicted / reference - 1))."""
    observations = list(observations)
    if not observations:
        raise ValueError("empty fitting cohort")
    if any(ref <= 0 or x <= 0 or y < 0 for x, y, ref in observations):
        raise ValueError("expected positive CPU time, positive first feature and nonnegative second feature")
    normalized = [(Fraction(x, ref), Fraction(y, ref)) for x, y, ref in observations]
    # Along (1, slope), only the extrema of x + slope*y determine the best
    # scale. The ratio of the extrema is monotone between line crossings.
    directions = {(1, 0), (0, 1)}
    for (x1, y1), (x2, y2) in combinations(normalized, 2):
        if y1 != y2:
            slope = (x2 - x1) / (y1 - y2)
            if slope > 0:
                directions.add((1, slope))
    best = None
    for a, b in directions:
        ratios = [a*x + b*y for x, y in normalized]
        low, high = min(ratios), max(ratios)
        if high:
            scale = Fraction(2, low + high)
            solution = ((high - low) / (high + low), a * scale, b * scale)
            if best is None or solution < best:
                best = solution
    return best


def compare(coefficients, x, y, ordinary):
    estimate = coefficients[0] * x + coefficients[1] * y
    error = estimate / median(ordinary) - 1
    return dict(estimate_ns=estimate.as_integer_ratio(), error_pct=float(100 * error),
                within_30=abs(error) <= Fraction(3, 10))


def overlapped(observations):
    """Fit max(a*latency, b*bytes), allowing compute and operand traffic to overlap."""
    data = list(observations)
    if not data or any(x <= 0 or y < 0 or t <= 0 for x, y, t in data):
        raise ValueError("invalid overlap-model training cohort")
    # At a relative upper cap of 1, these are the simultaneous maximal rates.
    # Raising either one further would violate at least one upper constraint.
    a = min(Fraction(t, x) for x, _, t in data)
    b = min((Fraction(t, y) for _, y, t in data if y), default=Fraction(0))
    lowest = min(max(a*x, b*y) / t for x, y, t in data)
    radius = (1 - lowest) / (1 + lowest)
    return radius, (1 + radius) * a, (1 + radius) * b
