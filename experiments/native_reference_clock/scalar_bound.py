"""Post hoc lower bound for any uniform positive scale on the registered Intel observations."""
from statistics import median
from experiments.native_reference_clock.score import split


def bound(primary, other):
    _, baseline = split(primary)
    _, host = split(other)
    ratios, lowest_possible, highest_possible = [], [], []
    for key, row in baseline.items():
        base = [n for n, _ in row]
        timed = [n for n, _ in host[key]]
        ratios.append((median(timed)/median(base), key))
        lowest_possible.append(min(timed)/max(base))
        highest_possible.append(max(timed)/min(base))
    low, low_case = min(ratios)
    high, high_case = max(ratios)
    upper_low = min(highest_possible)
    lower_high = max(lowest_possible)
    return dict(low_case=list(low_case), high_case=list(high_case), low_ratio=low, high_ratio=high,
                best_uniform_scale=2/(high+low), minimax_error=(high-low)/(high+low),
                favorable_range_error_bound=max(0,(lower_high-upper_low)/(lower_high+upper_low)))
