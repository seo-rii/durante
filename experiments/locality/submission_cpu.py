"""Check one per-input CPU limit across all available inputs of a binary."""
from collections import Counter, defaultdict

from collect import require, uint
from .reference_screen import MS, whole_ms_limits
from .score_native import twice_median


def _at_limit(peaks, limit_ms):
    missed = early = finish = timeout = 0
    bound = limit_ms * MS
    for low, high, _, estimate in peaks:
        if high <= bound:
            finish += 1
            early += estimate > bound
        elif low > bound:
            timeout += 1
            missed += estimate <= bound
    return dict(limit_ms=limit_ms, finish=finish, timeout=timeout,
                uncertain=len(peaks) - finish - timeout, false_pass=missed, false_timeout=early)


def score(rows, estimates):
    """Treat the observed inputs as a suite and price each just once.

    Repetitions need not line up across inputs. A finish requires every
    reading to fit. A timeout requires one input whose fastest reading
    exceeds the deadline. Either conclusion holds under every pairing.
    """
    groups = defaultdict(dict)
    labels = {}
    for row, ns in zip(rows, estimates, strict=True):
        binary, infile = row["binary_sha256"], row["input_sha256"]
        label = (row["problem"], row["language"], row.get("reference"))
        require(labels.setdefault(binary, label) == label, "mixed submission registrations")
        require(infile not in groups[binary], "duplicate submission input")
        values = row["gce_samples_ns"]
        require(values and all(uint(x, "sample ns") for x in values), "missing submission CPU samples")
        require(uint(ns, "prediction ns"), "empty submission estimate")
        groups[binary][infile] = (min(values), max(values), twice_median(values), ns)

    # Maximize each column independently. The predicted bottleneck can
    # differ from the measured one. Do not select a case by its label.
    peaks = [tuple(map(max, zip(*inputs.values()))) for inputs in groups.values() if len(inputs) >= 2]
    missed = early = 0
    events = Counter()
    for low, high, _, estimate in peaks:
        under = whole_ms_limits(estimate, low)
        over = whole_ms_limits(high, estimate)
        missed += bool(under)
        early += bool(over)
        for limits in (under, over):
            if limits:
                events[limits.start] += 1
                events[limits.stop] -= 1

    # The earliest common integer limit with the largest number of
    # unambiguous errors. This is a stress test selected after scoring.
    worst = count = 0
    limit = None
    for ms, delta in sorted(events.items()):
        count += delta
        if count > worst:
            limit, worst = ms, count
    return dict(
        binaries=len(peaks), inputs=sum(len(g) for g in groups.values() if len(g) >= 2),
        singletons=len(groups) - len(peaks),
        peak_within_pct={str(p): sum(100 * abs(2 * ns - twice) <= p * twice
                                     for _, _, twice, ns in peaks) for p in (10, 20, 30)},
        possible_false_pass=missed, possible_false_timeout=early,
        common_stress=_at_limit(peaks, limit) if limit is not None else None,
        fixed=[_at_limit(peaks, ms) for ms in (10, 100, 1000)],
    )
