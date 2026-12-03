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
