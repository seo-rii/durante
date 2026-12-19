"""Measure the effect of the minimum gap required to declare a winner."""

from . import device_metrics
from collect import require

# Ratios use the larger time as numerator. All cutoffs are inclusive.
MINIMUMS = (100, 110, 125, 150, 200)
AXES = ("methods", "changes", "builds")


def compare(groups, readings):
    """Keep observations paired by CPU. Require a strict order even at 1×."""
    def classify(left, right, key):
        def signed_percent(a, b):
            require(type(a) is int and type(b) is int and a > 0 and b > 0, "invalid comparison clock")
            if a == b:
                return 0
            return 100 * b // a if b > a else -(100 * a // b)

        ratios = [signed_percent(a[key], b[key]) for a, b in zip(left, right, strict=True)]
        require(len(ratios) == len(device_metrics.DIRECTIONS), "incomplete CPU comparison")
        if min(ratios) > 0:
            return min(ratios)
        if max(ratios) < 0:
            return max(ratios)
        return 0

    results = dict(n=0, close=0, overstatement={k: 0 for k in readings}, minimum={})
    for cutoff in MINIMUMS:
        results["minimum"][str(cutoff)] = dict(
            n=0, **{key: dict(ordered=0, separated=0, reversed=0) for key in readings})
    for a, b in groups:
        require([r["cpu"] for r in a] == [r["cpu"] for r in b] == [0, 2], "different CPU order")
        truth = classify(a, b, "target_x2")
        predictions = {key: classify(a, b, key) for key in readings}
        results["n"] += 1
        # Use the exact ratio for the upper bound. A 1.109× gap
        # would round down to 110 percent in the inclusive lower test.
        if all(10 * max(x["target_x2"], y["target_x2"]) <= 11 * min(x["target_x2"], y["target_x2"])
               for x, y in zip(a, b, strict=True)):
            results["close"] += 1
            for key, value in predictions.items():
                results["overstatement"][key] += abs(value) >= 150
        for cutoff in MINIMUMS:
            if abs(truth) < cutoff:
                continue
            group = results["minimum"][str(cutoff)]
            group["n"] += 1
            for key, value in predictions.items():
                group[key]["ordered"] += truth * value > 0
                group[key]["separated"] += truth * value > 0 and abs(value) >= cutoff
                group[key]["reversed"] += truth * value < 0 and abs(value) >= cutoff
    return results


def summarize(result):
    """Combine only counts. The original signed timings never cross problem boundaries."""
    def add(total, row):
        for key, value in row.items():
            if isinstance(value, dict):
                add(total.setdefault(key, {}), value)
            else:
                total[key] = total.get(key, 0) + value

    axes = {}
    for batch in result["batches"].values():
        for name in AXES:
            if name in batch["clocks"]:
                add(axes.setdefault(name, {}), batch["clocks"][name]["gaps"])
    require(axes, "missing comparisons")
    return dict(authority=result["authority"], installed=result["installed"],
                candidate=result["candidate"], axes=axes)
